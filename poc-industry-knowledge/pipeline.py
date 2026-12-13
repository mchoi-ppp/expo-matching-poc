"""Run the registered industry research stages against a frozen catalog."""

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from tempfile import gettempdir

from catalog import read_catalog
from graph import assemble
from pipeline_catalog import analyze, catalog_manifest, derive_questions
from pipeline_knowledge import derive_industry, register_evidence
from pipeline_mapping import map_catalog, reinforce
from store import save_graph


_ROOT = Path(__file__).resolve().parent
_CATALOG = _ROOT.parent / "poc-catalog-analysis" / "review" / "full" / "assets" / "data.js"
_STAGE_FILES = (
    "01-catalog.json", "02-analysis.json", "03-questions.json", "04-evidence.json",
    "05-industry.json", "06-mapping.json", "07-reinforcement.json",
)
_STRUCTURE = ("areas", "concepts", "edges", "cases")
_INVALID = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, sqlite3.Error)


def _digest(data):
    return sha256(data).hexdigest()


def _input_ref(name, digest):
    return {"name": name, "sha256": digest}


def _read_json(path):
    data = path.read_bytes()
    return json.loads(data.decode("utf-8")), _digest(data)


def _write_json(path, data):
    payload = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(payload)
    return _digest(payload)


def _prepare_output(output, inputs, catalog, previous):
    local = _ROOT / "local" / "pipeline"
    output = output.resolve()
    roots = (local, Path(gettempdir()).resolve(), Path("/tmp").resolve())
    if not any(output != root and output.is_relative_to(root) for root in roots):
        raise ValueError("실행 출력은 local/pipeline 또는 임시 디렉터리의 하위 경로여야 합니다.")
    protected = (inputs.resolve(), catalog.resolve(), _CATALOG.parents[3],
                 _ROOT / "inputs", _ROOT / "local" / "knowledge.sqlite3")
    if previous is not None:
        protected += (previous.resolve(),)
    if any(output.is_relative_to(path) or path.is_relative_to(output) for path in protected):
        raise ValueError("등록 입력, 카탈로그, 기존 DB 및 이전 실행과 출력 경로를 분리하세요.")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError(f"실행 결과를 보존하려면 빈 출력 디렉터리가 필요합니다. {output}")
    # Reserve an existing empty directory against a concurrent run.
    (output / "status.json").touch(exist_ok=False)
    return output


def _read_previous(directory, manifest, stage_inputs):
    if directory is None:
        return {}
    status, digest = _read_json(directory / "status.json")
    stage_inputs.append(_input_ref("previous/status.json", digest))
    stages = status["stages"]
    if (len(stages) != len(_STAGE_FILES)
            or any(row["status"] != "complete" or row["output"] != name
                   for row, name in zip(stages, _STAGE_FILES))):
        raise ValueError("완료된 이전 실행이 필요합니다.")
    artifacts = {}
    for stage, name in zip(stages, _STAGE_FILES):
        artifact, digest = _read_json(directory / name)
        stage_inputs.append(_input_ref(f"previous/{name}", digest))
        if digest != stage["output_sha256"]:
            raise ValueError(f"이전 산출물의 SHA-256이 일치하지 않습니다. {name}")
        artifacts[name] = artifact
    if artifacts["01-catalog.json"]["sha256"] != manifest["sha256"]:
        raise ValueError("이전 실행의 카탈로그 SHA-256이 현재 스냅샷과 다릅니다.")
    return artifacts


def _merge_rows(older, newer, key, label):
    rows = {key(row): row for row in older}
    for row in newer:
        item_id = key(row)
        if item_id in rows and rows[item_id] != row:
            raise ValueError(f"이전 실행과 {label}의 내용이 다른 동일 ID가 있습니다. {item_id}")
        rows[item_id] = row
    return list(rows.values())


def _merge_analysis(previous, current):
    groups = _merge_rows(previous["groups"], current["groups"], lambda row: row["group_id"], "표본")
    return {"groups": groups, **{
        key: list(previous[key]) + [row for row in current[key] if row not in previous[key]]
        for key in ("clues", "gaps", "baseline")
    }}


def _merge_evidence(previous, current):
    originals = dict(previous["originals"])
    claims = dict(previous["claims"])
    links = dict(previous["links"])
    origins = {cid: oid for oid, original in originals.items() for cid in original["claim_ids"]}
    for oid, original in current["originals"].items():
        for cid in original["claim_ids"]:
            if origins.get(cid, oid) != oid:
                raise ValueError(f"이전 공개 주장과 원문 ID가 일치하지 않습니다. {cid}")
        earlier = originals.get(oid, {"claim_ids": []})
        originals[oid] = {**original, "claim_ids": list(dict.fromkeys(
            earlier["claim_ids"] + original["claim_ids"]
        ))}
    if len(originals) > 50:
        raise ValueError("이전 자료를 포함해 공개 원문은 최대 50건입니다.")

    holds = {row["id"]: row for row in previous["holds"] + current["holds"]}
    for row in current["holds"]:
        claims.pop(row["id"], None)
        links.pop(row["id"], None)
    normalization = {"question_fields", "industry_wide"}
    for cid, claim in current["claims"].items():
        if cid in claims:
            old = claims[cid]
            if any(old.get(key) != claim.get(key) for key in old.keys() | claim.keys()
                   if key not in normalization):
                raise ValueError(f"이전 공개 주장과 내용이 다른 동일 ID가 있습니다. {cid}")
            claim = {**old,
                     "question_fields": sorted(set(old["question_fields"] + claim["question_fields"])),
                     "industry_wide": old["industry_wide"] or claim["industry_wide"]}
        claims[cid] = claim
        links[cid] = list(dict.fromkeys(links.get(cid, []) + current["links"][cid]))
    return {"originals": originals, "claims": claims, "links": links,
            "holds": [row for cid, row in holds.items() if cid not in claims]}


def _register(questions, rows, previous):
    current = register_evidence(questions, rows)
    for row in rows:
        claim = current["claims"].get(row["id"])
        if claim is not None:
            claim["ai_generated"] = row.get("ai_generated") is not False
    return _merge_evidence(previous, current) if previous else current


def _mapping_draft(earlier, draft):
    if not earlier:
        return draft
    return {
        "mappings": _merge_rows(earlier["mappings"], draft["mappings"], lambda row: row["id"], "매핑"),
        "proposals": _merge_rows(earlier.get("proposals", []), draft.get("proposals", []),
                                 lambda row: row["id"], "제안"),
        "request_intents": _merge_rows(earlier.get("request_intents", []), draft.get("request_intents", []),
                                       lambda row: (row["group_id"], row["fact_id"]), "요청 의도"),
    }


def _mapping_changes(before, after):
    old = {row["id"]: row for row in before["mapped"]}
    new = {row["id"]: row for row in after["mapped"]}
    return {
        "unchanged_mappings": [key for key in old if key in new and old[key] == new[key]],
        "affected_mappings": [
            {"id": key, "before": old.get(key), "after": new.get(key)}
            for key in dict.fromkeys([*old, *new]) if old.get(key) != new.get(key)
        ],
    }


def _fact_refs(analysis):
    refs = defaultdict(list)
    for row in analysis["clues"]:
        refs[row["group_id"], row["fact_id"]].append({
            key: row[key] for key in ("group_id", "fact_id", "ref", "image_id", "page_id")
        })
    return refs


def _project(catalog, analysis, evidence, industry, mapping):
    """Export typed edges and extend the existing store graph with verified projections."""
    groups = {row["group_id"] for row in analysis["groups"]}
    scoped = {"groups": {key: row for key, row in catalog["groups"].items() if key in groups},
              "facts": {key: row for key, row in catalog["facts"].items() if key[0] in groups},
              "baseline": analysis["baseline"]}
    knowledge = mapping["knowledge"]
    public_edges = [row for row in industry["edges"] if row["predicate"] != "area_relation"]
    graph = assemble(scoped, evidence, {**knowledge, "edges": knowledge["edges"] + public_edges})
    if graph["issues"]:
        raise ValueError(f"최종 그래프의 근거를 확인할 수 없습니다. {graph['issues']}")

    used = set(evidence["claims"]) | {row["id"] for row in graph["proposals"]}
    used.update(graph["concepts"], graph["entities"], graph["edges"])
    holds = []

    def append(section, row):
        if row["id"] in used:
            raise ValueError(f"그래프 ID가 중복됩니다. {row['id']}")
        used.add(row["id"])
        graph[section][row["id"]] = {**row, "usable": True}

    def annotation(relation_kind, source_ids=(), refs=(), ai_generated=True):
        source_type = "public+catalog" if source_ids and refs else "public" if source_ids else "catalog"
        return {"relation_kind": relation_kind, "source_ids": list(source_ids), "fact_refs": list(refs),
                "ai_generated": ai_generated, "evidence_type": source_type, "review_state": "미검토"}

    areas = defaultdict(list)
    for area in industry["areas"]:
        areas[area["field"]].append(area["id"])
        append("concepts", {**area, "kind": "area"})

    refs = _fact_refs(analysis)
    mappings = {row["id"]: row for row in mapping["mapped"]}
    for row in graph["edges"].values():
        mid = row["id"]
        if mid in mappings:
            mapped = mappings[mid]
            reference = {key: mapped[key] for key in ("group_id", "fact_id", "ref", "image_id", "page_id")}
            row.update(annotation("mapping", mapped["source_ids"], [reference]))
        elif row["predicate"] == "requests":
            row.update(annotation("documented_request", refs=[
                ref for fid in row["fact_ids"] for ref in refs[row["group_id"], fid]
            ], ai_generated=row["ai_generated"]))
        else:
            row.update(annotation("generic", row["source_ids"], ai_generated=row["ai_generated"]))

    for mid, row in mappings.items():
        mapping_edge = graph["edges"][mid]
        for area in areas[row["field"]]:
            append("edges", {
                **mapping_edge, "id": f"area-membership:{area}:{mid}", "mapping_id": mid,
                "subject": area, "object": row["subject"], "predicate": "includes_actor",
                "role": row["role_id"],
            })

    cases = {row["case_id"]: row for row in industry["cases"]}
    for case in industry["cases"]:
        claims = [evidence["claims"][sid] for sid in case["source_ids"]]
        parties = claims[0]["parties"]
        period = claims[0]["event_date"]
        if len(parties) != 2 or any(
            set(claim["parties"]) != set(parties) or claim["event_date"] != period for claim in claims
        ):
            holds.append({"id": case["id"], "reason": "문서에서 동일한 두 당사자와 사례 시점을 특정할 수 없습니다."})
            continue
        actors = []
        for index, name in enumerate(parties, start=1):
            actor_id = f"case-actor:{case['id']}:{index}"
            actors.append(actor_id)
            append("entities", {"id": actor_id, "name": name, "kind": "actor",
                                "case_id": case["case_id"], "source_ids": case["source_ids"]})
        append("edges", {
            **case, **annotation("observed", case["source_ids"], ai_generated=case["ai_generated"]),
            "subject": actors[0], "object": actors[1], "predicate": "documented_relationship",
            "period": period, "direction": "undirected",
        })

    for row in industry["edges"]:
        if row["predicate"] != "area_relation":
            continue
        sources = row["source_ids"]
        observed = cases.get(row.get("case_id"))
        case_sources = [sid for sid in sources if evidence["claims"][sid]["case_eligible"]]
        if "case_id" in row and (not observed or observed["id"] not in graph["edges"]
                                 or not set(sources) <= set(observed["source_ids"])):
            holds.append({"id": row["id"], "reason": "영역 간 사례를 해당 사례의 공개 근거에 연결하세요."})
            continue
        if not observed and case_sources:
            holds.append({"id": row["id"], "reason": "공개 사례를 일반 영역 관계로 적용할 수 없습니다."})
            continue
        append("edges", {
            **row, **annotation("observed" if observed else "generic", sources,
                               ai_generated=row["ai_generated"]),
            **({"period": graph["edges"][observed["id"]]["period"]} if observed else {}),
        })

    for row in mapping["hypotheses"]:
        hid = row["id"]
        target = f"partner-type:{hid}"
        edge = graph["edges"][row["edge_id"]]
        append("concepts", {"id": target, "kind": "partner_type", "name": row["partner"],
                            "source_ids": row["source_ids"], "ai_generated": row["ai_generated"]})
        append("edges", {
            "id": f"hypothesis:{hid}", "proposal_id": hid, "predicate": "potential_partner_type",
            "subject": row["subject"], "object": target, "field": row["field"],
            "condition": row["condition"], "uncertainty": row["uncertainty"],
            **annotation("hypothesis", row["source_ids"], edge["fact_refs"], row["ai_generated"]),
        })

    nodes = [*graph["concepts"].values(), *graph["entities"].values()]
    edges = list(graph["edges"].values())
    return graph, {"nodes": nodes, "edges": edges, "holds": holds}


def _compare(earlier, industry, mapping, reinforcement, holds):
    old_ids = {row["id"] for key in _STRUCTURE for row in earlier.get("industry", {}).get(key, [])}
    new_ids = [row["id"] for key in _STRUCTURE for row in industry[key]]
    return {
        "reused": [key for key in new_ids if key in old_ids],
        "added": [key for key in new_ids if key not in old_ids],
        **_mapping_changes(earlier.get("remapping", {"mapped": []}), mapping),
        "applied_reinforcements": reinforcement["applied"],
        "holds": holds,
    }


def run(inputs: Path, output: Path, catalog: Path, previous: Path | None = None) -> dict:
    """Validate and save each stage, leaving later stages blocked at the first gap."""
    output = _prepare_output(output, inputs, catalog, previous)
    status = {"stages": []}
    prior = {}
    artifacts = {}

    def stage(number, action, *, registration=None, expected=None, uses=()):
        name = _STAGE_FILES[number - 1]
        row = {"stage": number, "status": "blocked", "inputs": [], "output": None,
               "checks": {}, "issues": []}
        stages = status["stages"]
        if stages and stages[-1]["status"] != "complete":
            row["issues"].append(f"선행 단계 {number - 1}이 완료되지 않았습니다.")
            stages.append(row)
            return None
        for dependency in uses:
            row["inputs"].append(_input_ref(dependency, artifacts[dependency]))
        stages.append(row)
        try:
            payload = None
            if registration:
                path = inputs / registration
                try:
                    payload, digest = _read_json(path)
                except FileNotFoundError:
                    row["status"] = "waiting"
                    row["issues"].append(f"필수 등록 입력이 없습니다. {registration}")
                    return None
                row["inputs"].append(_input_ref(registration, digest))
                if not isinstance(payload, expected):
                    raise ValueError(f"등록 입력의 형식을 확인하세요. {registration}")
            result = action(payload, row)
            row["output_sha256"] = artifacts[name] = _write_json(output / name, result)
            row["output"] = name
            row["status"] = "complete"
            row["checks"] = {key: len(value) for key, value in result.items()
                             if isinstance(value, (list, dict))}
        except _INVALID as error:
            row["status"] = "invalid"
            row["issues"].append(str(error))
            return None
        return result

    def inspect_catalog(_, row):
        manifest = catalog_manifest(catalog)
        row["inputs"].append(_input_ref(catalog.name, manifest["sha256"]))
        prior.update(_read_previous(previous, manifest, row["inputs"]))
        return manifest

    manifest = stage(1, inspect_catalog)

    def inspect_scope(scope, _):
        current_analysis = analyze(manifest, scope)
        earlier = prior.get("02-analysis.json")
        result = _merge_analysis(earlier, current_analysis) if earlier else current_analysis
        result["fields"] = list(dict.fromkeys((earlier or {}).get("fields", []) + scope["fields"]))
        result["registration"] = scope
        return result

    analysis = stage(2, inspect_scope, registration="scope.json", expected=dict, uses=("01-catalog.json",))

    def research_questions(_, __):
        scope = analysis["registration"]
        question_draft = derive_questions(analysis, scope)["questions"]
        earlier = prior.get("03-questions.json", {}).get("questions", [])
        return {"questions": _merge_rows(earlier, question_draft, lambda row: row["id"], "질문")}

    questions = stage(3, research_questions, uses=("02-analysis.json",))
    evidence = stage(4, lambda rows, _: _register(questions, rows, prior.get("04-evidence.json")),
                     registration="sources.json", expected=list, uses=("03-questions.json",))

    earlier = prior.get("07-reinforcement.json", {})
    industry = stage(5, lambda draft, _: derive_industry(evidence, draft, earlier.get("industry")),
                     registration="industry.json", expected=dict, uses=("04-evidence.json",))

    def map_sample(draft, _):
        snapshot = read_catalog(catalog)
        if _digest(catalog.read_bytes()) != manifest["sha256"]:
            raise ValueError("카탈로그 SHA-256이 실행 중 변경되었습니다.")
        draft = _mapping_draft(earlier.get("mapping_registration"), draft)
        return {**map_catalog(snapshot, analysis, evidence, industry, draft), "mapping_registration": draft}

    mapping = stage(6, map_sample, registration="mappings.json", expected=dict,
                    uses=("01-catalog.json", "02-analysis.json", "04-evidence.json", "05-industry.json"))

    def finalize(edits, _):
        snapshot = read_catalog(catalog)
        if _digest(catalog.read_bytes()) != manifest["sha256"]:
            raise ValueError("카탈로그 SHA-256이 실행 중 변경되었습니다.")
        reinforcement = reinforce(industry, mapping, evidence, edits)
        updated = reinforcement["industry"]
        draft = mapping["mapping_registration"]
        remapping = map_catalog(snapshot, analysis, evidence, updated, draft)
        internal, exported = _project(snapshot, analysis, evidence, updated, remapping)
        holds = [
            {"stage": number, **row}
            for number, rows in (
                (4, evidence["holds"]), (5, updated["holds"]), (6, remapping["holds"]),
                (7, reinforcement["holds"] + exported["holds"]),
            ) for row in rows
        ]
        comparison = _compare(earlier, updated, remapping, reinforcement, holds)
        save_graph(output / "knowledge.sqlite3", internal)
        _write_json(output / "graph.json", exported)
        _write_json(output / "compare.json", comparison)
        return {**reinforcement, "remapping": remapping, "mapping_registration": draft,
                "mapping_comparison": _mapping_changes(mapping, remapping)}

    stage(7, finalize, registration="reinforcements.json", expected=list,
          uses=("01-catalog.json", "02-analysis.json", "04-evidence.json", "05-industry.json", "06-mapping.json"))
    (output / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return status


def main(argv=None):
    parser = argparse.ArgumentParser(description="등록된 산업 지식 파이프라인을 로컬에서 실행합니다.")
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args(argv)
    try:
        status = run(args.inputs, args.output, _CATALOG, args.previous)
    except (OSError, ValueError) as error:
        print(f"실행을 시작하지 못했습니다. {error}", file=sys.stderr)
        return 1
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if all(row["status"] == "complete" for row in status["stages"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())

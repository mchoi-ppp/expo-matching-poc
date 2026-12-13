"""Persist the assembled graph, current results and local review history."""

import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from catalog import read_catalog
from graph import assemble
from reasoning import evaluate, support_ids
from sources import index_sources


_SCHEMA = Path(__file__).with_name("schema.sql")
_LEGACY = _SCHEMA.resolve().parent.parent / "poc-catalog-analysis"
_SECTIONS = {"claim": "claims", "concept": "concepts", "entity": "entities", "edge": "edges"}
_STATES = {"승인", "보류", "반려"}


def _connect(db, mode):
    path = db.resolve()
    if mode != "ro" and path.is_relative_to(_LEGACY):
        raise ValueError("SQLite 파일은 기존 카탈로그 분석 경로 밖에 두세요.")
    if mode != "rwc" and not db.is_file():
        raise FileNotFoundError(db)
    conn = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _json(value):
    return json.dumps(value, ensure_ascii=False)


def _items(graph):
    items = {}
    for kind, section in _SECTIONS.items():
        source = graph["sources"] if kind == "claim" else graph
        items.update((key, (kind, row)) for key, row in source[section].items())
    items.update((row["id"], ("proposal", row)) for row in graph["proposals"])
    return items


def _version_rows(graph, items, previous):
    catalog = graph["catalog"]
    baseline = defaultdict(list)
    for row in catalog["baseline"]:
        baseline[row["group_id"]].append(row)
    for key, (kind, row) in items.items():
        support = support_ids(graph, key)
        payload = [kind, row,
                   [(dep, items.get(dep)) for dep in support["item_ids"]],
                   [(pair, catalog["facts"].get(pair)) for pair in support["fact_keys"]]]
        group_id = row.get("group_id")
        if kind == "proposal":
            payload.append(baseline[group_id])
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        fingerprint = hashlib.sha256(encoded).hexdigest()
        old_fingerprint, old_revision = previous.get(key, (None, None))
        revision = old_revision if old_fingerprint == fingerprint else uuid4().hex
        yield (key, kind, group_id if group_id in catalog["groups"] else None,
               row.get("original_id") if kind == "claim" else None, fingerprint, revision, _json(row))


def _write_graph(conn, graph):
    catalog = graph["catalog"]
    items = _items(graph)
    previous = {key: (fingerprint, revision) for key, fingerprint, revision in
                conn.execute("SELECT id, fingerprint, revision FROM review_items")}
    for table in ("review_items", "originals", "catalog_groups", "catalog_documents", "graph_metadata"):
        conn.execute(f"DELETE FROM {table}")
    conn.executemany("INSERT INTO catalog_groups VALUES (?, ?)",
                     ((key, _json(row)) for key, row in catalog["groups"].items()))
    documents = dict.fromkeys((row["image_id"], row["page_id"]) for group in catalog["groups"].values()
                              for row in group.get("memberships", []))
    conn.executemany("INSERT INTO catalog_documents VALUES (?, ?)", documents)
    conn.executemany("INSERT INTO catalog_facts VALUES (?, ?, ?)",
                     ((*pair, _json({k: v for k, v in row.items() if k != "evidence"}))
                      for pair, row in catalog["facts"].items()))
    for pair, fact in catalog["facts"].items():
        for position, quote in enumerate(fact["evidence"]):
            document = quote.get("image_id"), quote.get("page_id")
            linked = document if document in documents else (None, None)
            conn.execute("INSERT INTO catalog_quotes VALUES (?, ?, ?, ?, ?, ?)",
                         (*pair, position, *linked, _json(quote)))
    conn.executemany("INSERT INTO originals VALUES (?, ?)",
                     ((key, _json(row)) for key, row in graph["sources"]["originals"].items()))
    conn.executemany("INSERT INTO review_items VALUES (?, ?, ?, ?, ?, ?, ?)", _version_rows(graph, items, previous))

    nodes = {**graph["entities"], **graph["concepts"]}
    edges = graph["edges"]
    claims = graph["sources"]["claims"]
    for key, edge in edges.items():
        subject, predicate, object_id = edge.get("subject"), edge.get("predicate"), edge.get("object")
        role, product = edge.get("role"), edge.get("product")
        role_link = role if isinstance(role, str) and nodes.get(role, {}).get("kind") == "role" else None
        product_link = None
        if predicate == "has_role" and isinstance(product, str) and nodes.get(product, {}).get("kind") == "product":
            product_link = product
        conn.execute("INSERT INTO edges VALUES (?, ?, ?, ?, ?, ?)",
                     (key, subject if subject in nodes else None, predicate, object_id if object_id in nodes else None,
                      role_link, product_link))
    for key, (kind, row) in items.items():
        group_id = row.get("group_id")
        conn.executemany("INSERT INTO item_facts VALUES (?, ?, ?)",
                         ((key, group_id, fid) for fid in dict.fromkeys(row.get("fact_ids", []))
                          if (group_id, fid) in catalog["facts"]))
        source_ids = row.get("source_ids")
        if isinstance(source_ids, list):
            conn.executemany("INSERT INTO item_claims VALUES (?, ?)",
                             ((key, sid) for sid in dict.fromkeys(sid for sid in source_ids if isinstance(sid, str))
                              if sid in claims))
        edge_id = row.get("edge_id")
        if kind == "proposal" and isinstance(edge_id, str) and edge_id in edges:
            conn.execute("INSERT INTO proposal_edges VALUES (?, ?)", (key, edge_id))
    conn.executemany("INSERT INTO graph_metadata VALUES (?, ?)", (
        ("baseline", _json(catalog["baseline"])),
        ("classifications", _json(graph["classifications"])),
        ("issues", _json(graph["issues"])),
    ))


def _read_graph(conn):
    groups = {key: json.loads(payload) for key, payload in
              conn.execute("SELECT id, payload FROM catalog_groups ORDER BY rowid")}
    facts = {(gid, fid): {**json.loads(payload), "evidence": []} for gid, fid, payload in
             conn.execute("SELECT group_id, fact_id, payload FROM catalog_facts ORDER BY rowid")}
    for gid, fid, payload in conn.execute("SELECT group_id, fact_id, payload FROM catalog_quotes ORDER BY position"):
        facts[gid, fid]["evidence"].append(json.loads(payload))
    originals = {key: json.loads(payload) for key, payload in
                 conn.execute("SELECT id, payload FROM originals ORDER BY rowid")}
    items = {section: {} for section in _SECTIONS.values()}
    proposals = []
    for key, kind, payload in conn.execute("SELECT id, kind, payload FROM review_items ORDER BY rowid"):
        if kind == "proposal":
            proposals.append(json.loads(payload))
        else:
            items[_SECTIONS[kind]][key] = json.loads(payload)
    metadata = {key: json.loads(payload) for key, payload in conn.execute("SELECT * FROM graph_metadata")}
    return {
        "catalog": {"groups": groups, "facts": facts, "baseline": metadata.pop("baseline")},
        "sources": {"originals": originals, "claims": items.pop("claims")},
        "proposals": proposals,
        **items,
        **metadata,
    }


def _review_history(conn):
    history = defaultdict(list)
    for item, revision, state, note, recorded_at in conn.execute(
        "SELECT item_id, revision, state, note, recorded_at FROM review_history ORDER BY sequence DESC"
    ):
        history[item].append({"revision": revision, "state": state, "note": note, "recorded_at": recorded_at})
    return history


def _current(history, revision):
    return next((row for row in history if row["revision"] == revision), {"state": "미검토", "note": ""})


def _save_results(conn, graph):
    history = _review_history(conn)
    decisions = {key: _current(history[key], revision)["state"]
                 for key, revision in conn.execute("SELECT id, revision FROM review_items")}
    results = evaluate(graph, decisions)
    conn.execute("DELETE FROM results")
    conn.executemany("INSERT INTO results VALUES (?, ?)", ((key, _json(row)) for key, row in results.items()))


def _queue(conn, graph, results):
    rows = _items(graph)
    history = _review_history(conn)
    issues = {}
    for issue in graph["issues"]:
        issues.setdefault(issue["id"], issue["reason"])
    reasons = {row["id"]: row["reason"] for group in results.values() for row in group["holds"] if "id" in row}
    aliases = defaultdict(set)
    for key, concept in graph["concepts"].items():
        names = concept.get("aliases", [])
        for name in [concept.get("name"), *(names if isinstance(names, list) else [])]:
            if isinstance(name, str) and name.strip():
                aliases[name.strip().casefold(), _json(concept.get("context"))].add(key)
    ambiguous = {key for keys in aliases.values() if len(keys) > 1 for key in keys}
    queue = []
    for key, revision in conn.execute("SELECT id, revision FROM review_items ORDER BY rowid"):
        kind, row = rows[key]
        issue = issues.get(key) or (row.get("reason", "") if kind == "claim" else "")
        if not issue and key in ambiguous:
            issue = "같은 표현이 같은 맥락의 여러 개념에 연결되어 있습니다."
        reason = issue or reasons.get(key, "")
        priority = 0 if row.get("conflict") else 1 if issue else 2 if reason else 3
        current = _current(history[key], revision)
        queue.append((key, {"kind": kind, "group_id": row.get("group_id"), "revision": revision,
                            "state": current["state"], "note": current["note"],
                            "history": history[key], "reason": reason, "priority": priority}))
    return dict(sorted(queue, key=lambda entry: entry[1]["priority"]))


def refresh(db: Path, catalog: Path, inputs: Path) -> None:
    """Validate inputs and replace the current graph and results atomically."""
    rows = json.loads((inputs / "sources.json").read_text(encoding="utf-8"))
    sources = index_sources(rows)
    for row in rows:
        if isinstance(row.get("ai_generated"), bool):
            sources["claims"][row["id"]]["ai_generated"] = row["ai_generated"]
    knowledge = json.loads((inputs / "knowledge.json").read_text(encoding="utf-8"))
    graph = assemble(read_catalog(catalog), sources, knowledge)
    save_graph(db, graph)


def save_graph(db: Path, graph: dict) -> None:
    """Replace the current graph and results in a single transaction."""
    with closing(_connect(db, "rwc")) as conn, conn:
        conn.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA.read_text(encoding="utf-8"))
        _write_graph(conn, graph)
        _save_results(conn, graph)


def snapshot(db: Path) -> dict:
    """Read graph, results and review state from one committed snapshot."""
    with closing(_connect(db, "ro")) as conn, conn:
        conn.execute("BEGIN")
        graph = _read_graph(conn)
        results = {key: json.loads(payload) for key, payload in
                   conn.execute("SELECT group_id, payload FROM results ORDER BY rowid")}
        queue = _queue(conn, graph, results)
        return {"graph": graph, "results": results,
                "decisions": {key: row["state"] for key, row in queue.items()}, "queue": queue}


def decide(db: Path, item: str, revision: str, state: str, note: str) -> None:
    """Record a decision for the current revision and recompute its effects."""
    if state not in _STATES or not isinstance(note, str):
        raise ValueError("승인·보류·반려 중 하나와 의견을 입력하세요.")
    with closing(_connect(db, "rw")) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT revision FROM review_items WHERE id = ?", (item,)).fetchone()
        if current != (revision,):
            raise ValueError("검토 항목이 없거나 근거가 변경됐습니다. 검토 목록을 다시 확인하세요.")
        conn.execute("INSERT INTO review_history (item_id, revision, state, note) VALUES (?, ?, ?, ?)",
                     (item, revision, state, note))
        _save_results(conn, _read_graph(conn))

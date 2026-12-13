"""Trace catalog clues and the public research questions they inform."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from catalog import _read_assignments, read_catalog


def catalog_manifest(path: Path) -> dict:
    """Identify the snapshot, its groups and document pages, and citation issues."""
    path = path.resolve()
    digest = sha256(path.read_bytes()).hexdigest()
    catalog = read_catalog(path)
    images, _ = _read_assignments(path)
    documents = {
        (image["id"], page["id"]): {
            "image_id": image["id"], "page_id": page["id"], "filename": image.get("filename"),
        }
        for image in images
        for page in image.get("modes", {}).get("standard", {}).get("pages", [])
    }
    issues = [
        {"group_id": group_id, "fact_id": fact_id, "ref": citation.get("ref"),
         "citation_index": index, "reason": citation["issue"]}
        for (group_id, fact_id), fact in catalog["facts"].items()
        for index, citation in enumerate(fact["evidence"])
        if not citation["usable"]
    ]
    issues.extend(
        {"group_id": group_id, "image_id": row["image_id"], "page_id": row["page_id"],
         "reason": "missing_document"}
        for group_id, group in catalog["groups"].items()
        for row in group.get("memberships", [])
        if (row["image_id"], row["page_id"]) not in documents
    )
    return {"path": str(path), "sha256": digest, "groups": list(catalog["groups"]),
            "documents": list(documents.values()), "issues": issues}


def analyze(manifest: dict, scope: dict) -> dict:
    """Collect confirmed facts with usable quotations from classified samples."""
    path = Path(manifest["path"])
    if sha256(path.read_bytes()).hexdigest() != manifest["sha256"]:
        raise ValueError("Catalog snapshot SHA-256 differs from the manifest")
    catalog = read_catalog(path)
    facts_by_group = defaultdict(list)
    for (group_id, fact_id), fact in catalog["facts"].items():
        facts_by_group[group_id].append((fact_id, fact))

    groups, clues, gaps = [], [], []
    sample_ids = set()
    for sample in scope["samples"]:
        group_id, industry_field = sample["group_id"], sample["field"]
        if group_id in sample_ids:
            raise ValueError(f"Duplicate catalog sample: {group_id}")
        if industry_field is not None and industry_field not in scope["fields"]:
            raise ValueError(f"Catalog sample outside scope: {group_id} ({industry_field})")
        sample_ids.add(group_id)
        record = catalog["groups"].get(group_id)
        group = {"group_id": group_id, "field": industry_field}
        groups.append(group)
        if record is None:
            gaps.append({**group, "reason": "missing_catalog_group"})
            continue
        group.update(name=record.get("name"), documents=record.get("memberships", []))
        if industry_field is None:
            gaps.append({"group_id": group_id, "field": None, "reason": "unclassified_sample"})
            continue
        if not facts_by_group[group_id]:
            gaps.append({"group_id": group_id, "field": industry_field, "reason": "no_catalog_facts"})
        for fact_id, fact in facts_by_group[group_id]:
            pointers = defaultdict(list)
            for index, citation in enumerate(fact["evidence"]):
                if citation["usable"]:
                    pointers[citation["ref"]].append({
                        "citation_index": index, "image_id": citation["image_id"],
                        "page_id": citation["page_id"], "preview": citation.get("preview"),
                    })
            if fact.get("status") != "확인" or not pointers:
                gaps.append({
                    "group_id": group_id, "field": industry_field, "fact_id": fact_id,
                    "catalog_field": fact.get("field"), "status": fact.get("status"),
                    "reason": "unconfirmed_fact" if fact.get("status") != "확인" else "no_usable_quote",
                })
                continue
            for ref, quote_pointers in pointers.items():
                locations = {(pointer["image_id"], pointer["page_id"]) for pointer in quote_pointers}
                if len(locations) > 1:
                    gaps.append({
                        "group_id": group_id, "fact_id": fact_id, "ref": ref,
                        "field": industry_field, "catalog_field": fact.get("field"),
                        "reason": "ambiguous_quote_location", "quote_pointers": quote_pointers,
                    })
                    continue
                clues.append({
                    "group_id": group_id, "fact_id": fact_id, "ref": ref,
                    "field": fact.get("field"), "industry_field": industry_field,
                    "image_id": quote_pointers[0]["image_id"], "page_id": quote_pointers[0]["page_id"],
                    "quote_pointers": quote_pointers,
                })
    return {"groups": groups, "clues": clues, "gaps": gaps,
            "baseline": [row for row in catalog["baseline"] if row["group_id"] in sample_ids]}


def derive_questions(analysis: dict, scope: dict) -> dict:
    """Link each question to its relevant scope and referenceable clues."""
    questions = []
    topic_ids = set()
    for topic in scope["topics"]:
        topic_id = topic["id"]
        if topic_id in topic_ids:
            raise ValueError(f"Duplicate research topic ID: {topic_id}")
        topic_ids.add(topic_id)
        field = topic["field"]
        catalog_fields = topic["fields"]
        clue_refs, gaps = [], []
        if catalog_fields:
            if field not in scope["fields"]:
                raise ValueError(f"Research topic outside scope: {topic['id']} ({field})")
            clue_refs = [
                {key: clue[key] for key in ("group_id", "fact_id", "ref")}
                for clue in analysis["clues"]
                if clue["industry_field"] == field and clue["field"] in catalog_fields
            ]
            if not clue_refs:
                gaps = [
                    gap for gap in analysis["gaps"]
                    if gap["field"] == field and
                    ("catalog_field" not in gap or gap["catalog_field"] in catalog_fields)
                ]
                if not gaps:
                    gaps = [{"field": field, "catalog_fields": catalog_fields,
                             "reason": "no_matching_clues"}]
        question = {key: topic[key] for key in ("id", "field", "question", "evidence_type", "priority")}
        questions.append({
            **question, "scope": "catalog" if catalog_fields else "industry",
            "scope_fields": [field] if catalog_fields else scope["fields"],
            "clue_refs": clue_refs, "gaps": gaps,
        })
    return {"questions": questions}

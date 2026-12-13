"""Read the legacy catalog snapshot without evaluating its JavaScript."""

import json
import re
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from unicodedata import normalize


def _invalid_json_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _read_assignments(path):
    source = path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder(parse_constant=_invalid_json_constant)
    assignment = re.compile(r"\s*window\.(REVIEW_IMAGES|REVIEW_GROUPS)\s*=\s*")
    delimiter = re.compile(r"\s*;")
    values = {}
    offset = 0
    for _ in range(2):
        match = assignment.match(source, offset)
        if not match or match[1] in values:
            raise ValueError("Expected separate REVIEW_IMAGES and REVIEW_GROUPS assignments")
        value, end = decoder.raw_decode(source, match.end())
        semicolon = delimiter.match(source, end)
        if not isinstance(value, list) or not semicolon:
            raise ValueError(f"Expected a JSON array followed by a semicolon for {match[1]}")
        values[match[1]] = value
        offset = semicolon.end()
    if source[offset:].strip():
        raise ValueError("Unexpected content after the catalog assignments")
    return values["REVIEW_IMAGES"], values["REVIEW_GROUPS"]


class _TableText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _compact(text):
    return "".join(normalize("NFC", text).split())


def _element_text(element):
    text = element["text"]
    if element.get("category") == "table" and "<table" in text.lower():
        parser = _TableText()
        parser.feed(text)
        parser.close()
        text = " ".join(parser.parts)
    return _compact(text)


def _check_citation(citation, documents, elements):
    image = citation.get("image_id")
    page = citation.get("page_id")
    ref = citation.get("ref")
    quote = _compact(citation.get("quote") or "")
    roles = documents.get((image, page), [])
    text = elements.get((image, page, ref))
    if not (image and page and ref and quote):
        issue = "missing"
    elif not any(row["role"] != "문서에 표시된 관련 업체"
                 or row.get("evidence_reference") == ref for row in roles):
        issue = "mismatch"
    elif text is None:
        issue = "missing"
    elif quote not in text:
        issue = "mismatch"
    else:
        return {**citation, "usable": True}
    return {**citation, "usable": False, "issue": issue}


def read_catalog(path: Path) -> dict:
    """Read groups by ID, facts by (group ID, fact ID), and legacy hypotheses."""
    images, recorded_groups = _read_assignments(path)
    groups = {group["id"]: group for group in recorded_groups}
    if len(groups) != len(recorded_groups):
        raise ValueError("Duplicate catalog group ID")

    elements = {}
    for image in images:
        for page in image.get("modes", {}).get("standard", {}).get("pages", []):
            for element in page.get("structure", []):
                if (element.get("image_id"), element.get("page_id")) == (image["id"], page["id"]):
                    elements[image["id"], page["id"], element["ref"]] = _element_text(element)

    facts = {}
    baseline = []
    for group_id, record in groups.items():
        result = record.get("result") or {}
        group = {**record, "result": {key: value for key, value in result.items() if key != "companies"}}
        memberships = record.get("memberships", [])
        group["participant_label"] = any(row["role"] == "참가업체" for row in memberships)
        groups[group_id] = group

        documents = defaultdict(list)
        for row in memberships:
            documents[row["image_id"], row["page_id"]].append(row)
        for company in result.get("companies", []):
            for fact in company.get("facts", []):
                key = group_id, fact["id"]
                if key in facts:
                    raise ValueError(f"Duplicate catalog fact ID: {key}")
                citations = [_check_citation(citation, documents, elements)
                             for citation in fact.get("evidence", [])]
                facts[key] = {**fact, "evidence": citations}
            for hypothesis in company.get("hypotheses", []):
                if not hypothesis["facts"]:
                    coverage = "missing"
                elif hypothesis["unlinked"]:
                    coverage = "partial"
                else:
                    coverage = "complete"
                baseline.append({**hypothesis, "group_id": group_id, "coverage": coverage})
    return {"groups": groups, "facts": facts, "baseline": baseline}

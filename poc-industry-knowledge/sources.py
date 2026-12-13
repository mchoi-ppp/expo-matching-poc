"""Index public references and determine which factual summaries are usable."""

from datetime import date
from urllib.parse import urlsplit


def _has_text(value):
    return isinstance(value, str) and bool(value.strip())


def _is_date(value):
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _is_public_url(value):
    if not _has_text(value) or any(char.isspace() for char in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in ("https", "http") and bool(url.hostname)
    except ValueError:
        return False


def _is_case(claim):
    parties = claim.get("parties", [])
    event_date = claim.get("event_date", "")
    if len(event_date) == 4:
        event_date += "-01-01"
    return (
        claim["usable"]
        and _has_text(claim.get("case_id"))
        and len({party.strip().casefold() for party in parties}) >= 2
        and _is_date(event_date)
    )


def index_sources(rows: list[dict]) -> dict:
    if not isinstance(rows, list):
        raise ValueError("공개 자료 입력은 주장 목록이어야 합니다.")

    originals = {}
    claims = {}
    required = ("publisher", "title", "url", "scope", "location", "claim", "field")
    for row in rows:
        if not isinstance(row, dict) or not all(
            _has_text(row.get(key)) for key in ("id", "original_id")
        ):
            raise ValueError("공개 자료에는 비어 있지 않은 주장 ID와 원문 ID가 필요합니다.")
        claim_id = row["id"]
        original_id = row["original_id"]
        if claim_id in claims:
            raise ValueError(f"공개 주장 ID가 중복됩니다. {claim_id}")
        original = originals.setdefault(original_id, {"id": original_id, "claim_ids": []})
        if len(originals) > 50:
            raise ValueError("공개 원문은 보완 자료를 포함해 최대 50건입니다.")
        original["claim_ids"].append(claim_id)

        allowed = row.get("allowed") is True
        claim = {"id": claim_id, "original_id": original_id, "allowed": allowed}
        if _is_public_url(row.get("url")):
            claim["url"] = row["url"]
        if _has_text(row.get("location")):
            claim["location"] = row["location"]

        reason = ""
        if allowed:
            for key in ("publisher", "title", "scope", "claim", "field", "case_id", "event_date"):
                if _has_text(row.get(key)):
                    claim[key] = row[key]
            for key in ("published_at", "checked_at", "as_of"):
                if _is_date(row.get(key)):
                    claim[key] = row[key]
            parties = row.get("parties")
            if isinstance(parties, list) and all(_has_text(party) for party in parties):
                claim["parties"] = list(parties)
            claim["conflict"] = row.get("conflict", False) is not False
            current_status = row.get("current_status", False)
            claim["current_status"] = current_status is True
            if claim["conflict"]:
                reason = "공개 자료의 주장에 충돌이 있습니다."
            elif any(key not in claim for key in required):
                reason = "발행처·제목·링크·범위·위치·주장·분야 중 빠졌거나 잘못된 항목이 있습니다."
            elif "published_at" not in claim and "checked_at" not in claim:
                reason = "확인 가능한 발행일 또는 확인일이 없습니다."
            elif not isinstance(current_status, bool):
                reason = "현재 상태 표시에는 참 또는 거짓 값이 필요합니다."
            elif current_status and "as_of" not in claim:
                reason = "현재 상태 주장에 확인 가능한 적용일이 없습니다."
        else:
            reason = "자료의 저장·인용 조건을 확인하지 못했습니다."

        claim["reason"] = reason
        claim["usable"] = not reason
        claim["case_eligible"] = _is_case(claim)
        claims[claim_id] = claim

    return {"originals": originals, "claims": claims}

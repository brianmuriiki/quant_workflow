"""Hypothesis generator prioritizing UNDERUTILISED & mixed field combinations.

Generates falsifiable economic hypotheses independently of single expressions,
strictly requiring exactly 2 or 3 distinct verified fields compatible with the
target region/universe/delay.
"""

from __future__ import annotations

import hashlib
from typing import Any

COMBINATION_PATTERNS = (
    "2_underutilised",
    "1_underutilised_1_established",
    "3_underutilised",
    "2_underutilised_1_established",
    "2_established",
    "3_mixed",
)


def classify_field_utilization(field: dict[str, Any]) -> str:
    """Evidence-based field utilization classification.

    Uses explicit ``underutilized`` metadata when present, else user/alpha
    counts (never invents missing counts). Returns ``UNDERUTILISED``,
    ``ESTABLISHED``, or ``UNKNOWN``.
    """
    flag = field.get("underutilized")
    if flag is True:
        return "UNDERUTILISED"
    if flag is False:
        return "ESTABLISHED"
    alpha_count = field.get("alpha_count")
    user_count = field.get("user_count")
    if isinstance(alpha_count, (int, float)) and alpha_count < 25:
        return "UNDERUTILISED"
    if isinstance(user_count, (int, float)) and user_count < 15:
        return "UNDERUTILISED"
    if isinstance(alpha_count, (int, float)) and alpha_count >= 25:
        return "ESTABLISHED"
    if isinstance(user_count, (int, float)) and user_count >= 15:
        return "ESTABLISHED"
    return "UNKNOWN"


def _verified_fields(field_catalogue: dict, region: str, universe: str, delay: int) -> list[dict]:
    unverified = {"", "metadata_only", "category_metadata", "requested_unverified", "unverified", "inferred", "unknown"}
    out = []
    for field in (field_catalogue or {}).get("fields", []):
        if not isinstance(field, dict) or not field.get("id"):
            continue
        if str(field.get("type") or "").upper() == "GROUP":
            continue
        for obs in field.get("compatibility", []) or []:
            if not isinstance(obs, dict):
                continue
            ev = str(obs.get("evidence") or "").strip().lower()
            if (
                obs.get("region") == region
                and obs.get("universe") == universe
                and int(obs.get("delay", -1)) == int(delay)
                and ev not in unverified
            ):
                out.append(field)
                break
    return sorted(out, key=lambda item: str(item["id"]))


def _pick_tuple(pool: list[dict], count: int, offset: int) -> list[dict] | None:
    if len(pool) < count:
        return None
    picked = []
    seen = set()
    for step in range(len(pool)):
        candidate = pool[(offset + step) % len(pool)]
        cid = str(candidate["id"])
        if cid not in seen:
            picked.append(candidate)
            seen.add(cid)
        if len(picked) == count:
            return picked
    return None


def _mix_datasets(fields: list[dict]) -> list[dict]:
    """Alternate datasets, so neighbouring picks are not near-identical fields."""
    position: dict[str, int] = {}
    keyed = []
    for field in fields:
        dataset = str(field.get("dataset_id") or "")
        position[dataset] = position.get(dataset, -1) + 1
        keyed.append((position[dataset], dataset, field))
    return [item[2] for item in sorted(keyed, key=lambda item: item[:2])]


def _build_rationale(fields: list[dict], pattern: str, region: str, universe: str, delay: int) -> tuple[str, str]:
    labels = [f"{f['id']} ({f.get('category') or 'unknown'}/{classify_field_utilization(f)})" for f in fields]
    rationale = (
        f"Tests whether combining {', '.join(labels)} [{pattern}] captures "
        f"complementary, orthogonal return drivers in {region} {universe} D{delay}."
    )
    cats = sorted({str(f.get("category") or "unknown") for f in fields})
    if len(cats) >= 2:
        expected = (
            f"Cross-category interaction across {', '.join(cats)} should reduce "
            "single-factor drawdown and improve risk-adjusted Sharpe/Fitness."
        )
    else:
        expected = (
            f"Joint signal combining distinct {cats[0]} indicators should cancel "
            "idiosyncratic measurement noise and stabilize turnover."
        )
    return rationale, expected


def generate_hypotheses(
    field_catalogue: dict,
    region: str,
    universe: str,
    delay: int = 1,
    *,
    limit: int = 6,
    offset: int = 0,
    existing_field_sets: set[tuple[str, ...]] | None = None,
) -> list[dict]:
    """Generate diverse 2- and 3-field hypotheses including UNDERUTILISED mixes."""
    region_u = str(region).upper()
    pool = _mix_datasets(_verified_fields(field_catalogue, region_u, universe, delay))
    if len(pool) < 2:
        return []

    under = [f for f in pool if classify_field_utilization(f) == "UNDERUTILISED"]
    estab = [f for f in pool if classify_field_utilization(f) == "ESTABLISHED"]
    seen_sets = set(existing_field_sets or set())
    hypotheses: list[dict] = []

    def _assemble(pattern: str, idx: int) -> list[dict] | None:
        if pattern == "2_underutilised":
            return _pick_tuple(under, 2, idx)
        if pattern == "3_underutilised":
            return _pick_tuple(under, 3, idx)
        if pattern == "1_underutilised_1_established":
            if not under or not estab:
                return None
            a = under[idx % len(under)]
            b = next((e for e in estab[idx % len(estab):] + estab if e["id"] != a["id"]), None)
            return [a, b] if b else None
        if pattern == "2_underutilised_1_established":
            if len(under) < 2 or not estab:
                return None
            pair = _pick_tuple(under, 2, idx)
            if not pair:
                return None
            ids = {f["id"] for f in pair}
            c = next((e for e in estab[idx % len(estab):] + estab if e["id"] not in ids), None)
            return pair + [c] if c else None
        if pattern == "2_established":
            return _pick_tuple(estab, 2, idx)
        if pattern == "3_mixed":
            return _pick_tuple(pool, 3, idx)
        return None

    attempts = 0
    cursor = offset
    while len(hypotheses) < limit and attempts < max(24, limit * 8):
        pattern = COMBINATION_PATTERNS[(offset + attempts) % len(COMBINATION_PATTERNS)]
        picked = _assemble(pattern, cursor)
        attempts += 1
        cursor += 1
        if not picked:
            continue
        fids = tuple(sorted(str(f["id"]) for f in picked))
        if len(fids) not in (2, 3) or fids in seen_sets:
            continue
        seen_sets.add(fids)
        rationale, expected = _build_rationale(picked, pattern, region_u, universe, delay)
        hid = "H-OPT-" + hashlib.sha256(
            f"{region_u}|{universe}|D{delay}|{'|'.join(fids)}".encode("utf-8")
        ).hexdigest()[:10]
        hypotheses.append({
            "hypothesis_id": hid,
            "title": f"{pattern}: {', '.join(fids)}",
            "economic_rationale": rationale,
            "expected_relationship": expected,
            "required_fields": list(fids),
            "field_count": len(fids),
            "field_mix_pattern": pattern,
            "underutilised_fields": sorted(
                str(f["id"]) for f in picked if classify_field_utilization(f) == "UNDERUTILISED"
            ),
            "dataset_ids": sorted({str(f.get("dataset_id")) for f in picked if f.get("dataset_id")}),
            "data_categories": sorted({str(f.get("category")) for f in picked if f.get("category")}),
            "region": region_u,
            "universe": universe,
            "delay": int(delay),
            "settings": {
                "instrumentType": "EQUITY",
                "language": "FASTEXPR",
                "region": region_u,
                "universe": universe,
                "delay": int(delay),
                "decay": 6,
                "neutralization": "SUBINDUSTRY",
                "truncation": 0.05,
            },
        })
    return hypotheses

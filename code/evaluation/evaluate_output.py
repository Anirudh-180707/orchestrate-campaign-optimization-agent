import csv
import json
import math
import sqlite3
from collections import defaultdict
from datetime import date
from pathlib import Path

FIELDS = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale",
]
VALID_STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}


def as_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def num(value):
    try:
        if value is None or value == "":
            return None
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_table(dataset, filename, table):
    con = sqlite3.connect(dataset / filename)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(f"SELECT * FROM {table}")]
    finally:
        con.close()


def parse_array(raw, field, errors):
    try:
        value = json.loads(raw or "[]")
    except Exception as exc:
        errors.append(f"{field} is invalid JSON ({type(exc).__name__})")
        return []
    if not isinstance(value, list):
        errors.append(f"{field} must be a JSON array")
        return []
    if any(not isinstance(item, dict) for item in value):
        errors.append(f"{field} must contain only objects")
        return []
    return value


def latest_limit(limits, scope_id, ad_id, cutoff):
    rows = [r for r in limits
            if str(r.get("scope_id")) == str(scope_id)
            and str(r.get("ad_id")) == str(ad_id)
            and as_date(r.get("effective_on")) is not None
            and as_date(r.get("effective_on")) <= cutoff
            and as_date(r.get("reported_on")) is not None
            and as_date(r.get("reported_on")) <= cutoff]
    rows.sort(key=lambda r: (as_date(r.get("effective_on")) or date.min,
                             as_date(r.get("reported_on")) or date.min,
                             str(r.get("limit_id", ""))))
    return rows[-1] if rows else None


def run(root):
    root = Path(root)
    dataset = root / "dataset"
    output = root / "output.csv"
    requests = read_csv(dataset / "marketing_requests.csv")
    with output.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        output_rows = list(reader)

    scopes = read_table(dataset, "case_scopes.sqlite", "case_scopes")
    ads = read_table(dataset, "ads.sqlite", "ads")
    limits = read_table(dataset, "ad_limits.sqlite", "ad_limits")

    req_by_id = {r["case_id"]: r for r in requests}
    scopes_by_id = {str(s["scope_id"]): s for s in scopes}
    ads_by_id = {str(a["ad_id"]): a for a in ads}
    rows_by_id = {r.get("case_id"): r for r in output_rows}
    output_ids = [r.get("case_id") for r in output_rows]
    duplicate_ids = sorted({cid for cid in output_ids if output_ids.count(cid) > 1})
    missing_ids = sorted(set(req_by_id) - set(output_ids))
    unexpected_ids = sorted(set(output_ids) - set(req_by_id))
    verdicts = []

    for req in requests:
        case_id = req["case_id"]
        row = rows_by_id.get(case_id)
        errors = []
        warnings = []
        if case_id in duplicate_ids:
            errors.append("duplicate output case_id")
        if case_id in missing_ids:
            errors.append("missing output case_id")
        if case_id in unexpected_ids:
            errors.append("unexpected output case_id")
        if row is None:
            errors.append("missing output record")
            verdicts.append((case_id, "FAIL", errors))
            continue

        arrays = {field: parse_array(row.get(field), field, errors) for field in FIELDS if field.endswith("_json")}
        allocations = arrays["allocations_json"]
        metrics = arrays["decision_metrics_json"]
        evidence = arrays["evidence_refs_json"]
        unallocated = num(row.get("unallocated_budget_usd"))
        budget = num(req.get("budget_usd")) or 0.0
        if unallocated is None or unallocated < -0.01:
            errors.append("unallocated budget is missing or negative")
        allocated_total = 0.0
        scope_totals = defaultdict(float)
        ad_totals = defaultdict(float)
        cutoff = as_date(req.get("as_of"))

        metric_index = {
            (str(m.get("ad_variant_id")), str((m.get("scope") or {}).get("scope_id"))): m
            for m in metrics
        }
        for allocation in allocations:
            ad_id = str(allocation.get("ad_variant_id"))
            scope_id = str((allocation.get("scope") or {}).get("scope_id"))
            amount = num(allocation.get("allocation_usd"))
            allocated_total += amount or 0.0
            scope_totals[scope_id] += amount or 0.0
            ad_totals[(scope_id, ad_id)] += amount or 0.0
            scope = scopes_by_id.get(scope_id)
            ad = ads_by_id.get(ad_id)
            if amount is None or amount <= 0:
                errors.append(f"{ad_id}/{scope_id}: allocation must be positive")
            if scope is None or str(scope.get("case_id")) != str(case_id):
                errors.append(f"{ad_id}/{scope_id}: scope does not belong to this case")
                continue
            if str(scope.get("eligible")).strip().lower() not in ("1", "1.0", "true"):
                errors.append(f"{ad_id}/{scope_id}: ineligible scope was funded")
            if ad is None or str(ad.get("campaign_id")) != str(req.get("campaign_id")):
                errors.append(f"{ad_id}: ad does not belong to the requested campaign")
            metric = metric_index.get((ad_id, scope_id))
            if metric is None:
                errors.append(f"{ad_id}/{scope_id}: no decision metric supports allocation")
            else:
                primary = metric.get("primary") or {}
                secondary = metric.get("secondary") or {}
                if primary.get("status") != "confirmed":
                    errors.append(f"{ad_id}/{scope_id}: funded primary metric is not confirmed")
                if secondary.get("status") != "confirmed" or secondary.get("meets_limit") is not True:
                    errors.append(f"{ad_id}/{scope_id}: funded secondary guardrail is not confirmed and passing")
            if scope is not None:
                scope_cap = num(scope.get("max_spend_usd"))
                if scope_cap is not None and scope_totals[scope_id] > scope_cap + 0.01:
                    errors.append(f"{scope_id}: allocations exceed aggregate scope cap")
            if cutoff is not None:
                limit = latest_limit(limits, scope_id, ad_id, cutoff)
                if limit is not None:
                    caps = [v for v in (num(limit.get("max_spend_usd")), num(limit.get("remaining_capacity"))) if v is not None]
                    if caps and ad_totals[(scope_id, ad_id)] > min(caps) + 0.01:
                        errors.append(f"{ad_id}/{scope_id}: allocation exceeds ad-specific cap")

        if abs((allocated_total + (unallocated or 0.0)) - budget) > 0.02:
            errors.append(f"allocation plus unallocated (${allocated_total + (unallocated or 0.0):.2f}) does not equal budget (${budget:.2f})")

        for metric in metrics:
            primary = metric.get("primary") or {}
            secondary = metric.get("secondary") or {}
            if primary.get("status") not in VALID_STATUSES:
                errors.append(f"{metric.get('ad_variant_id')}: invalid primary status")
            if secondary.get("status") not in VALID_STATUSES:
                errors.append(f"{metric.get('ad_variant_id')}: invalid secondary status")
            if secondary.get("meets_limit") not in (True, False, None):
                errors.append(f"{metric.get('ad_variant_id')}: invalid secondary meets_limit")
            if secondary.get("value") is None and secondary.get("meets_limit") is not None:
                errors.append(f"{metric.get('ad_variant_id')}: unknown secondary value must have null meets_limit")

        for comparison in arrays["comparisons_json"]:
            if comparison.get("status") not in ("analyzed", "proposed"):
                errors.append("comparison status must be analyzed or proposed")
            for key in ("arms", "varied", "held_fixed"):
                if not isinstance(comparison.get(key), list) or any(not isinstance(x, str) for x in comparison.get(key, [])):
                    errors.append(f"comparison {key} must be a list of strings")

        if not isinstance(row.get("rationale"), str) or not row.get("rationale", "").strip():
            errors.append("rationale is empty")
        if not evidence and allocations:
            errors.append("funded plan has no evidence references")

        verdict = "FAIL" if errors else ("PASS WITH WARNINGS" if warnings else "PASS")
        verdicts.append((case_id, verdict, errors + warnings))

    if header != FIELDS:
        header_error = f"CSV header mismatch: expected {FIELDS}, got {header}"
        verdicts = [(cid, "FAIL", reasons + [header_error]) for cid, _, reasons in verdicts]
    if len(output_rows) != len(requests):
        count_error = f"expected {len(requests)} output rows, found {len(output_rows)}"
        verdicts = [(cid, "FAIL", reasons + [count_error]) for cid, _, reasons in verdicts]

    eval_dir = root / "code" / "evaluation"
    eval_dir.mkdir(parents=True, exist_ok=True)
    passed = sum(v != "FAIL" for _, v, _ in verdicts)
    with (eval_dir / "evaluation.md").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# Full-dataset evaluation\n\n")
        f.write(f"- Scored requests: {len(requests)}\n- Output rows: {len(output_rows)}\n- Cases passing deterministic checks: {passed}\n- Cases failing deterministic checks: {len(verdicts)-passed}\n\n")
        f.write("Checks cover output structure, case coverage, JSON arrays, budget arithmetic, scope/ad eligibility, spend caps, decision metric statuses, secondary guardrails, comparison structure, and evidence references.\n\n")
        f.write("| case_id | verdict | details |\n|---|---|---|\n")
        for cid, verdict, reasons in verdicts:
            detail = "; ".join(reasons) if reasons else "All deterministic checks passed."
            f.write(f"| {cid} | {verdict} | {detail.replace('|', '/')} |\n")

    with (eval_dir / "usage_report.md").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# Model token and cost report\n\n")
        f.write("This implementation uses a deterministic Python decision engine and does not call an LLM or external model provider.\n\n")
        f.write("| Provider / model | Calls | Input tokens | Output tokens | Total tokens | Estimated cost |\n|---|---:|---:|---:|---:|---:|\n")
        f.write("| None (rule-based; no model invocation) | 0 | 0 | 0 | 0 | $0.00 |\n\n")
        f.write(f"- Requests in final run: {len(requests)}\n- Total tokens: 0\n- Average tokens per request: 0.00\n- Estimated total model cost: $0.00\n- Estimated model cost per request: $0.00\n")

    print(f"Evaluator: {passed}/{len(verdicts)} cases passed deterministic checks")
    print(f"Evaluation report: {eval_dir / 'evaluation.md'}")
    print(f"Usage report: {eval_dir / 'usage_report.md'}")
    return verdicts

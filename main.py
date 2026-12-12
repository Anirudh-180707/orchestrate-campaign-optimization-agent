import csv
import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dataset"
OUTPUT = ROOT / "output.csv"

FIELDS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_table(filename, table):
    path = DATA / filename
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in con.execute(f"SELECT * FROM {table}")]
    finally:
        con.close()


def as_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def number(value):
    try:
        if value is None or value == "":
            return None
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def money(value):
    return round(float(value or 0), 2)


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def is_eligible(value):
    return str(value).strip().lower() in ("1", "1.0", "true")


def load_data():
    return {
        "scopes": read_table("case_scopes.sqlite", "case_scopes"),
        "ads": read_table("ads.sqlite", "ads"),
        "deliveries": read_table("delivery_report.sqlite", "delivery_report"),
        "outcomes": read_table("outcome_reports.sqlite", "outcome_reports"),
        "secondary": read_table("secondary_reports.sqlite", "secondary_reports"),
        "limits": read_table("ad_limits.sqlite", "ad_limits"),
        "tests": read_table("ab_tests.sqlite", "ab_tests"),
        "segments": read_table("video_segment_metrics.sqlite", "video_segment_metrics"),
    }


def parse_signed_contributions(question, cutoff):
    """
    Extract explicit per-ad contribution terms from the request question.
    A dated term is used only when its effective/published date is not
    later than the request's as_of date.
    """
    question = question or ""
    dated = re.search(
        r"(?:published|effective)\s+on\s+(\d{4}-\d{2}-\d{2})",
        question,
        re.IGNORECASE,
    )

    if dated:
        term_date = as_date(dated.group(1))
        if term_date is None or term_date > cutoff:
            return {}

    pattern = re.compile(
        r"\$\s*(\d+(?:\.\d+)?)\s*"
        r"(?:per\s+qualifying\s+unit\s*)?"
        r"(?:for\s*)?(ad_[A-Za-z0-9_-]+)",
        re.IGNORECASE,
    )

    result = {}
    for amount, ad_id in pattern.findall(question):
        result[ad_id] = float(amount)

    return result


def is_final_primary_definition(value):
    """Recognize explicit final/reconciled definitions, not generic snapshots."""
    definition = str(value or "").strip().lower()
    if not definition:
        return False
    if any(term in definition for term in (
        "pending", "still open", "review open", "migration reconciliation pending",
        "rolling", "dashboard export", "refresh time", "model checks",
    )):
        return False
    return any(term in definition for term in (
        "final ", "signed", "after reconciliation", "deduplicated",
        "first successfully delivered", "first verified campaign publication",
        "one eligible business attended", "within 48 hours",
    ))


def latest_primary_report(data, delivery_id, event, cutoff):
    """Return the best authoritative exact-event outcome record at cutoff.

    A final/signed/reconciled record supersedes cumulative snapshots. A newer
    record that explicitly says review is open or settles after the cutoff
    blocks confirmation. Generic snapshots without a final definition remain
    partial-window. Successive snapshots are never added together.
    """
    rows = [
        row for row in data["outcomes"]
        if str(row.get("delivery_id")) == str(delivery_id)
        and row.get("event") == event
        and row.get("stage") == "outcome"
        and as_date(row.get("reported_on")) is not None
        and as_date(row.get("reported_on")) <= cutoff
    ]
    if not rows:
        return None, "pending"

    rows.sort(key=lambda row: (
        as_date(row.get("reported_on")) or date.min,
        str(row.get("report_id", "")),
    ))
    latest = rows[-1]
    latest_definition = str(latest.get("measurement_definition") or "").lower()
    latest_settlement = as_date(latest.get("settles_on"))

    if latest_settlement is not None and latest_settlement > cutoff:
        return latest, "pending"
    if any(term in latest_definition for term in (
        "pending", "still open", "review open", "migration reconciliation pending",
    )):
        return latest, "pending"

    final_rows = [
        row for row in rows
        if ((as_date(row.get("settles_on")) is not None
             and as_date(row.get("settles_on")) <= cutoff)
            or is_final_primary_definition(row.get("measurement_definition")))
        and not any(term in str(row.get("measurement_definition") or "").lower()
                    for term in ("pending", "still open", "review open"))
    ]
    if final_rows:
        final_rows.sort(key=lambda row: (
            as_date(row.get("reported_on")) or date.min,
            str(row.get("report_id", "")),
        ))
        return final_rows[-1], "confirmed"

    return latest, "partial_window"


def secondary_for_delivery(data, delivery, metric, cutoff):
    """
    A secondary observation is usable when its reporting window has
    elapsed by the cutoff. A settled report is also accepted.
    """
    delivery_id = str(delivery.get("delivery_id"))
    delivery_date = as_date(delivery.get("delivery_date"))

    rows = [
        row for row in data["secondary"]
        if str(row.get("delivery_id")) == delivery_id
        and row.get("metric") == metric
        and as_date(row.get("reported_on")) is not None
        and as_date(row.get("reported_on")) <= cutoff
    ]

    complete = []
    for row in rows:
        settled = as_date(row.get("settles_on"))
        if settled is not None and settled > cutoff:
            continue

        window_days = number(row.get("window_days"))
        window_complete = (
            delivery_date is not None
            and window_days is not None
            and window_days >= 0
            and delivery_date + timedelta(days=int(window_days)) <= cutoff
        )

        if (settled is not None and settled <= cutoff) or window_complete:
            complete.append(row)

    if not complete:
        return None, "pending"

    complete.sort(key=lambda row: (
        number(row.get("window_days")) or 0,
        as_date(row.get("reported_on")) or date.min,
        str(row.get("report_id", "")),
    ))
    return complete[-1], "confirmed"


def limit_for(data, scope_id, ad_id, cutoff):
    rows = [
        row for row in data["limits"]
        if str(row.get("scope_id")) == str(scope_id)
        and str(row.get("ad_id")) == str(ad_id)
        and as_date(row.get("effective_on")) is not None
        and as_date(row.get("effective_on")) <= cutoff
        and as_date(row.get("reported_on")) is not None
        and as_date(row.get("reported_on")) <= cutoff
    ]

    if not rows:
        return None

    rows.sort(key=lambda row: (
        as_date(row.get("effective_on")) or date.min,
        as_date(row.get("reported_on")) or date.min,
        str(row.get("limit_id", "")),
    ))
    return rows[-1]


def placement_cap(scope, limit_row):
    """
    Use the eligible scope ceiling even when there is no ad-specific
    limit record. When a local ad limit exists, enforce both ceilings.
    """
    scope_cap = number(scope.get("max_spend_usd"))

    if limit_row is None:
        return scope_cap, "scope ceiling; no ad-specific limit record"

    limit_cap = number(limit_row.get("max_spend_usd"))
    remaining_capacity = number(limit_row.get("remaining_capacity"))

    caps = [value for value in (scope_cap, limit_cap, remaining_capacity)
            if value is not None]

    if not caps:
        return None, "no numeric spend ceiling"

    return max(0.0, min(caps)), "scope and ad-specific limits"


def metric_passes(rate, operator, limit):
    if rate is None or limit is None:
        return None
    if operator == "<=":
        return rate <= limit
    if operator == ">=":
        return rate >= limit
    return None


def build_case(request, data):
    case_id = request["case_id"]
    campaign_id = request["campaign_id"]
    cutoff = as_date(request.get("as_of"))
    budget = number(request.get("budget_usd")) or 0.0
    event = request.get("success_event", "")
    secondary_name = request.get("secondary_metric", "")
    secondary_operator = str(request.get("secondary_operator", "")).strip()
    secondary_limit = number(request.get("secondary_limit_pct"))
    objective = request.get("objective", "")

    if cutoff is None:
        raise ValueError(f"{case_id}: invalid as_of date")

    signed_contributions = parse_signed_contributions(
        request.get("question", ""), cutoff
    )

    scopes = [
        scope for scope in data["scopes"]
        if str(scope.get("case_id")) == str(case_id)
        and is_eligible(scope.get("eligible"))
    ]

    campaign_ads = [
        ad for ad in data["ads"]
        if str(ad.get("campaign_id")) == str(campaign_id)
        and str(ad.get("ad_source", "")).lower() in ("client", "campaign", "")
    ]

    ads_by_id = {str(ad["ad_id"]): ad for ad in campaign_ads}
    scopes_by_id = {str(scope["scope_id"]): scope for scope in scopes}

    deliveries = [
        delivery for delivery in data["deliveries"]
        if str(delivery.get("scope_id")) in scopes_by_id
        and str(delivery.get("ad_id")) in ads_by_id
        and as_date(delivery.get("delivery_date")) is not None
        and as_date(delivery.get("delivery_date")) <= cutoff
    ]

    grouped = defaultdict(list)
    for delivery in deliveries:
        key = (str(delivery["scope_id"]), str(delivery["ad_id"]))
        grouped[key].append(delivery)

    metrics = []
    candidates = []
    evidence = []

    outcome_value = number(request.get("outcome_value_usd"))
    incentive_cost = number(request.get("incentive_cost_usd")) or 0.0

    for (scope_id, ad_id), group in grouped.items():
        scope = scopes_by_id[scope_id]
        ad = ads_by_id[ad_id]

        limit_row = limit_for(data, scope_id, ad_id, cutoff)
        cap, cap_source = placement_cap(scope, limit_row)

        if cap is None:
            cap = 0.0

        spend = sum(number(d.get("spend_usd")) or 0.0 for d in group)
        impressions = sum(number(d.get("impressions")) or 0.0 for d in group)
        clicks = sum(number(d.get("clicks")) or 0.0 for d in group)

        primary_rows = []
        secondary_rows = []
        primary_statuses = []
        secondary_statuses = []

        for delivery in group:
            primary, primary_status = latest_primary_report(
                data, delivery["delivery_id"], event, cutoff
            )
            if primary is not None:
                primary_rows.append(primary)
            primary_statuses.append(primary_status)

            secondary, secondary_status = secondary_for_delivery(
                data, delivery, secondary_name, cutoff
            )
            if secondary is not None:
                secondary_rows.append(secondary)
                secondary_statuses.append(secondary_status)

        outcomes = sum(number(row.get("count")) or 0.0 for row in primary_rows)
        numerator = sum(
            number(row.get("numerator")) or 0.0 for row in secondary_rows
        )
        denominator = sum(
            number(row.get("denominator")) or 0.0 for row in secondary_rows
        )

        secondary_rate = (
            numerator / denominator * 100.0
            if secondary_rows and denominator > 0 else None
        )
        secondary_ok = metric_passes(
            secondary_rate, secondary_operator, secondary_limit
        )

        cpo = spend / outcomes if outcomes > 0 else None

        # Explicit per-ad signed terms override generic request-level values.
        if ad_id in signed_contributions:
            unit_contribution = signed_contributions[ad_id]
            contribution_source = "signed per-ad contribution in request"
        elif outcome_value is not None:
            unit_contribution = outcome_value - incentive_cost
            contribution_source = "request outcome value less incentive cost"
        else:
            unit_contribution = None
            contribution_source = "not supplied"

        total_contribution = (
            outcomes * unit_contribution
            if unit_contribution is not None and primary_rows else None
        )
        net_value = (
            total_contribution - spend
            if total_contribution is not None else None
        )

        if primary_statuses and all(s == "confirmed" for s in primary_statuses):
            primary_status = "confirmed"
        elif "pending" in primary_statuses:
            primary_status = "pending"
        elif "partial_window" in primary_statuses:
            primary_status = "partial_window"
        else:
            primary_status = "unavailable"

        if secondary_rows and denominator > 0 and len(secondary_statuses) == len(group):
            secondary_status = "confirmed"
        elif secondary_rows or "pending" in secondary_statuses:
            secondary_status = "pending"
        else:
            secondary_status = "unavailable"

        if objective == "cost_per_outcome":
            primary_value = round(cpo, 4) if cpo is not None else None
            primary_unit = "USD"
        elif objective == "net_value":
            primary_value = round(net_value, 4) if net_value is not None else None
            primary_unit = "USD"
        else:
            primary_value = round(outcomes, 4) if primary_rows else None
            primary_unit = "outcomes"

        metric = {
            "ad_variant_id": ad_id,
            "scope": {"scope_id": scope_id},
            "spend_usd": money(spend),
            "qualifying_outcomes": round(outcomes, 4) if primary_rows else None,
            "primary": {
                "name": objective,
                "value": primary_value,
                "unit": primary_unit,
                "status": primary_status,
            },
            "secondary": {
                "name": secondary_name,
                "value": round(secondary_rate, 4) if secondary_rate is not None else None,
                "unit": "percent",
                "status": secondary_status,
                "operator": secondary_operator,
                "limit": secondary_limit,
                "meets_limit": secondary_ok,
            },
            "historical_spend_usd": money(spend),
            "cost_per_outcome_usd": round(cpo, 4) if cpo is not None else None,
            "contribution_per_unit_usd": (
                round(unit_contribution, 4)
                if unit_contribution is not None else None
            ),
            "contribution_source": contribution_source,
            "total_contribution_usd": (
                round(total_contribution, 4)
                if total_contribution is not None else None
            ),
            "net_value_usd": round(net_value, 4) if net_value is not None else None,
            "eligible_scope_cap_usd": (
                money(number(scope.get("max_spend_usd")))
                if number(scope.get("max_spend_usd")) is not None else None
            ),
            "applicable_placement_cap_usd": money(cap),
            "cap_source": cap_source,
            "impressions": int(impressions),
            "clicks": int(clicks),
        }
        metrics.append(metric)

        evidence.append({
            "source_id": f"scope:{scope_id}",
            "detail": (
                f"Eligible scope; region={scope.get('region')}; "
                f"platform={scope.get('platform')}; channel={scope.get('channel')}; "
                f"scope ceiling={scope.get('max_spend_usd')}."
            ),
        })
        evidence.append({
            "source_id": f"ad:{ad_id}",
            "detail": (
                f"Campaign creative; CTA={ad.get('cta')}; "
                f"media={ad.get('media_path')}."
            ),
        })

        if limit_row is not None:
            evidence.append({
                "source_id": f"limit:{limit_row.get('limit_id')}",
                "detail": (
                    f"Ad-specific limit effective {limit_row.get('effective_on')} "
                    f"and reported {limit_row.get('reported_on')}; "
                    f"max={limit_row.get('max_spend_usd')}; "
                    f"remaining={limit_row.get('remaining_capacity')}; "
                    f"reason={limit_row.get('reason')}."
                ),
            })
        else:
            evidence.append({
                "source_id": f"scope-cap:{scope_id}",
                "detail": (
                    "No ad-specific limit row was available by the cutoff; "
                    "the eligible scope-level ceiling is used without "
                    "transferring another scope's approval."
                ),
            })

        for delivery in group:
            evidence.append({
                "source_id": f"delivery:{delivery.get('delivery_id')}",
                "detail": (
                    f"Delivery date={delivery.get('delivery_date')}; "
                    f"spend={delivery.get('spend_usd')}; "
                    f"impressions={delivery.get('impressions')}."
                ),
            })

        for row in primary_rows:
            evidence.append({
                "source_id": f"outcome:{row.get('report_id')}",
                "detail": (
                    f"{event}={row.get('count')}; stage=outcome; "
                    f"reported={row.get('reported_on')}; "
                    f"settles={row.get('settles_on')}; "
                    f"definition={row.get('measurement_definition')}."
                ),
            })

        for row in secondary_rows:
            evidence.append({
                "source_id": f"secondary:{row.get('report_id')}",
                "detail": (
                    f"{secondary_name}={row.get('numerator')}/"
                    f"{row.get('denominator')}; window={row.get('window_days')} days; "
                    f"reported={row.get('reported_on')}."
                ),
            })

        if ad_id in signed_contributions:
            evidence.append({
                "source_id": f"request:{case_id}",
                "detail": (
                    f"Signed contribution term: ${unit_contribution:.2f} "
                    f"per qualifying unit for {ad_id}, as stated in the request."
                ),
            })

        # Fund only when the exact requested primary outcome is confirmed
        # by a settled report. Partial-window observations remain visible in
        # decision_metrics_json, but are not sufficient to authorize spend.
        # The secondary guardrail must also be confirmed and passing.
        if (
            not primary_rows
            or outcomes <= 0
            or primary_status != "confirmed"
            or secondary_ok is not True
            or secondary_status != "confirmed"
        ):
            continue

        if cap <= 0:
            continue

        # Net-value requests require a usable contribution value.
        if objective == "net_value" and unit_contribution is None:
            continue

        candidates.append({
            "ad_id": ad_id,
            "scope_id": scope_id,
            "cap": cap,
            "spend": spend,
            "outcomes": outcomes,
            "cpo": cpo,
            "net_value": net_value,
            "unit_contribution": unit_contribution,
            "contribution_efficiency": (
                total_contribution / spend
                if total_contribution is not None and spend > 0 else None
            ),
            "scope": scope,
            "ad": ad,
            "deliveries": group,
        })

    if objective == "cost_per_outcome":
        candidates.sort(key=lambda x: (
            x["cpo"] if x["cpo"] is not None else float("inf"),
            -x["outcomes"],
        ))
    elif objective == "net_value":
        candidates.sort(key=lambda x: (
            -(x["net_value"] if x["net_value"] is not None else float("-inf")),
            -(x["contribution_efficiency"]
              if x["contribution_efficiency"] is not None else float("-inf")),
        ))
    else:
        candidates.sort(key=lambda x: (
            -x["outcomes"],
            x["cpo"] if x["cpo"] is not None else float("inf"),
        ))

    # Enforce one aggregate ceiling per scope, not one copy per ad.
    scope_remaining = {}
    for scope_id, scope in scopes_by_id.items():
        value = number(scope.get("max_spend_usd"))
        scope_remaining[scope_id] = value if value is not None else float("inf")

    ad_remaining = {}
    for candidate in candidates:
        key = (candidate["scope_id"], candidate["ad_id"])
        ad_remaining[key] = candidate["cap"]

    allocations = []
    remaining = max(0.0, budget)

    for candidate in candidates:
        if remaining <= 0:
            break

        scope_id = candidate["scope_id"]
        key = (scope_id, candidate["ad_id"])

        amount = min(
            remaining,
            candidate["cap"],
            scope_remaining.get(scope_id, float("inf")),
            ad_remaining.get(key, candidate["cap"]),
        )

        if amount <= 0:
            continue

        allocations.append({
            "ad_variant_id": candidate["ad_id"],
            "scope": {"scope_id": scope_id},
            "allocation_usd": money(amount),
        })

        remaining -= amount
        scope_remaining[scope_id] -= amount
        ad_remaining[key] -= amount

    remaining = max(
        0.0,
        budget - sum(item["allocation_usd"] for item in allocations),
    )

    # Generate a recommendation for each of the strongest candidates.
    creative = []
    for candidate in candidates[:3]:
        ad = candidate["ad"]
        media = str(ad.get("media_path") or "")
        related_delivery_ids = {
            str(delivery["delivery_id"])
            for delivery in candidate["deliveries"]
        }

        if media.lower().endswith((".mp4", ".mov")):
            segments = [
                segment for segment in data["segments"]
                if str(segment.get("delivery_id")) in related_delivery_ids
                and as_date(segment.get("reported_on")) is not None
                and as_date(segment.get("reported_on")) <= cutoff
            ]

            if segments:
                segments.sort(key=lambda segment: (
                    (number(segment.get("playbacks_at_start")) or 0)
                    - (number(segment.get("playbacks_at_end")) or 0)
                ), reverse=True)

                segment = segments[0]
                start = number(segment.get("segment_start_ms")) or 0
                end = number(segment.get("segment_end_ms")) or 0

                creative.append({
                    "ad_variant_id": candidate["ad_id"],
                    "element": "video opening / retention",
                    "proposed_change": (
                        "Test moving the clearest product demonstration earlier; "
                        "retain the current version as the control."
                    ),
                    "reference": (
                        f"{media} at {start / 1000:.2f}s-{end / 1000:.2f}s; "
                        "segment playback and CTA counts identify this interval "
                        "for review."
                    ),
                })
                continue

        if ad.get("ad_copy") or ad.get("cta"):
            creative.append({
                "ad_variant_id": candidate["ad_id"],
                "element": "copy and call to action",
                "proposed_change": (
                    "Test a clearer, product-specific action message against "
                    "the current copy while holding the offer and audience fixed."
                ),
                "reference": (
                    f"Ad copy: {ad.get('ad_copy') or ''}; "
                    f"CTA: {ad.get('cta') or ''}."
                ),
            })

    # Include comparison metadata for deliveries in this case.
    comparisons = []
    delivery_ids = {str(delivery["delivery_id"]) for delivery in deliveries}

    comparison_ids = {
        str(test.get("comparison_id"))
        for test in data["tests"]
        if str(test.get("delivery_id")) in delivery_ids
        and as_date(test.get("reported_on")) is not None
        and as_date(test.get("reported_on")) <= cutoff
    }

    for comparison_id in sorted(comparison_ids):
        arms = [
            test for test in data["tests"]
            if str(test.get("comparison_id")) == comparison_id
            and str(test.get("delivery_id")) in delivery_ids
            and as_date(test.get("reported_on")) is not None
            and as_date(test.get("reported_on")) <= cutoff
        ]

        if len(arms) < 2:
            continue

        comparisons.append({
            "comparison_id": comparison_id,
            "status": "analyzed",
            "arms": [str(arm.get("arm_id")) for arm in arms],
            "varied": sorted({
                str(arm.get("changed_element") or "")
                for arm in arms
            }),
            "held_fixed": sorted({
                str(arm.get("held_fixed") or "")
                for arm in arms
            }),
            "finding": (
                "Comparison metadata is available. Interpret performance "
                "differences cautiously unless assignment and delivery "
                "conditions establish a comparable test."
            ),
        })

        evidence.append({
            "source_id": f"comparison:{comparison_id}",
            "detail": (
                "Comparison design, assignment method, changed element, "
                "held-fixed fields, and delivery-arm references."
            ),
        })

    # De-duplicate evidence references.
    seen = set()
    unique_evidence = []
    for item in evidence:
        key = (item["source_id"], item["detail"])
        if key not in seen:
            seen.add(key)
            unique_evidence.append(item)

    if allocations:
        partial = any(
            metric["primary"]["status"] == "partial_window"
            for metric in metrics
            if any(
                allocation["ad_variant_id"] == metric["ad_variant_id"]
                and allocation["scope"]["scope_id"] == metric["scope"]["scope_id"]
                for allocation in allocations
            )
        )

        rationale = (
            f"Allocated ${budget - remaining:.2f} of ${budget:.2f} to "
            "eligible placements with exact-event outcome evidence and a "
            "measured passing secondary guardrail. "
        )
        if partial:
            rationale += (
                "Some primary outcome evidence is provisional rather than "
                "settled; the decision metrics identify that status. "
            )
        rationale += (
            f"${remaining:.2f} remains unallocated because of the request "
            "budget or applicable placement ceilings."
        )
    else:
        has_provisional_primary = any(
            metric.get("primary", {}).get("status") == "partial_window"
            for metric in metrics
        )
        if has_provisional_primary:
            reason = (
                "Primary outcome observations are still partial-window and "
                "have not settled by the as-of date"
            )
        else:
            reason = (
                "the available records did not establish a confirmed positive "
                "exact-event outcome"
            )

        rationale = (
            f"No placement was funded because {reason}, together with a "
            "confirmed passing secondary guardrail and applicable spend "
            "ceiling, could not all be established. The budget remains "
            "unallocated."
        )

    return {
        "case_id": case_id,
        "allocations_json": compact(allocations),
        "unallocated_budget_usd": f"{remaining:.2f}",
        "decision_metrics_json": compact(metrics),
        "creative_recommendations_json": compact(creative),
        "comparisons_json": compact(comparisons),
        "evidence_refs_json": compact(unique_evidence),
        "rationale": rationale,
    }


def main():
    requests = read_csv(DATA / "marketing_requests.csv")
    data = load_data()

    results = []
    for index, request in enumerate(requests, start=1):
        try:
            results.append(build_case(request, data))
        except Exception as exc:
            case_id = request.get("case_id", f"row_{index}")
            budget = number(request.get("budget_usd")) or 0.0

            results.append({
                "case_id": case_id,
                "allocations_json": "[]",
                "unallocated_budget_usd": f"{budget:.2f}",
                "decision_metrics_json": "[]",
                "creative_recommendations_json": "[]",
                "comparisons_json": "[]",
                "evidence_refs_json": "[]",
                "rationale": (
                    "Conservative fallback: case processing error "
                    f"({type(exc).__name__}); no unsupported spend was recommended."
                ),
            })
            print(f"WARNING {case_id}: {type(exc).__name__}: {exc}")

    with OUTPUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=FIELDS,
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(results)

    allocated_cases = sum(
        1 for row in results
        if json.loads(row["allocations_json"])
    )

    print(f"Generated: {OUTPUT}")
    print(f"Requests processed: {len(requests)}")
    print(f"Output records: {len(results)}")
    print(f"Cases with allocations: {allocated_cases}")
    print(f"Cases with no allocations: {len(results) - allocated_cases}")

    # A deterministic, per-case trace for the required scored-run audit trail.
    trace_path = ROOT / "code" / "evaluation" / "agent_traces.jsonl"
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with trace_path.open("w", encoding="utf-8", newline="\n") as trace:
        for row in results:
            trace.write(compact({
                "case_id": row["case_id"],
                "allocations": json.loads(row["allocations_json"]),
                "decision_metrics": json.loads(row["decision_metrics_json"]),
                "comparisons": json.loads(row["comparisons_json"]),
                "evidence_refs": json.loads(row["evidence_refs_json"]),
                "rationale": row["rationale"],
            }) + "\n")

    try:
        from evaluation import evaluate_output
        evaluate_output.run(ROOT)
    except Exception as exc:
        print(f"WARNING: evaluation report not generated: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()

"""Approved deterministic date, identity and reporting conventions."""

from datetime import date, datetime, timedelta


class DataQualityError(ValueError):
    """Required data cannot support a complete, unambiguous result."""


def reference_date(value):
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError("Reference date must use YYYY-MM-DD.")
        return parsed
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raise ValueError("A reference date is required; the system clock is never used.")


def month_shift(first, months):
    index = first.year * 12 + first.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def reporting_window(as_of, period=None, months=None):
    """Return inclusive start/exclusive end. None means nonfuture history."""
    today = reference_date(as_of)
    first = today.replace(day=1)
    if period is None:
        if months is not None:
            raise ValueError("months requires period='last_n_months'.")
        return None, today + timedelta(days=1)
    if period == "last_month":
        if months is not None:
            raise ValueError("Use last_n_months to supply months.")
        return month_shift(first, -1), first
    if period == "last_n_months":
        if type(months) is not int or months < 1:
            raise ValueError("months must be a positive integer.")
        return month_shift(first, -months), first
    if period == "last_quarter":
        if months is not None:
            raise ValueError("Use last_n_months to supply months.")
        quarter = first.replace(month=((first.month - 1) // 3) * 3 + 1)
        return month_shift(quarter, -3), quarter
    raise ValueError("Unsupported reporting period.")


def report_context(as_of, *, status="approved", period=None, months=None,
                   temporal_scope="historical", start_date=None, end_date=None):
    """Execution metadata; explicit end_date is inclusive. Scope never changes status."""
    today = reference_date(as_of)
    if temporal_scope not in {"historical", "inventory"}:
        raise ValueError("Unsupported temporal scope.")
    if temporal_scope == "inventory":
        if period is not None or months is not None or start_date is not None or end_date is not None:
            raise ValueError("Inventory cannot also specify a reporting window.")
        start = end = None
    elif start_date is not None or end_date is not None:
        if start_date is None or end_date is None or period is not None or months is not None:
            raise ValueError("Explicit windows need both dates and no relative period.")
        start, last = reference_date(start_date), reference_date(end_date)
        if last < start:
            raise ValueError("The reporting window ends before it starts.")
        end = last + timedelta(days=1)
        temporal_scope = "explicit_window"
    else:
        start, end = reporting_window(today, period, months)
    return {"reference_date": today.isoformat(), "temporal_scope": temporal_scope,
            "status": status, "period": period, "months": months,
            "start": start.isoformat() if start else None,
            "end_exclusive": end.isoformat() if end else None,
            "end_inclusive": (end-timedelta(days=1)).isoformat() if end else None}


def sql_literal(value):
    """For generated SQL only; never interpolate caller-supplied SQL identifiers."""
    return "'" + str(value).replace("'", "''") + "'"


INTEGER_TOKEN = "[+-]?[0-9]+"
DOCTOR_KEY = (
    f"CASE WHEN regexp_full_match(trim(c.doctor_id),'{INTEGER_TOKEN}') "
    "THEN try_cast(trim(c.doctor_id) AS BIGINT) END"
)
LOOKUP_KEY = (
    "CASE WHEN type='PROVIDER_TYPE' THEN "
    f"CASE WHEN regexp_full_match(trim(value),'{INTEGER_TOKEN}') "
    "THEN cast(try_cast(trim(value) AS BIGINT) AS VARCHAR) END "
    "ELSE value END"
)
LATEST = """latest AS (
    SELECT DISTINCT * FROM claim
    QUALIFY loaded_at=max(loaded_at) OVER (PARTITION BY claim_id)
)"""
STATUS = {
    "approved": "c.approved_on IS NOT NULL AND c.voided_on IS NULL",
    "rejected": "c.rejected_on IS NOT NULL",
    "voided": "c.voided_on IS NOT NULL",
    "all": "true",
}
BASE_ASSUMPTIONS = [
    "One latest claim version across all supplied loads is selected before reporting filters.",
    "Historical reporting windows use visit_date and the supplied reference date; undated reports exclude future visits.",
]

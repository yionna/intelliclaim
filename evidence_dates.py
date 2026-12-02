"""Bounded English date parsing. All analytical context comes from the request."""

from datetime import date, timedelta
import re

from business_rules import reference_date, reporting_window


_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
MONTHS = {name.lower(): i for i, name in enumerate(_NAMES, 1)}
MONTHS.update({name[:3].lower(): i for i, name in enumerate(_NAMES, 1)})
MONTHS["sept"] = 9
MONTH_PATTERN = "(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
DAY = r"\d{1,2}(?:st|nd|rd|th)?"
# Incomplete English dates are recognized too, so ordinals cannot bypass checking.
DATE_SPAN = re.compile(
    rf"(?<!\w)(?:\d{{4}}-\d{{2}}-\d{{2}}|"
    rf"{MONTH_PATTERN}\s+{DAY}(?:,?\s+\d{{4}})?|"
    rf"{DAY}\s+{MONTH_PATTERN}(?:\s+\d{{4}})?|\d{{4}}-\d{{2}}|"
    rf"{MONTH_PATTERN}\s+\d{{4}})(?!\w)", re.I)


def normalize_date(text, as_of):
    """Return a civil date, never guess a missing year or use the system clock."""
    today = reference_date(as_of)
    text = text.strip()
    if text.lower() in {"today", "yesterday"}:
        return today - timedelta(days=text.lower() == "yesterday")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return reference_date(text)
    text = text.replace(",", " ").replace(".", "")
    parts = text.split()
    if len(parts) != 3:
        raise ValueError("Use a supported complete date with a year.")
    if parts[0].lower() in MONTHS:
        month, day, year = MONTHS[parts[0].lower()], parts[1], parts[2]
    elif parts[1].lower() in MONTHS:
        day, month, year = parts[0], MONTHS[parts[1].lower()], parts[2]
    else:
        raise ValueError("Unsupported date format.")
    match = re.fullmatch(r"(\d{1,2})(st|nd|rd|th)?", day, re.I)
    if not match or not re.fullmatch(r"\d{4}", year):
        raise ValueError("Invalid date.")
    number, suffix = int(match[1]), match[2]
    expected = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    if suffix and suffix.lower() != expected:
        raise ValueError("Invalid ordinal suffix.")
    return date(int(year), month, number)


def normalize_month(text):
    if re.fullmatch(r"\d{4}-\d{2}", text):
        return date.fromisoformat(text + "-01")
    parts = text.replace(".", "").split()
    if len(parts) == 2 and parts[0].lower() in MONTHS and re.fullmatch(r"\d{4}", parts[1]):
        return date(int(parts[1]), MONTHS[parts[0].lower()], 1)
    raise ValueError("Invalid reporting month.")


def temporal_context(as_of):
    today = reference_date(as_of)
    month_start, month_end = reporting_window(today, "last_month")
    quarter_start, quarter_end = reporting_window(today, "last_quarter")
    return {"reference_date": today, "today": today, "yesterday": today-timedelta(days=1),
            "last_month_start": month_start, "last_month_end": month_end-timedelta(days=1),
            "last_quarter_start": quarter_start, "last_quarter_end": quarter_end-timedelta(days=1)}

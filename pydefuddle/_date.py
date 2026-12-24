"""``Date.parse`` as V8 implements it: the ISO format, then a tolerant legacy format."""

import re
from datetime import datetime, timedelta, timezone

from pydefuddle._js import WHITESPACE

_ISO = re.compile(
    r"([+-]\d{6}|\d{4})(?:-(\d\d)(?:-(\d\d))?)?(?:T(\d\d):(\d\d)(?::(\d\d)(?:[.,](\d+))?)?(Z|[+-]\d\d:\d\d)?)?", re.A
)
_ISO_PREFIX = re.compile(
    r"([0-9]{4})(?![0-9])(?:-(?:(0[1-9]|1[0-2])(?![0-9])(?:-(?:(0[1-9]|[12][0-9]|3[01])(?![0-9]))?)?)?)?"
)
# V8 reads every character from "A" up as part of a word, "[" and Japanese included.
_TOKEN = re.compile(
    rf"(?P<number>[0-9]+)|(?P<space>[{WHITESPACE}]+)|(?P<word>[^\x00-@{WHITESPACE}]+)|(?P<symbol>.)", re.S
)
_MONTHS = {name: i for i, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_ZONES = {"utc": 0, "gmt": 0, "ut": 0, "z": 0, "est": -5, "edt": -4, "cst": -6, "cdt": -5}
_ZONES |= {"mst": -7, "mdt": -6, "pst": -8, "pdt": -7}


def parse_date(text: str) -> datetime | None:
    """The date in UTC, or ``None`` where JavaScript gives an invalid date.

    A time without a zone is in the zone of this computer, as in JavaScript.
    """
    fields = _parse_iso(text) or _parse_legacy(text)
    if fields is None:
        return None
    year, month, day, hour, minute, second, millisecond, offset = fields
    try:
        # Days after the end of the month continue in the next month.
        date = datetime(year, month, 1) + timedelta(
            days=day - 1, hours=hour, minutes=minute, seconds=second, milliseconds=millisecond
        )
        if offset is None:
            return date.astimezone(timezone.utc)
        return (date - timedelta(minutes=offset)).replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError):
        return None


def from_timestamp(seconds: float) -> datetime:
    return datetime.fromtimestamp(0, timezone.utc) + timedelta(seconds=seconds)


def to_iso_string(date: datetime) -> str:
    """``date.toISOString()``"""
    return date.strftime("%Y-%m-%dT%H:%M:%S.").zfill(20) + f"{date.microsecond // 1000:03d}Z"


def iso_day(text: str) -> str:
    """``new Date(text).toISOString().split('T')[0]``, or ``""`` for an invalid date."""
    date = parse_date(text)
    return to_iso_string(date)[:10] if date else ""


_Fields = tuple[int, int, int, int, int, int, int, "int | None"]


def _parse_iso(text: str) -> _Fields | None:
    m = _ISO.fullmatch(text)
    if not m:
        return None
    month, day, hour, minute, second = (int(m[i] or default) for i, default in zip(range(2, 7), (1, 1, 0, 0, 0)))
    millisecond = int((m[7] or "0").ljust(3, "0")[:3])
    if not (1 <= month <= 12 and 1 <= day <= 31 and _is_time(hour, minute, second, millisecond)):
        return None
    if m[4] is None:
        offset: int | None = 0
    elif m[8] is None:
        offset = None
    elif m[8] == "Z":
        offset = 0
    else:
        offset = (int(m[8][1:3]) * 60 + int(m[8][4:6])) * (-1 if m[8][0] == "-" else 1)
    return int(m[1]), month, day, hour, minute, second, millisecond, offset


def _is_time(hour: int, minute: int, second: int, millisecond: int) -> bool:
    if hour == 24:
        return minute == second == millisecond == 0
    return hour <= 23 and minute <= 59 and second <= 59 and millisecond <= 999


def _parse_legacy(text: str) -> _Fields | None:
    # V8 keeps what it read before the ISO format broke off, for example the date in "2024-03-15 10:30".
    prefix = _ISO_PREFIX.match(text)
    tokens = [(m.lastgroup, m[0]) for m in _TOKEN.finditer(text, prefix.end() if prefix else 0)]
    tokens.append(("end", ""))
    days = [int(group) for group in prefix.groups() if group] if prefix else []
    times: list[int] = []
    time_is_final = False
    named_month: int | None = None
    noon: int | None = None
    zone_sign: int | None = None
    zone_hour: int | None = None
    zone_minute: int | None = None
    has_number = prefix is not None
    i = 0

    def is_symbol(index: int, symbol: str) -> bool:
        return tokens[index][1] == symbol

    while tokens[i][0] != "end":
        kind, value = tokens[i]
        i += 1
        if kind == "number":
            has_number = True
            n = int(value[-9:]) if len(value) > 9 else int(value)
            expects_time = not time_is_final and ((len(times) in (1, 2) and n <= 59) or (len(times) == 3 and n <= 999))
            if is_symbol(i, ":"):
                i += 1
                if is_symbol(i, ":"):
                    i += 1
                    if times:
                        return None
                    times += [n, 0]
                else:
                    if time_is_final or len(times) >= 4:
                        return None
                    times.append(n)
                    if is_symbol(i, "."):
                        i += 1
                continue
            if is_symbol(i, "."):
                i += 1
                if expects_time:
                    times.append(n)
                    if tokens[i][0] != "number":
                        return None
                    times.append(int(tokens[i][1].ljust(3, "0")[:3]))
                    time_is_final = True
                    i += 1
                    continue
            if zone_hour is not None and zone_minute is None and n <= 59:
                zone_minute = n
            elif expects_time:
                times.append(n)
                time_is_final = True
                kind, value = tokens[i]
                if kind not in ("end", "space") and value[:1] not in ("Z", "z", "+", "-"):
                    return None
            else:
                if len(days) >= 3:
                    return None
                days.append(n)
                if is_symbol(i, "-"):
                    i += 1
        elif kind == "word":
            word = value.lower()
            if word in ("am", "pm") and times:
                noon = 12 if word == "pm" else 0
            elif word[:3] in _MONTHS:
                named_month = _MONTHS[word[:3]]
                if is_symbol(i, "-"):
                    i += 1
            elif word in _ZONES and has_number:
                hours = _ZONES[word]
                zone_sign, zone_hour, zone_minute = (-1 if hours < 0 else 1), abs(hours), 0
            elif has_number or tokens[i][0] == "number":
                return None
        elif value in ("+", "-") and (times or (zone_hour, zone_minute) == (0, 0)):
            zone_sign = -1 if value == "-" else 1
            zone_hour = zone_minute = 0
            if tokens[i][0] != "number" or len(tokens[i][1]) > 4:
                return None
            digits = tokens[i][1]
            i += 1
            if len(digits) > 2:
                zone_hour, zone_minute = divmod(int(digits), 100)
            else:
                zone_hour = int(digits)
                if is_symbol(i, ":"):
                    i += 1
                    zone_minute = None
        elif value == "(":
            depth = 1
            while depth and tokens[i][0] != "end":
                depth += {"(": 1, ")": -1}.get(tokens[i][1], 0)
                i += 1
        elif value in ("+", "-", ")") and has_number:
            return None

    date = _legacy_date(days, named_month)
    if date is None:
        return None
    hour, minute, second, millisecond = [*times, 0, 0, 0, 0][:4]
    if noon is not None:
        if hour > 12:
            return None
        hour = hour % 12 + noon
    if not _is_time(hour, minute, second, millisecond):
        return None
    offset = None
    if zone_sign is not None:
        offset = zone_sign * ((zone_hour or 0) * 60 + (zone_minute or 0))
    return (*date, hour, minute, second, millisecond, offset)


def _legacy_date(days: list[int], named_month: int | None) -> tuple[int, int, int] | None:
    if not days:
        return None
    # V8 fills missing numbers with 1, so "Mar 5" is in 2001.
    first, second, third = [*days, 1, 1][:3]
    starts_with_year = not 1 <= first <= 31
    if named_month is not None:
        month = named_month
        year, day = (first, second) if starts_with_year else (second, first)
    elif starts_with_year:
        year, month, day = first, second, third
    else:
        month, day, year = first, second, third
    if year <= 49:
        year += 2000
    elif year <= 99:
        year += 1900
    return (year, month, day) if 1 <= month <= 12 and 1 <= day <= 31 else None

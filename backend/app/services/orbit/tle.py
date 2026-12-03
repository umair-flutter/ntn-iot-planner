"""Parse and validate two-line element sets (TLE).

Accepts 2-line (no name) and 3-line (name line first) formats, mixed CRLF/LF, and
blank lines. Every line is checked for length and modulo-10 checksum, and both lines
must carry the same catalogue number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


class TleError(ValueError):
    """Raised when TLE text is malformed. The message says which record and why."""


@dataclass(frozen=True, slots=True)
class ParsedTle:
    name: str
    norad_id: int
    line1: str
    line2: str
    epoch: datetime  # timezone-aware UTC

    def age_days(self, at: datetime) -> float:
        return (at - self.epoch).total_seconds() / 86400.0


def checksum(line: str) -> int:
    """Modulo-10 checksum over the first 68 characters: digits count, '-' counts 1."""
    total = 0
    for ch in line[:68]:
        if ch.isdigit():
            total += int(ch)
        elif ch == "-":
            total += 1
    return total % 10


def parse_epoch(line1: str) -> datetime:
    """Epoch from columns 19-32 of line 1: two-digit year + fractional day of year."""
    field = line1[18:32]
    try:
        yy = int(field[:2])
        day_of_year = float(field[2:])
    except ValueError as exc:
        raise TleError(f"invalid epoch field {field!r}") from exc
    if not 1.0 <= day_of_year < 367.0:
        raise TleError(f"epoch day of year out of range: {day_of_year}")
    # NORAD convention: 57-99 -> 1957-1999, 00-56 -> 2000-2056.
    year = 1900 + yy if yy >= 57 else 2000 + yy
    return datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=day_of_year - 1.0)


def _validate_line(line: str, number: str, where: str) -> None:
    if len(line) != 69:
        raise TleError(f"{where}: line {number} must be 69 characters, got {len(line)}")
    if line[0] != number or line[1] != " ":
        raise TleError(f"{where}: line {number} must start with '{number} '")
    if not line[68].isdigit() or checksum(line) != int(line[68]):
        raise TleError(f"{where}: line {number} checksum mismatch")


def parse_tle_pair(line1: str, line2: str, name: str | None = None) -> ParsedTle:
    line1, line2 = line1.rstrip(), line2.rstrip()
    where = name or line1[2:7].strip() or "record"
    _validate_line(line1, "1", where)
    _validate_line(line2, "2", where)
    cat1, cat2 = line1[2:7].strip(), line2[2:7].strip()
    if cat1 != cat2:
        raise TleError(f"{where}: catalogue numbers differ between lines ({cat1} vs {cat2})")
    try:
        norad_id = int(cat1)
    except ValueError as exc:
        # Alpha-5 catalogue numbers (>= 100000) are not supported yet.
        raise TleError(f"{where}: unsupported catalogue number {cat1!r}") from exc
    clean_name = (name or "").strip()
    if clean_name.startswith("0 "):  # 3LE name lines may carry a leading "0 "
        clean_name = clean_name[2:].strip()
    return ParsedTle(
        name=clean_name or f"NORAD {norad_id}",
        norad_id=norad_id,
        line1=line1,
        line2=line2,
        epoch=parse_epoch(line1),
    )


def parse_tle_text(text: str) -> list[ParsedTle]:
    """Parse a block of 2-line or 3-line TLE records. Raises TleError on any bad record."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    lines = [ln for ln in lines if ln.strip()]
    records: list[ParsedTle] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("1 ") and i + 1 < len(lines) and lines[i + 1].startswith("2 "):
            records.append(parse_tle_pair(line, lines[i + 1]))
            i += 2
        elif i + 2 < len(lines) and lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            records.append(parse_tle_pair(lines[i + 1], lines[i + 2], name=line))
            i += 3
        else:
            raise TleError(f"unexpected line {i + 1}: {line[:40]!r}")
    return records

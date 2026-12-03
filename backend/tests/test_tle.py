from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.services.orbit.tle import TleError, checksum, parse_epoch, parse_tle_pair, parse_tle_text

FIXTURES = Path(__file__).parent / "fixtures"
ISS_L1 = "1 25544U 98067A   26337.07034294  .00006563  00000+0  12413-3 0  9993"
ISS_L2 = "2 25544  51.6310 184.3015 0007384  89.8975 270.2860 15.49694823597937"


def test_real_celestrak_response_crlf_three_line() -> None:
    text = (FIXTURES / "celestrak_name_sateliot.tle").read_bytes().decode()
    assert "\r\n" in text  # the fixture keeps CelesTrak's real line endings
    recs = parse_tle_text(text)
    assert [r.name for r in recs] == ["SATELIOT_2", "SATELIOT_4", "SATELIOT_1", "SATELIOT_3"]
    assert [r.norad_id for r in recs] == [60534, 60537, 60550, 60552]
    assert all(len(r.line1) == 69 and len(r.line2) == 69 for r in recs)


def test_two_line_format_gets_default_name() -> None:
    (rec,) = parse_tle_text(f"{ISS_L1}\n{ISS_L2}\n")
    assert rec.name == "NORAD 25544"
    assert rec.norad_id == 25544


def test_epoch_hand_checked() -> None:
    # Day 337.07034294 of 2026 = 3 Dec 2026, 0.07034294 d = 01:41:17.630 UTC
    epoch = parse_epoch(ISS_L1)
    assert epoch.tzinfo is UTC
    expected = datetime(2026, 12, 3, 1, 41, 17, 630000, tzinfo=UTC)
    assert abs((epoch - expected).total_seconds()) < 0.001


@pytest.mark.parametrize(("yy", "year"), [("57", 1957), ("99", 1999), ("00", 2000), ("56", 2056)])
def test_two_digit_year_pivot(yy: str, year: int) -> None:
    line1 = ISS_L1[:18] + yy + ISS_L1[20:]
    assert parse_epoch(line1).year == year


def test_checksum_counts_minus_as_one() -> None:
    assert checksum(ISS_L1) == 3
    assert checksum("1 " + "-" * 66) == (1 + 66) % 10  # the leading "1" counts too


def test_name_line_leading_zero_stripped() -> None:
    rec = parse_tle_pair(ISS_L1, ISS_L2, name="0 ISS (ZARYA)")
    assert rec.name == "ISS (ZARYA)"


def test_checksum_mismatch_rejected() -> None:
    bad = ISS_L1[:68] + "0"
    with pytest.raises(TleError, match="checksum"):
        parse_tle_pair(bad, ISS_L2)


def test_wrong_length_rejected() -> None:
    with pytest.raises(TleError, match="69 characters"):
        parse_tle_pair(ISS_L1[:60], ISS_L2)


def test_catalogue_mismatch_rejected() -> None:
    other = "2 25545" + ISS_L2[7:68]
    other += str(checksum(other))
    with pytest.raises(TleError, match="catalogue numbers differ"):
        parse_tle_pair(ISS_L1, other)


def test_garbage_rejected_with_line_number() -> None:
    with pytest.raises(TleError, match="unexpected line 1"):
        parse_tle_text("hello\nworld\n")


def test_empty_text_gives_no_records() -> None:
    assert parse_tle_text("\n \r\n") == []

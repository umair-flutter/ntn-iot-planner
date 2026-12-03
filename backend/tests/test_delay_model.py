"""Hand-checked cases for the store-and-forward and bent-pipe delay models."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.delay.model import (
    DelayOptions,
    Interval,
    bent_pipe,
    bent_pipe_windows,
    longest_gap_s,
    merge_intervals,
    percentile,
    reading_times,
    store_and_forward,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def iv(sat: str, start_h: float, end_h: float) -> Interval:
    return Interval(sat, at(start_h), at(end_h))


WINDOW = {"window_start": T0, "window_end": at(24)}


def test_percentile_interpolates() -> None:
    assert percentile([], 50) is None
    assert percentile([5.0], 90) == 5.0
    assert percentile([0.0, 10.0], 50) == 5.0
    assert percentile([0.0, 10.0, 20.0, 30.0, 40.0], 90) == pytest.approx(36.0)


def test_merge_and_gap() -> None:
    merged = merge_intervals([(at(1), at(2)), (at(1.5), at(3)), (at(5), at(6))])
    assert merged == [(at(1), at(3)), (at(5), at(6))]
    # Gaps in [0, 8]: 0-1 (1 h), 3-5 (2 h), 6-8 (2 h) -> 2 h
    assert longest_gap_s([(at(1), at(3)), (at(5), at(6))], T0, at(8)) == 7200
    assert longest_gap_s([], T0, at(8)) == 8 * 3600


def test_reading_times() -> None:
    times = reading_times(T0, at(24), 4)
    assert times == [at(0), at(6), at(12), at(18)]
    with pytest.raises(ValueError):
        reading_times(T0, at(1), 0)


def test_sf_hand_checked_two_readings_one_bundle() -> None:
    # Readings at 09:00 and 09:30. Pass of A at 10:00-10:10. A sees a GS at 11:00-11:10.
    # Both go up at 10:00 in one session; both delivered at 11:00.
    readings = [at(9), at(9.5)]
    res = store_and_forward(
        readings,
        [iv("A", 10, 10 + 1 / 6)],
        {"A": [iv("A", 11, 11 + 1 / 6)]},
        DelayOptions(),
        **WINDOW,
    )
    assert [d.delay_s for d in res.deliveries] == [7200, 5400]
    assert all(d.uplink_at == at(10) for d in res.deliveries)
    s = res.stats
    assert s.sessions == 1 and s.delivered == 2 and s.undelivered == 0
    assert s.median_delay_s == 6300 and s.worst_delay_s == 7200
    assert s.pct_within_1h == 0 and s.pct_within_6h == 100


def test_sf_unbundled_one_session_per_reading() -> None:
    res = store_and_forward(
        [at(9), at(9.5)],
        [iv("A", 10, 10.2)],
        {"A": [iv("A", 11, 11.1)]},
        DelayOptions(bundle=False, session_s=60),
        **WINDOW,
    )
    assert res.stats.sessions == 2
    assert res.deliveries[1].uplink_at == at(10) + timedelta(seconds=60)


def test_sf_unbundled_capacity_limited_by_pass_length() -> None:
    # 5-minute pass, 120 s sessions -> only 2 of 3 readings fit; the 3rd waits.
    passes = [iv("A", 10, 10 + 5 / 60), iv("A", 12, 12.2)]
    res = store_and_forward(
        [at(9), at(9.1), at(9.2)],
        passes,
        {"A": [iv("A", 13, 13.1)]},
        DelayOptions(bundle=False, session_s=120, min_pass_duration_s=0),
        **WINDOW,
    )
    assert [d.uplink_at for d in res.deliveries][:2] == [at(10), at(10) + timedelta(seconds=120)]
    assert res.deliveries[2].uplink_at == at(12)


def test_sf_reading_during_pass_goes_up_immediately() -> None:
    res = store_and_forward(
        [at(10.05)],
        [iv("A", 10, 10.2)],
        {"A": [iv("A", 10.1, 10.3)]},
        DelayOptions(session_s=30),
        **WINDOW,
    )
    d = res.deliveries[0]
    assert d.uplink_at == at(10.05)
    # Satellite reaches the GS at 10:06: delivered then.
    assert d.delivered_at == at(10.1)


def test_sf_short_pass_skipped() -> None:
    passes = [iv("A", 10, 10 + 30 / 3600), iv("B", 12, 12.2)]  # 30 s pass, then a long one
    res = store_and_forward(
        [at(9)],
        passes,
        {"A": [iv("A", 11, 11.1)], "B": [iv("B", 13, 13.1)]},
        DelayOptions(min_pass_duration_s=60),
        **WINDOW,
    )
    assert res.deliveries[0].satellite_id == "B"
    assert res.deliveries[0].delay_s == 4 * 3600


def test_sf_buffer_limit_defers_readings() -> None:
    # Buffer of 1 message on A: second reading cannot go up until A has downlinked.
    passes = [iv("A", 10, 10.2), iv("A", 12, 12.2)]
    contacts = {"A": [iv("A", 11, 11.1), iv("A", 13, 13.1)]}
    res = store_and_forward(
        [at(9), at(9.5)], passes, contacts, DelayOptions(buffer_limit_messages=1), **WINDOW
    )
    assert res.deliveries[0].uplink_at == at(10)
    assert res.deliveries[1].uplink_at == at(12)
    assert res.deliveries[1].delivered_at == at(13)


def test_sf_ground_latency_added() -> None:
    res = store_and_forward(
        [at(9)],
        [iv("A", 10, 10.2)],
        {"A": [iv("A", 11, 11.1)]},
        DelayOptions(ground_latency_s=90),
        **WINDOW,
    )
    assert res.deliveries[0].delay_s == 2 * 3600 + 90


def test_sf_no_ground_contact_is_undelivered() -> None:
    res = store_and_forward([at(9)], [iv("A", 10, 10.2)], {}, DelayOptions(), **WINDOW)
    assert res.stats.undelivered == 1 and res.stats.median_delay_s is None
    assert res.deliveries[0].uplink_at == at(10)  # it did go up; it just never came down


def test_sf_gap_and_sessions_per_day() -> None:
    passes = [iv("A", 2, 2.2), iv("A", 14, 14.2)]
    res = store_and_forward(
        reading_times(T0, at(24), 24), passes, {"A": [iv("A", 15, 15.1)]}, DelayOptions(), **WINDOW
    )
    assert res.stats.sessions == 2  # two bundled sessions carry all 24 readings
    assert res.stats.sessions_per_day == 2
    assert res.stats.longest_gap_s == pytest.approx(11.8 * 3600)


def test_bent_pipe_needs_simultaneous_visibility() -> None:
    passes = [iv("A", 10, 10.2), iv("B", 12, 12.2)]
    contacts = {"A": [iv("A", 11, 11.1)], "B": [iv("B", 12.1, 12.3)]}  # only B overlaps
    windows = bent_pipe_windows(passes, contacts, 30)
    assert windows == [iv("B", 12.1, 12.2)]
    res = bent_pipe([at(9)], passes, contacts, DelayOptions(), **WINDOW)
    assert res.deliveries[0].delivered_at == at(12.1)
    assert res.deliveries[0].delay_s == pytest.approx(3.1 * 3600)


def test_store_and_forward_beats_bent_pipe_without_overlap() -> None:
    passes = [iv("A", 10, 10.2)]
    contacts = {"A": [iv("A", 11, 11.1)]}
    sf = store_and_forward([at(9)], passes, contacts, DelayOptions(), **WINDOW)
    bp = bent_pipe([at(9)], passes, contacts, DelayOptions(), **WINDOW)
    assert sf.stats.delivered == 1 and bp.stats.delivered == 0

"""Store-and-forward delivery delay model (and a bent-pipe comparison).

Store-and-forward (S&F): a reading taken at time m waits on the device until the next
usable satellite pass (uplink). The satellite stores it until that same satellite is
next in contact with any ground station (downlink). Delivery delay = downlink - m.

Bent-pipe: no on-board storage. A reading can only be delivered while one satellite
sees the device and a ground station at the same time.

Everything here is pure computation on intervals, so it is fast and unit-testable with
hand-built passes. `planning.py` feeds it real passes from the orbit service.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True, slots=True)
class Interval:
    satellite_id: str
    start: datetime
    end: datetime

    @property
    def duration_s(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True)
class DelayOptions:
    # True: all queued readings go up in one session at the start of a pass.
    # False: one session per reading, sessions back to back inside the pass.
    bundle: bool = True
    # Passes shorter than this are not used for uplink (too short to attach + send).
    min_pass_duration_s: float = 60.0
    # Length of one radio session (attach + transfer); limits unbundled capacity.
    session_s: float = 30.0
    # Max messages a satellite stores between uplink and downlink. None = unlimited.
    buffer_limit_messages: int | None = None
    # Extra latency from ground station to your server (backhaul, operator platform).
    ground_latency_s: float = 0.0


@dataclass(frozen=True)
class Delivery:
    measured_at: datetime
    uplink_at: datetime | None
    delivered_at: datetime | None
    satellite_id: str | None

    @property
    def delay_s(self) -> float | None:
        if self.delivered_at is None:
            return None
        return (self.delivered_at - self.measured_at).total_seconds()


@dataclass
class DelayStats:
    readings: int
    delivered: int
    undelivered: int
    median_delay_s: float | None
    p90_delay_s: float | None
    worst_delay_s: float | None
    mean_delay_s: float | None
    pct_within_1h: float
    pct_within_6h: float
    pct_within_24h: float
    longest_gap_s: float
    sessions: int
    sessions_per_day: float


@dataclass
class DelayResult:
    stats: DelayStats
    deliveries: list[Delivery] = field(default_factory=list)


# ---------------------------------------------------------------- helpers


def percentile(sorted_values: list[float], q: float) -> float | None:
    """Linear-interpolated percentile (q in [0, 100]) of an ascending list."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = (len(sorted_values) - 1) * q / 100.0
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def longest_gap_s(
    intervals: list[tuple[datetime, datetime]], start: datetime, end: datetime
) -> float:
    """Longest time inside [start, end] not covered by any interval."""
    cursor, longest = start, 0.0
    for s, e in merge_intervals(intervals):
        if e <= start or s >= end:
            continue
        longest = max(longest, (max(s, start) - cursor).total_seconds())
        cursor = max(cursor, min(e, end))
    return max(longest, (end - cursor).total_seconds())


def reading_times(start: datetime, end: datetime, readings_per_day: float) -> list[datetime]:
    if readings_per_day <= 0:
        raise ValueError("readings_per_day must be positive")
    step = timedelta(seconds=86400.0 / readings_per_day)
    times, t = [], start
    while t < end:
        times.append(t)
        t += step
    return times


class _Downlinks:
    """Next ground-station contact of a given satellite after a time."""

    def __init__(self, contacts: dict[str, list[Interval]]) -> None:
        self._by_sat = {
            sat: merge_intervals([(c.start, c.end) for c in cs]) for sat, cs in contacts.items()
        }
        self._ends = {sat: [e for _, e in iv] for sat, iv in self._by_sat.items()}

    def next_after(self, satellite_id: str, t: datetime) -> datetime | None:
        ends = self._ends.get(satellite_id)
        if not ends:
            return None
        i = bisect.bisect_right(ends, t)
        if i == len(ends):
            return None
        s, _ = self._by_sat[satellite_id][i]
        return max(s, t)


def _stats(
    deliveries: list[Delivery],
    sessions: int,
    window_s: float,
    gap_s: float,
) -> DelayStats:
    delays = sorted(d.delay_s for d in deliveries if d.delay_s is not None)
    n = len(deliveries)

    def pct_within(seconds: float) -> float:
        return round(100.0 * sum(1 for d in delays if d <= seconds) / n, 2) if n else 0.0

    return DelayStats(
        readings=n,
        delivered=len(delays),
        undelivered=n - len(delays),
        median_delay_s=percentile(delays, 50),
        p90_delay_s=percentile(delays, 90),
        worst_delay_s=delays[-1] if delays else None,
        mean_delay_s=sum(delays) / len(delays) if delays else None,
        pct_within_1h=pct_within(3600),
        pct_within_6h=pct_within(6 * 3600),
        pct_within_24h=pct_within(24 * 3600),
        longest_gap_s=round(gap_s, 1),
        sessions=sessions,
        sessions_per_day=round(sessions / (window_s / 86400.0), 3) if window_s > 0 else 0.0,
    )


# ---------------------------------------------------------------- store-and-forward


def store_and_forward(
    readings: list[datetime],
    device_passes: list[Interval],
    gs_contacts: dict[str, list[Interval]],
    options: DelayOptions,
    *,
    window_start: datetime,
    window_end: datetime,
) -> DelayResult:
    """Simulate S&F delivery of `readings` (measured inside [window_start, window_end]).

    Passes and contacts may extend past window_end so late readings can still be
    delivered; anything not delivered by the end of the data counts as undelivered.
    """
    latency = timedelta(seconds=options.ground_latency_s)
    session = timedelta(seconds=options.session_s)
    downlinks = _Downlinks(gs_contacts)
    usable = sorted(
        (p for p in device_passes if p.duration_s >= options.min_pass_duration_s),
        key=lambda p: (p.start, p.satellite_id),
    )
    # Per-satellite list of downlink times of messages currently stored on board.
    on_board: dict[str, list[datetime]] = defaultdict(list)

    pending = sorted(readings)
    queue_idx = 0  # readings before this index are uplinked
    results: dict[int, Delivery] = {}
    sessions = 0

    def free_slots(sat: str, t: datetime) -> float:
        if options.buffer_limit_messages is None:
            return math.inf
        stored = on_board[sat]
        stored[:] = [d for d in stored if d > t]
        return max(0, options.buffer_limit_messages - len(stored))

    def uplink(i: int, sat: str, t: datetime) -> None:
        down = downlinks.next_after(sat, t)
        if down is not None:
            on_board[sat].append(down)
        results[i] = Delivery(
            measured_at=pending[i],
            uplink_at=t,
            delivered_at=None if down is None else down + latency,
            satellite_id=sat,
        )

    waiting: list[int] = []  # indices measured but not yet uplinked, FIFO
    for p in usable:
        # Readings measured up to the end of this pass join the waiting list.
        while queue_idx < len(pending) and pending[queue_idx] < p.end:
            waiting.append(queue_idx)
            queue_idx += 1
        if not waiting:
            continue

        if options.bundle:
            # Backlog (measured before AOS) goes up in one session at AOS; readings
            # measured during the pass go up immediately, one session each, while at
            # least one session still fits before LOS.
            backlog = [i for i in waiting if pending[i] <= p.start]
            live = [i for i in waiting if pending[i] > p.start]
            sent: list[int] = []
            if backlog:
                slots = free_slots(p.satellite_id, p.start)
                batch = backlog[: int(min(len(backlog), slots))]
                for i in batch:
                    uplink(i, p.satellite_id, p.start)
                if batch:
                    sessions += 1
                    sent += batch
            for i in live:
                t = pending[i]
                if t + session > p.end or free_slots(p.satellite_id, t) < 1:
                    continue
                uplink(i, p.satellite_id, t)
                sessions += 1
                sent.append(i)
        else:
            sent = []
            t = p.start
            for i in waiting:
                t = max(t, pending[i])
                if t + session > p.end or free_slots(p.satellite_id, t) < 1:
                    break
                uplink(i, p.satellite_id, t)
                sessions += 1
                sent.append(i)
                t += session
        sent_set = set(sent)
        waiting = [i for i in waiting if i not in sent_set]

    deliveries = [
        results.get(
            i, Delivery(measured_at=m, uplink_at=None, delivered_at=None, satellite_id=None)
        )
        for i, m in enumerate(pending)
    ]
    gap = longest_gap_s([(p.start, p.end) for p in usable], window_start, window_end)
    window_s = (window_end - window_start).total_seconds()
    return DelayResult(stats=_stats(deliveries, sessions, window_s, gap), deliveries=deliveries)


# ---------------------------------------------------------------- bent-pipe


def bent_pipe_windows(
    device_passes: list[Interval], gs_contacts: dict[str, list[Interval]], min_duration_s: float
) -> list[Interval]:
    """Times when one satellite sees the device and a ground station simultaneously."""
    windows: list[Interval] = []
    for p in device_passes:
        for c in merge_intervals([(c.start, c.end) for c in gs_contacts.get(p.satellite_id, [])]):
            s, e = max(p.start, c[0]), min(p.end, c[1])
            if (e - s).total_seconds() >= min_duration_s:
                windows.append(Interval(p.satellite_id, s, e))
    return sorted(windows, key=lambda w: w.start)


def bent_pipe(
    readings: list[datetime],
    device_passes: list[Interval],
    gs_contacts: dict[str, list[Interval]],
    options: DelayOptions,
    *,
    window_start: datetime,
    window_end: datetime,
) -> DelayResult:
    """Deliver each reading at the first common-visibility moment at or after it."""
    latency = timedelta(seconds=options.ground_latency_s)
    session = timedelta(seconds=options.session_s)
    windows = bent_pipe_windows(device_passes, gs_contacts, options.session_s)
    ends = [w.end for w in windows]
    deliveries: list[Delivery] = []
    used_windows: set[int] = set()
    sessions = 0
    for m in sorted(readings):
        i = bisect.bisect_right(ends, m)
        found: Delivery | None = None
        while i < len(windows):
            w = windows[i]
            t = max(w.start, m)
            if t + session <= w.end:
                found = Delivery(m, t, t + latency, w.satellite_id)
                # Bundled backlog delivered at a window's start shares one session.
                shares_session = options.bundle and m <= w.start and i in used_windows
                if not shares_session:
                    sessions += 1
                if m <= w.start:
                    used_windows.add(i)
                break
            i += 1
        deliveries.append(found or Delivery(m, None, None, None))
    gap = longest_gap_s([(w.start, w.end) for w in windows], window_start, window_end)
    window_s = (window_end - window_start).total_seconds()
    return DelayResult(stats=_stats(deliveries, sessions, window_s, gap), deliveries=deliveries)

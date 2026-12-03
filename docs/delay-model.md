# Delay and power model

This document explains what `POST /api/v1/delay-model` and `POST /api/v1/power-plan` compute,
and what they leave out. Code: `backend/app/services/delay/model.py`,
`backend/app/services/power/model.py`, `backend/app/services/planning.py`.

## 1. Geometry

For a device at (lat, lon, alt) and a constellation, we predict over
`[start, start + days + 2 days]`:

- **device passes:** intervals when each satellite is at or above the device's elevation
  mask `min_el`,
- **ground-station contacts:** intervals when each satellite is above each ground station's
  own mask.

The extra 2 days (the *delivery tail*) let readings taken near the end of the window still
reach the ground. Readings are only *taken* inside `[start, start + days]`.

Geometry is cached in Redis, keyed on the TLE version, location, masks, stations and window.

## 2. Readings

Readings are taken at fixed intervals: `t_k = start + k * 86400 / readings_per_day`.

## 3. Store-and-forward (S&F)

For each reading measured at `m`:

1. **Uplink:** the first usable device pass (duration ≥ `min_pass_duration_s`) that ends
   after `m`. Uplink time `u = max(AOS, m)`.
2. **Downlink:** the first ground-station contact *of the same satellite* that ends after
   `u`. Downlink time `d = max(contact start, u)`. If the satellite already sees a station
   at `u`, then `d = u`.
3. **Delivery:** `delivered = d + ground_latency_s`, and **delay = delivered − m**.

Options:

| Option | Effect |
| --- | --- |
| `bundle = true` (default) | Everything queued before AOS goes up in **one session** at AOS. A reading taken during a pass goes up at once in its own session, if one more session fits before LOS. |
| `bundle = false` | One session per reading, back to back from AOS. A pass carries at most `floor(duration / session_s)` readings; the rest wait for the next pass. |
| `min_pass_duration_s` | Passes shorter than this are ignored for uplink. |
| `session_s` | Length of one attach + transfer session. |
| `buffer_limit_messages` | A satellite holds at most N messages between uplink and downlink. A message frees its slot at its downlink time. Readings that do not fit wait for a later pass. |
| `ground_latency_s` | Fixed backhaul delay from ground station to your server. |

A reading that never reaches a ground station before the end of the predicted data
counts as **undelivered**.

## 4. Bent-pipe comparison

With no on-board storage, delivery needs **simultaneous** visibility. For each satellite we
intersect device passes with its ground-station contacts. Overlaps shorter than one
session are dropped. A reading is delivered at the first moment `t ≥ m` inside such an
overlap that still leaves a full session before the overlap ends.

Bent-pipe only does well when a ground station is near the device. With a remote device it
typically delivers far fewer readings, or much later.

## 5. Statistics

Computed over all readings taken in the window:

- **median, p90:** linear-interpolated percentiles of the delays of delivered readings,
- **worst:** maximum delay of delivered readings,
- **% within 1 h / 6 h / 24 h:** delivered within that delay, divided by *all* readings
  (undelivered ones count as late),
- **longest gap:** longest time inside the window with no usable link (S&F: no usable
  device pass; bent-pipe: no overlap window),
- **sessions per day:** radio sessions actually opened, divided by window length in days.
  This is what the power model uses.

## 6. Power budget

Per session (mA·s):

```
attach_time_s × I_rx  +  session_time_s × tx_duty × I_tx  +  session_time_s × (1 − tx_duty) × I_rx
```

Per day (mAh):

```
sessions_per_day × session_charge / 3600
+ readings_per_day × sensor_charge_uAh / 1000
+ I_sleep(µA) / 1000 × (86400 − sessions_per_day × (attach + session time)) / 3600
```

Battery life (days) = `capacity_mAh × (1 − derating%) / mAh_per_day`.

`/power-plan` takes `sessions_per_day` from the S&F model at each reporting interval it
sweeps (bundling and pass availability included). A manual `sessions_per_day` is also
accepted when no location is given.

### Hand-checked example (unit-tested)

TX 100 mA, RX 50 mA, sleep 10 µA, attach 10 s, session 20 s, TX duty 0.25; 4 sessions
and 24 readings per day at 50 µAh each; 2000 mAh battery with 20 % derating:

- session = 500 + 500 + 750 = 1750 mA·s, so 4 sessions = 1.944 mAh
- sensor = 1.2 mAh; sleep = 0.010 × (86400 − 120) / 3600 = 0.240 mAh
- total 3.384 mAh/day, life = 1600 / 3.384 ≈ **472.8 days**

## 7. Limits and assumptions

- Example ground stations and modem profiles are **examples**, not an operator's network
  or a vendor's datasheet. Results with them illustrate the method only.
- No link budget: a pass above the mask is assumed usable. Weather, Doppler, beam
  scheduling, contention with other devices and operator policy are not modelled.
- Each satellite downlinks everything it holds at the first contact (unlimited downlink
  capacity).
- SGP4 accuracy decreases with TLE age; stale TLEs are flagged in the warnings.
- Battery model: constant currents, a single derating factor; no temperature,
  self-discharge curve or voltage cut-off modelling.

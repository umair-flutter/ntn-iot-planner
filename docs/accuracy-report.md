# Pass prediction accuracy report

**Requirement:** AOS/LOS within ±30 s of an independent source, checked on 20 passes of a
public satellite (the ISS).

## Status

| Check | Result |
| --- | --- |
| Internal cross-check (independent code path, same SGP4 model) | ✅ 20/20 passes, max AOS/LOS error 0.18 s |
| External comparison (N2YO or Heavens-Above) | ⏳ **Not run yet.** Needs an N2YO API key or a manually exported pass list. |

Do not claim the ±30 s requirement is externally validated until the external section
below is filled in.

## Method

Our predictor (`app/services/orbit/passes.py`) uses skyfield: SGP4 propagation, skyfield's
TEME→ITRS frame chain and its `find_events` root finder.

`scripts/validate_accuracy.py` compares it against a reference:

- **crosscheck:** `app/services/orbit/reference.py`. Raw `sgp4` propagation on a 1 s
  grid, its own GMST rotation and WGS84 topocentric maths, threshold crossings by linear
  interpolation. It shares only the SGP4 orbit model with skyfield. It verifies frame
  maths and event finding. It cannot reveal SGP4's own error against the real orbit,
  which grows with TLE age (roughly 1-3 km/day for LEO, i.e. about 0.1-0.4 s/day along
  track at 7.5 km/s).
- **n2yo:** N2YO.com radio-passes API. The script first fetches N2YO's own TLE and predicts
  with it, so differences measure prediction maths, not TLE age. N2YO reports whole
  seconds, so expect differences of up to about 1 s.
- **csv:** any pass list you export yourself (e.g. Heavens-Above). Supply the TLE that
  source used, otherwise TLE age contributes to the error. Note that Heavens-Above
  "visible pass" start/end times are when the ISS becomes visible or reaches 10°, so
  compare only with a matching elevation mask.

Reproduce:

```bash
cd backend
python scripts/validate_accuracy.py --source crosscheck --days 4 \
  --tle-file tests/fixtures/celestrak_catnr_25544.tle --start 2026-12-03T12:00:00+00:00
N2YO_API_KEY=... python scripts/validate_accuracy.py --source n2yo --days 4 \
  --report ../docs/accuracy-report.md
```

## Results

### Internal cross-check: independent sgp4 + frames + brute-force search

- Run: 2026-12-03 18:33 UTC
- Satellite: ISS (ZARYA) (NORAD 25544), TLE epoch 2026-12-03 01:41:17 UTC
- Observer: 41.39, 2.17, 50.0 m; min elevation 10.0 deg; 4.0 days
- Passes compared: 20 (unmatched reference passes: 0)
- AOS/LOS error: max 0.23 s, mean 0.04 s
- TCA error: max 0.10 s
- Target AOS/LOS within +/-30 s: **PASS**

| # | AOS (ours, UTC) | dAOS s | dLOS s | dTCA s | max el ours | max el ref |
|---|---|---|---|---|---|---|
| 1 | 2026-12-03 12:51:46 | +0.01 | +0.03 | -0.09 | 14.3 | 14.3 |
| 2 | 2026-12-03 14:28:50 | +0.02 | +0.01 | -0.05 | 19.9 | 19.9 |
| 3 | 2026-12-03 16:05:12 | +0.03 | +0.02 | +0.04 | 86.1 | 86.1 |
| 4 | 2026-12-03 17:43:56 | +0.03 | +0.21 | +0.04 | 10.8 | 10.8 |
| 5 | 2026-12-04 08:48:22 | +0.07 | +0.02 | -0.02 | 26.3 | 26.3 |
| 6 | 2026-12-04 10:24:42 | +0.01 | +0.03 | +0.02 | 38.9 | 38.9 |
| 7 | 2026-12-04 12:03:14 | +0.01 | +0.01 | +0.07 | 15.4 | 15.4 |
| 8 | 2026-12-04 13:40:49 | +0.02 | +0.02 | -0.04 | 16.7 | 16.7 |
| 9 | 2026-12-04 15:17:09 | +0.02 | +0.01 | +0.09 | 51.6 | 51.6 |
| 10 | 2026-12-04 16:54:30 | +0.01 | +0.14 | -0.02 | 18.7 | 18.7 |
| 11 | 2026-12-05 08:01:11 | +0.23 | +0.03 | +0.07 | 15.6 | 15.6 |
| 12 | 2026-12-05 09:36:23 | +0.01 | +0.00 | -0.04 | 61.7 | 61.7 |
| 13 | 2026-12-05 11:14:36 | +0.03 | +0.01 | -0.09 | 17.6 | 17.6 |
| 14 | 2026-12-05 12:52:42 | +0.03 | +0.01 | -0.01 | 14.8 | 14.9 |
| 15 | 2026-12-05 14:29:08 | +0.03 | +0.01 | -0.10 | 33.9 | 33.9 |
| 16 | 2026-12-05 16:05:56 | +0.03 | +0.05 | +0.04 | 31.8 | 31.8 |
| 17 | 2026-12-06 08:48:14 | +0.12 | +0.02 | -0.06 | 78.4 | 78.4 |
| 18 | 2026-12-06 10:25:58 | +0.01 | +0.02 | -0.01 | 21.6 | 21.6 |
| 19 | 2026-12-06 12:04:26 | +0.02 | +0.01 | -0.07 | 14.1 | 14.1 |
| 20 | 2026-12-06 13:41:07 | +0.03 | +0.03 | +0.10 | 24.8 | 24.7 |

### External: N2YO / Heavens-Above

Not run yet. Run the `n2yo` command above with a free API key (https://www.n2yo.com/api/),
or export 20 ISS passes and run `--source csv`. The script appends its results here.

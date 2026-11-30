# Day/night navigation design sweep

5 statute miles, 30 mph, constant altitude, suburban, clear, visibility 10km, GNSS denied; separate 95% bounds

40 optics combinations × 4 altitudes × 2 lighting × 2 budgets = 640 screened; 32 propagated including active radar alternatives. Budget values are declared design assumptions, not inferred sensor capabilities. No global optimum claim.

Objective: minimize max(horizontal95/1m, vertical95/0.5m) after 30s

Initial 30 seconds are excluded from the optimization objective; full-run maxima are retained in JSON. No hardware, power, mass, weather or integrity qualification is implied. Thermal uses 1280 pixels; visible daylight uses 3840 pixels. A compatible thermal reference is required at night. Shared camera width represents the selected imaging channel, not two actual cameras with identical specifications.

| Light | Budget | Altitude ft | FOV deg | Exposure ms | Worst H95 after30 m | Worst V95 after30 m |
|---|---|---:|---:|---:|---:|---:|
| Day | Baseline budget | 200 | 110 | 2.0 | 0.663 | ±0.385 |
| Day | Optimistic budget | 300 | 110 | 2.0 | 0.464 | ±0.127 |
| Night unlit | Baseline budget | 200 | 70 | 0.1 | 0.977 | ±0.385 |
| Night unlit | Optimistic budget | 200 | 70 | 0.1 | 0.624 | ±0.126 |

## Settings and reproducibility

Run `python optimize.py`. Full settings, endpoint results and all tested altitudes are in `optimization_results.json`.

Baseline budget: map 0.15 m per axis; range 0.10 m; surface/datum 0.10 m; range calibration 0.03 m; camera calibration 0.03 m; boresight 0.01 deg; timestamp 0.005 s; compensated age 0.10 s; map interval 1 s; motion/range interval 0.5 s; visual velocity 0.05 m/s; thermal contrast 0.7.

Optimistic budget: map 0.05 m per axis; range 0.03 m; surface/datum 0.05 m; range calibration 0.01 m; camera calibration 0.02 m; boresight 0.005 deg; timestamp 0.002 s; compensated age 0.05 s; map interval 0.2 s; motion interval 0.2 s; range interval 0.1 s; visual velocity 0.01 m/s; thermal contrast 1.0. All linear uncertainties are 1 sigma.

The 0.15 m image matching noise floor and 0.5% distance reserve remain. The model still selects one motion source and one absolute candidate rather than implementing federated fusion. Fix-age compensation is an error-budget approximation, not a delayed-state filter. Vertical model assumes a valid known surface; slope, return selection, geoid errors and mounting effects must fit the declared combined uncertainty. These independence/Gaussian assumptions require validation.

## Night integration sensitivity

Thermal detector noise versus integration time is not modeled, so 0.1 ms is an unvalidated optimum. Holding the night budget fixed:
- 0.1 ms: 0.624 m horizontal; ±0.126 m vertical (worst after 30 s).
- 2 ms: 0.636 m horizontal; ±0.126 m vertical (worst after 30 s).
- 5 ms: 0.695 m horizontal; ±0.126 m vertical (worst after 30 s).
- 10 ms: 0.872 m horizontal; ±0.126 m vertical (worst after 30 s).

## Night at 1000 ft: resolution sensitivity

Same optimistic budget and 0.1 ms integration; FOV screened per resolution. Higher thermal resolution is an assumed capability, not a selected device.
- 640 pixels, 30 deg: 4.719 m horizontal; ±0.129 m vertical.
- 1280 pixels, 30 deg: 1.191 m horizontal; ±0.129 m vertical.
- 1920 pixels, 30 deg: 0.758 m horizontal; ±0.129 m vertical.
- 3840 pixels, 50 deg: 0.673 m horizontal; ±0.129 m vertical.

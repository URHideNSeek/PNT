# Navigation Trust Simulator

Streamlit prototype for exploring aircraft speed, altitude, weather, sensor availability, and modeled position uncertainty. Version 0.3.0 uses explicit engineering assumptions. Weather response and observation quality have not been calibrated against hardware or flight measurements.

## Run

Python 3.11 or newer is recommended.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows, activate with `.venv\Scripts\activate`. Open the address printed by Streamlit, usually http://localhost:8501. The app runs without external services or API keys.

## Controls and outputs

- Groundspeed from 0 to 80 mph, altitude from 20 to 1,500 ft AGL, 1/5/6/10/12 statute mile legs, and mission progress. Zero groundspeed selects a timed hover.
- Urban, suburban, built rural, or open-field geometry.
- Day, dusk, lit night, and unlit night; overcast; 50–10,000 m visibility; independent none/low/medium/high rain and falling snow; snow-covered ground; wet sensor window.
- Visible, thermal/LWIR, radar, LiDAR, barometer, INS, and GNSS availability. Qualitative rain/snow categories can be combined to explore mixed precipitation.
- Lower/medium/higher/custom inertial error assumptions, camera sampling and exposure, thermal contrast, LiDAR range, reference compatibility, quality threshold, and map uncertainty.
- GNSS outage after launch, denied GNSS throughout the leg, misleading GNSS residual, bad map-match residual, and a final interval without map fixes.
- Reference scene, visible/thermal forward views, visible nadir view, schematic radar returns, example semantic labels, edge view, and candidate tracks.
- Modeled 95% horizontal radius and vertical interval, conditional probability of being within a selected radius, source quality index, trust events, availability comparisons, JSON and CSV downloads.

All images are deterministic procedural drawings. Their appearance changes with scenario controls. Camera sampling changes the displayed sampling/blur as well as the numerical model. Exposure changes visible brightness and motion smear. Disabled cameras display a placeholder, and thermal imagery feeds example processing layers when it is the only enabled camera. Thermal shades illustrate contrast, not calibrated temperature. Radar points illustrate returns, not an RF simulation. Scene labels and candidate tracks derive from known synthetic geometry. The model uses the selected scenario's assumed quality, not computer vision on rendered images.

## Estimation assumptions

`model.py` propagates a per-horizontal-axis covariance with state `[position, velocity, accelerometer_bias, tilt, gyro_bias]`. The transition includes accelerometer and gravity-projected tilt error, plus gyro-bias-driven tilt growth. Angular random walk enters process noise. Inputs and calculations use SI units. Without INS, the vertical unmeasured-acceleration assumption also increases. The same variance is assumed for both horizontal axes, giving a circular 95% radius `sqrt(-2 ln 0.05) * sigma`. Vertical uses a separate `[height, vertical_velocity]` covariance and `1.96 * sigma` interval. The two displayed 95% figures are marginal bounds.

Relative-motion observations use the lowest modeled velocity variance among eligible visible, thermal, and radar sources. Absolute updates select the lowest-variance eligible GNSS or image match at each time step. This first version selects within each family rather than statistically fusing several correlated estimates. Non-selected sources remain available for inspection. A full federated estimator with maintained cross-covariances is future work.

Conservative repeated-observation floors retain map registration, image quality, GNSS systematic error, and height datum uncertainty. A measurement cannot raise position variance above the prior solely because its floor is larger. Image fixes retain the combined sampling/quality and registration variance as a conservative floor. A conservative relative-odometry reserve grows at 0.5% of distance since the last absolute fix, divided by source quality. Both that coefficient and the weather/texture response require calibration. Barometric and LiDAR datum floors are conservative illustrative values, not measured properties.

Generic inertial profiles are sensitivity inputs, not selected-vendor performance claims. In-run bias instability does not specify an entire outage error distribution. Initialization, calibration, vibration, thermal effects, and estimator quality matter. The constant-velocity comparison without INS uses 1.5 m/s²/√Hz unmeasured-acceleration process-noise density and assumes some separate means of maintaining flight. Metric camera velocity also assumes an independent scale source such as stereo or known range. It does not demonstrate flight-control feasibility without inertial sensing.

The integrity example uses a 3σ scalar innovation gate. It tests explicit instantaneous offsets, not a complete spoofing or fault-detection strategy. Larger predicted uncertainty can admit a wrong observation. When an injected fault passes the gate, the app marks assurance invalid and suppresses the tolerance probability. Zero-mean covariance curves then remain diagnostic nominal curves. All GNSS and map attempts are logged, including intermediate rejections and eligible alternatives that were not selected. Only a selected injected fault invalidates assurance. Map fixes occur at the exact configured interval, independently of the two-second relative/GNSS observation cadence. The app does not propagate an actual estimated position or an independent ground-truth error trajectory.

LiDAR range is interpreted as height relative to a known surface for the vertical estimate, with a 1 m global-datum floor plus quality-dependent range noise. Real deployments need terrain/surface elevation and attitude compensation. The app does not infer global height or surrounding obstacle clearance from one range return.

## Boundaries and calibration path

Each run holds speed, altitude, and environment constant. Progress changes elapsed time and sampled procedural geometry. A 10-mile setting evaluates constant-condition propagation for an out-and-back-length flight. It does not model the target climb, landing rejection state machine, flight energy, or actual route geometry.

Replace assumed source-quality coefficients and noise floors with measured performance across the requested environmental matrix. Next, ingest synchronized image/IMU/range logs, extract actual features and residuals, and compare reported bounds with independent ground truth. Only then calibrate detection probabilities, error tails, common failure behavior, and mission acceptance thresholds. Preserve camera/IMU/map dependencies when extending the fusion architecture.

Architecture references support the method, not the numerical weather coefficients.

- VINS-Mono, camera–IMU estimation. https://arxiv.org/abs/1708.03852
- VPAIR, aerial image reference matching. https://arxiv.org/abs/2205.11567
- Thermal photometric calibration. https://ntrs.nasa.gov/citations/20220001567
- PX4 navigation filter and consistency checks. https://docs.px4.io/main/en/advanced_config/tuning_the_ecl_ekf.html
- Streamlit application testing. https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest

## Test

```bash
python -m pip install pytest
python -m pytest -q
```

Tests cover uncertainty floors, GNSS denial, thermal reference compatibility, range limits, fault rejection and accepted-fault invalidation, missed fixes, inertial sensitivity, environmental combinations, deterministic rendering, and the normal Streamlit entry point with changed controls.

## Git and hosting

Repository https://github.com/URHideNSeek/PNT

Hosted app https://urpnts.streamlit.app/

```bash
git clone https://github.com/URHideNSeek/PNT.git
cd PNT
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

For Streamlit Community Cloud, select repository `URHideNSeek/PNT`, branch `main`, and entry point `app.py`. Use Python 3.12 for the tested runtime. No app secrets or API keys are required. Hosting status is tracked separately from the source commit.

## Input audit

All scenario inputs, including conditional hover and GNSS-outage inputs, are exercised through Streamlit AppTest. Context-dependent fields are disabled when their source or Custom INS mode is inactive. Tests assert expected numerical or source-status effects, exact map timing, fault logging, appropriate no-effect cases, and rendering changes. See [CONTROL_AUDIT.md](CONTROL_AUDIT.md) for the control inventory and verification scope.

## Accuracy budgets and day/night optimization (0.2.0)

The main-page requirement sliders cover 0.1–10 m horizontal radius and vertical half-width. Default requirements are 1 m and ±0.5 m. New controls expose range noise, surface/datum uncertainty, range and camera calibration error, boresight projection error, residual timestamp uncertainty, compensated map-processing age, and independent motion/range update intervals. GNSS and barometer retain their 2 s cadence. Defaults use 0.15 m horizontal map registration, 0.10 m range noise, 0.10 m datum uncertainty, 0.03 m calibration errors, 0.01 deg boresight uncertainty, 5 ms timestamp uncertainty, 0.1 s compensated processing age, 1 s map updates, and 0.5 s motion/range updates.

Pre-update and post-update bounds are evaluated at each observation event. The app reports endpoint results, full-run maxima including initialization, and maxima after the first 30 s. Vertical uncertainty is a half-width, not a radius. These are separate marginal 95% bounds. Between-event monotonic growth is assumed for this fixed-condition model; no continuous-time formal bound is claimed.

Run `python optimize.py` to reproduce the bounded optics and sensor-budget study. See [OPTIMIZATION.md](OPTIMIZATION.md) and `optimization_results.json` for all assumptions, results and full presets. Main-page buttons load the best tested daylight and night designs into every corresponding control. Radar alternatives transmit and do not supply absolute fixes. The night optimum is conditional on a compatible thermal reference, ideal contrast and an unvalidated short integration time. The model does not simulate thermal detector integration/noise tradeoffs. More conservative 2–10 ms night integration sensitivity is documented in the study.

## Component-reference baselines (0.3.0)

New app sessions use the clear-weather daylight reference in `sensor_reference.DAY_BASELINE`: 300 ft, 30 mph, five miles, GNSS denied, radar disabled, 4096-pixel visible camera at70deg/2ms, separate1280-pixel32deg/2ms thermal reference,100m range limit,0.15m horizontal map sigma and0.10m surface/datum sigma. Day requirement is1m horizontal /±0.5m vertical; the night button sets1.5m /±0.5m and enables thermal reference compatibility. Modeled settled bounds are about0.759m /±0.255m by day and1.133m /±0.255m at night. These are hypothetical integration budgets referencing commercial components, not vendor guarantees.

The Sensors & input assumptions tab maps every exported scenario field to its hardware candidate or mission/system budget, with current values, performance characteristics, manufacturer sources and NDAA evidence labels. FLIR Boson SX8, LightWare SF20/HA and VOXL2 have reviewed manufacturer claims; remaining exact components are unverified. Neither ITAR-free nor manufacturer location proves NDAA compliance. This is not an NDAA-approved whole-system BOM or an exhaustive best-on-market ranking. Older optimistic results remain explicitly historical and do not load into the baseline buttons.

Visible and thermal acquisition parameters are independent. Legacy model callers may omit the optional thermal fields to retain shared-camera behavior. The0.05m range sigma,0.05deg projection sigma, camera velocity noise and thermal integration are explicit assumptions, not statistically qualified substitutions of manufacturer accuracy limits.

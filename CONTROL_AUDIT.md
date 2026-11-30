# Navigation simulator input audit

Version 0.1.2. All 131 automated tests passed. The inventory covers all 45 scenario inputs, including conditional hover duration and GNSS outage time. Automated tests change the actual Streamlit widgets through AppTest and assert numerical, temporal, or source-use effects. Context-specific prerequisites are enabled before changing a dependent control.

## Control inventory

| Input | Changed to | Verified behavior |
|---|---|---|
| Groundspeed (mph) | 60 | Shorter travel time at fixed distance, larger image motion smear |
| Altitude AGL (ft) | 1000 | Lower image quality and LiDAR dropout beyond its range |
| Mission distance (statute miles) | 10.0 | Longer elapsed time and correct traveled distance |
| Mission progress (%) | 50 | Shorter elapsed time at selected mission progress |
| Built environment | Open field | Reduced image observation quality in the chosen degraded condition |
| Illumination | Night unlit | Reduced image observation quality in the chosen degraded condition |
| Overcast | True | Reduced image observation quality in the chosen degraded condition |
| Meteorological visibility (m) | 100 | Reduced image observation quality in the chosen degraded condition |
| Rain | High | Reduced image observation quality in the chosen degraded condition |
| Falling snow | High | Reduced image observation quality in the chosen degraded condition |
| Snow-covered ground | True | Reduced image observation quality in the chosen degraded condition |
| Wet / obscured sensor window | True | Reduced image observation quality in the chosen degraded condition |
| GNSS mode | Available | GNSS updates selected and smaller modeled horizontal radius |
| INS / IMU available | False | Larger position uncertainty in a scenario where this input contributes |
| INS accuracy assumption | Higher drift assumption | Larger position uncertainty in a scenario where this input contributes |
| Visible forward + downward cameras | False | Visible quality becomes zero and visible motion aiding stops |
| Thermal / LWIR camera | False | Thermal quality becomes zero and thermal motion aiding stops |
| Active radar · transmission enabled | True | Radar velocity aids an otherwise unaided case |
| Downward LiDAR altimeter | False | Larger vertical uncertainty with horizontal estimate unchanged |
| Barometer | False | Larger vertical uncertainty with horizontal estimate unchanged |
| Georeferenced map available | False | Map quality becomes zero, absolute map updates stop, drift grows |
| Compatible thermal reference / validated cross-modal matcher | True | A compatible thermal reference enables absolute fixes with visible cameras disabled |
| Reference imagery also shows snow | True | Compatible snow reference improves image-match quality |
| Map registration uncertainty, 1σ per axis (m) | 30.0 | Larger position uncertainty in a scenario where this input contributes |
| Nominal map-fix interval (s) | 31 | Updates occur at exact 31-second intervals, including odd timestamps |
| Withhold map fixes for final (s) | 120 | Final 120-second gap appears in fix age and position uncertainty |
| Minimum assumed quality index | 0.8 | Measurements below selected quality threshold are excluded |
| Required horizontal radius (m) | 0.5 | Tolerance probability changes while estimated position uncertainty stays fixed |
| Camera width (pixels) | 640 | Image sampling and exposure smear change with the camera geometry |
| Horizontal field of view (degrees) | 110 | Image sampling and exposure smear change with the camera geometry |
| Exposure / integration time (ms) | 20.0 | Exposure changes brightness, blur, observation quality and motion smear |
| Thermal contrast assumption | 0.1 | Reduced contrast lowers thermal quality and can remove thermal map aiding |
| Selected LiDAR maximum range (m) | 50.0 | Range limit removes LiDAR and increases vertical uncertainty |
| Visual velocity noise at quality 1, 1σ (m/s) | 1.0 | Larger position uncertainty in a scenario where this input contributes |
| Radar velocity noise at quality 1, 1σ (m/s) | 1.0 | Larger position uncertainty in a scenario where this input contributes |
| Initial position uncertainty, 1σ (m) | 10.0 | Larger position uncertainty in a scenario where this input contributes |
| Initial velocity uncertainty, 1σ (m/s) | 1.0 | Larger position uncertainty in a scenario where this input contributes |
| Initial tilt uncertainty, 1σ (deg) | 0.5 | Larger position uncertainty in a scenario where this input contributes |
| Custom accel bias assumption (µg) | 500.0 | Larger position uncertainty in a scenario where this input contributes |
| Custom gyro bias assumption (deg/hr) | 20.0 | Larger position uncertainty in a scenario where this input contributes |
| Custom gyro ARW (deg/√hr) | 2.0 | Larger position uncertainty in a scenario where this input contributes |
| Injected map residual (m) | 100.0 | Injected map residual appears in the trust events and gate decision |
| Injected misleading GNSS residual (m) | 0.1 | An injected wrong GNSS observation passing the gate invalidates assurance |
| Hover duration (s) | 900 | Elapsed hover time changes uncertainty while traveled distance remains zero |
| GNSS loss after (s) | 300.0 | Longer GNSS availability reduces final fix age and uncertainty |

## Corrections

- Calculation and image caches include the model version. Every widget test compares its cached numerical result with a fresh model calculation.

- Visible and thermal views now show disabled placeholders when their camera is disabled. Thermal alone can supply the example feature and track layers.
- Camera sampling affects the displayed view and the numerical quality calculation. Exposure affects visible brightness and motion blur.
- Custom INS, radar noise, thermal-reference, GNSS-fault, and map settings are disabled outside their applicable modes. Hover disables route distance. Reducing the mission horizon clamps the withheld-fix interval.
- Quality calculations retain full precision internally. The source table distinguishes used observations from eligible alternatives and shows update counts.
- Every attempted absolute fix is logged. Only a selected wrong observation invalidates assurance. Eligible unselected alternatives do not invalidate the selected solution.
- Map updates occur at exact configured times. Inactive map parameters do not change propagation. Continuous process-noise integration prevents extra timestamps from changing uncertainty solely through integration-step subdivision.
- Conservative observation floors preserve uncertainty without making a worse observation raise the prior variance. Image quality and LiDAR range noise remain represented in their respective bounds.

## Interpretation

A control can appropriately leave the final position metric unchanged when a stronger observation dominates, a systematic floor dominates, or the source is disabled. The tests include appropriate no-effect assertions as well as active-contribution scenarios. LiDAR and barometer affect vertical state. The requested tolerance affects the probability and acceptance decision, while the predicted uncertainty remains independent of that requested tolerance.

Weather response, sensor noise, and image quality coefficients remain unvalidated engineering assumptions. Passing these checks verifies implementation behavior and data flow. Hardware performance and actual flight accuracy require calibration against independent ground truth. Synthetic views and scene labels do not constitute measured image detection.

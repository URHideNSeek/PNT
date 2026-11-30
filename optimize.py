"""Reproducible bounded day/night design sweep; not hardware qualification.
Run: python optimize.py. Writes optimization_results.json and OPTIMIZATION.md.
"""
from dataclasses import replace
import json
from pathlib import Path
from model import Scenario, simulate, sensor_observations, MODEL_VERSION


def run():
    rows = []
    for lighting in ['Day', 'Night unlit']:
        for tier in ['Baseline budget', 'Optimistic budget']:
            base = Scenario(speed_mph=30, distance_miles=5, elapsed_s=600,
                lighting=lighting, visibility_m=10000, gps='Unavailable',
                map_sigma_m=.15, map_interval_s=1., lidar_max_m=400,
                image_width=3840 if lighting == 'Day' else 1280,
                thermal_reference=lighting != 'Day', thermal_contrast=.7,
                visual_velocity_sigma=.05, radar=False,
                target_tolerance_m=1, vertical_tolerance_m=.5)
            if tier == 'Optimistic budget':
                base = replace(base, map_sigma_m=.05, range_sigma_m=.03,
                    height_datum_sigma_m=.05, range_calibration_sigma_m=.01,
                    camera_calibration_sigma_m=.02, attitude_sigma_deg=.005,
                    timing_sigma_s=.002, map_latency_s=.05,
                    map_interval_s=.2, motion_interval_s=.2, range_interval_s=.1,
                    visual_velocity_sigma=.01, thermal_contrast=1.)
            for altitude in [200, 300, 400, 1000]:
                candidates = []
                for fov in [30, 50, 70, 90, 110]:
                    for exposure in [.1, .5, 1., 2., 5., 10., 20., 40.]:
                        s = replace(base, altitude_ft=altitude, hfov_deg=fov, exposure_ms=exposure)
                        _, q, _ = sensor_observations(s)
                        match = q['Georeferenced image match']
                        # Optimize the observation budget first; verify each altitude by propagation.
                        if match >= s.quality_threshold:
                            image = max(.15, 2*s.ground_sample_m) / match
                            candidates.append((image, fov, exposure, s))
                if not candidates:
                    continue
                s = min(candidates, key=lambda c:c[:3])[3]
                r = simulate(s)
                rows.append({'lighting':lighting, 'tier':tier, 'altitude_ft':altitude,
                    'horizontal_95_m':r['radius_m'], 'vertical_95_m':r['vertical_m'],
                    'worst_after_30s_horizontal_m':r['settled_horizontal_m'],
                    'worst_after_30s_vertical_m':r['settled_vertical_m'],
                    'full_run_horizontal_m':r['worst_horizontal_m'],
                    'full_run_vertical_m':r['worst_vertical_m'],
                    'map_quality':r['qualities']['Georeferenced image match'],
                    'settings':s.to_dict()})
    # Evaluate active-radar alternatives separately; passive designs remain in the output.
    for passive in list(rows):
        candidate = Scenario(**passive['settings'])
        candidate = replace(candidate, radar=True, radar_velocity_sigma=.01 if passive['tier'] == 'Optimistic budget' else .05)
        r = simulate(candidate)
        active = dict(passive, settings=candidate.to_dict(),
            horizontal_95_m=r['radius_m'], vertical_95_m=r['vertical_m'],
            worst_after_30s_horizontal_m=r['settled_horizontal_m'],
            worst_after_30s_vertical_m=r['settled_vertical_m'],
            full_run_horizontal_m=r['worst_horizontal_m'], full_run_vertical_m=r['worst_vertical_m'])
        rows.append(active)
    best=[]
    for lighting in ['Day','Night unlit']:
        for tier in ['Baseline budget','Optimistic budget']:
            eligible=[r for r in rows if r['lighting']==lighting and r['tier']==tier]
            # Minimize worst normalized horizontal/vertical requirement after initial 30 s. Radar alternatives transmit.
            best.append(min(eligible,key=lambda r:max(r['worst_after_30s_horizontal_m'],r['worst_after_30s_vertical_m']/.5)))
    payload={'model_version':MODEL_VERSION,'objective':'minimize max(horizontal95/1m, vertical95/0.5m) after 30s',
        'scope':'5 statute miles, 30 mph, constant altitude, suburban, clear, visibility 10km, GNSS denied; separate 95% bounds',
        'search':'40 optics combinations × 4 altitudes × 2 lighting × 2 budgets = 640 screened; 32 propagated including active radar alternatives. Budget values are declared design assumptions, not inferred sensor capabilities. No global optimum claim.',
        'best':best,'all_altitudes':rows}
    payload['night_integration_sensitivity'] = []
    night = next(r for r in best if r['lighting']=='Night unlit' and r['tier']=='Optimistic budget')
    for integration in [.1, 2., 5., 10.]:
        r = simulate(replace(Scenario(**night['settings']), exposure_ms=integration))
        payload['night_integration_sensitivity'].append({'integration_ms':integration,
            'horizontal_95_worst_after30_m':r['settled_horizontal_m'],
            'vertical_95_worst_after30_m':r['settled_vertical_m']})
    payload['night_1000ft_resolution_sensitivity'] = []
    for width in [640, 1280, 1920, 3840]:
        choices = []
        for fov in [30,50,70,90,110]:
            case = replace(Scenario(**night['settings']),altitude_ft=1000,image_width=width,hfov_deg=fov)
            _, quality, _ = sensor_observations(case)
            q = quality['Georeferenced image match']
            if q >= case.quality_threshold:
                choices.append((max(.15,2*case.ground_sample_m)/q,case))
        if choices:
            case = min(choices,key=lambda c:c[0])[1]
            r = simulate(case)
            payload['night_1000ft_resolution_sensitivity'].append({'width_pixels':width,'hfov_deg':case.hfov_deg,
                'horizontal_95_worst_after30_m':r['settled_horizontal_m'],
                'vertical_95_worst_after30_m':r['settled_vertical_m']})
    Path('optimization_results.json').write_text(json.dumps(payload,indent=2))
    lines=['# Day/night navigation design sweep','',payload['scope'],'',payload['search'],'',
        'Objective: '+payload['objective'], '',
        'Initial 30 seconds are excluded from the optimization objective; full-run maxima are retained in JSON. No hardware, power, mass, weather or integrity qualification is implied. Thermal uses 1280 pixels; visible daylight uses 3840 pixels. A compatible thermal reference is required at night. Shared camera width represents the selected imaging channel, not two actual cameras with identical specifications.','','| Light | Budget | Altitude ft | FOV deg | Exposure ms | Worst H95 after30 m | Worst V95 after30 m |','|---|---|---:|---:|---:|---:|---:|']
    for r in best:
        s=r['settings'];lines.append(f"| {r['lighting']} | {r['tier']} | {r['altitude_ft']} | {s['hfov_deg']} | {s['exposure_ms']} | {r['worst_after_30s_horizontal_m']:.3f} | ±{r['worst_after_30s_vertical_m']:.3f} |")
    lines+=['','## Settings and reproducibility','','Run `python optimize.py`. Full settings, endpoint results and all tested altitudes are in `optimization_results.json`.','',
        'Baseline budget: map 0.15 m per axis; range 0.10 m; surface/datum 0.10 m; range calibration 0.03 m; camera calibration 0.03 m; boresight 0.01 deg; timestamp 0.005 s; compensated age 0.10 s; map interval 1 s; motion/range interval 0.5 s; visual velocity 0.05 m/s; thermal contrast 0.7.','',
        'Optimistic budget: map 0.05 m per axis; range 0.03 m; surface/datum 0.05 m; range calibration 0.01 m; camera calibration 0.02 m; boresight 0.005 deg; timestamp 0.002 s; compensated age 0.05 s; map interval 0.2 s; motion interval 0.2 s; range interval 0.1 s; visual velocity 0.01 m/s; thermal contrast 1.0. All linear uncertainties are 1 sigma.','',
        'The 0.15 m image matching noise floor and 0.5% distance reserve remain. The model still selects one motion source and one absolute candidate rather than implementing federated fusion. Fix-age compensation is an error-budget approximation, not a delayed-state filter. Vertical model assumes a valid known surface; slope, return selection, geoid errors and mounting effects must fit the declared combined uncertainty. These independence/Gaussian assumptions require validation.']
    lines += ['', '## Night integration sensitivity', '',
        'Thermal detector noise versus integration time is not modeled, so 0.1 ms is an unvalidated optimum. Holding the night budget fixed:']
    for r in payload['night_integration_sensitivity']:
        lines.append(f"- {r['integration_ms']:g} ms: {r['horizontal_95_worst_after30_m']:.3f} m horizontal; ±{r['vertical_95_worst_after30_m']:.3f} m vertical (worst after 30 s).")
    lines += ['', '## Night at 1000 ft: resolution sensitivity', '', 'Same optimistic budget and 0.1 ms integration; FOV screened per resolution. Higher thermal resolution is an assumed capability, not a selected device.']
    for r in payload['night_1000ft_resolution_sensitivity']:
        lines.append(f"- {r['width_pixels']} pixels, {r['hfov_deg']} deg: {r['horizontal_95_worst_after30_m']:.3f} m horizontal; ±{r['vertical_95_worst_after30_m']:.3f} m vertical.")
    Path('OPTIMIZATION.md').write_text('\n'.join(lines)+'\n')
    for r in best: print({k:v for k,v in r.items() if k!='settings'}, {k:r['settings'][k] for k in ['hfov_deg','exposure_ms']},flush=True)

if __name__=='__main__': run()

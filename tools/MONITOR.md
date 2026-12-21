# v0.9.4 offline discharge monitor

Run from the repository root with Python 3.10 or later, using exports from a single car.

    python tools/monitor.py first.zip second.zip --full first.zip --notes notes.json
    python -m unittest discover -s tools

Supply each export once. Repeat --full for each export whose first session begins after a confirmed full charge. The option creates a discharge boundary, even when the preceding SOC is similar. It is a driver annotation, never inferred from voltage. Keep exports and notes private.

The optional notes file follows JOURNEYS.md. For example, {"second.zip":"unplugged"} joins only when no charge or missed trip occurred and other continuity checks pass. Without confirmation, gaps longer than five seconds split periods. Include all prior exports and notes on each run. Output uses chronological scan numbers. Neither data nor annotations are uploaded. No Pelican profile change is needed.

## Interpretation

- estimated_display uses the original offline calibration through 77.3% raw, extends that line to 80.6%, then interpolates from 87% displayed to 100% at 92.3% raw. The two high anchors are fitted observations. Do not use them as validation. Values outside 21.7–92.3% raw are withheld. Other tools keep their previous ranges.
- Each SOC band uses the nearest raw sample within 20 seconds. The 85 and 90 thresholds are analytical bins, not MG specifications. Peak return depends on braking opportunities. High-charge exposure triggers caution. A whole-drive level 1 or 2 estimate then requires agreement from at least 30 qualifying lower-charge samples. Level 3 retains its reference score. The method assumes one setting per drive. No high-SOC power limit is inferred.
- The temperature fit uses one median response per qualifying session, at least five sessions, three temperatures, at least 8 C span and coverage of 25 C. The reported response at 25 C subtracts the fitted slope times the difference from 25 C. These exploratory in-sample comparisons cannot isolate temperature from charge, load or sampling. See BATTERY.md for step filters.
- The only additional grouping exception permits one 5–6 second power gap with at least 99% overall coverage, within 30 seconds of either end of the power trace. Both boundary powers must be at most 1 kW in magnitude. Nearby speeds must be within 1 km/h of zero with observations from up to 3 seconds before the gap and at or after 0.5 seconds before its end, through 3 seconds after. Hidden events remain possible. The missing interval contributes no energy. The underlying energy integrator is unchanged.
- Period sums count only observed net kWh and within-session raw SOC drops. The full-to-last raw drop also includes any SOC movement across gaps. A raw-span extrapolation requires two qualifying scans and at least 50 sampled percentage points. This cannot independently establish usable capacity or battery health.

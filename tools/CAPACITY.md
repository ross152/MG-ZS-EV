# v0.9.5 offline capacity review

Run from the repository root with Python 3.10 or later.

    python tools/capacity.py first.zip second.zip --full first.zip --notes notes.json --observations readings.json
    python -m unittest discover -s tools

All options are optional. Use one car and distinct non-overlapping exports. See MONITOR.md for full-charge markers, continuity criteria and local notes. Use a separate private observations JSON file with actual display readings aligned to the scan endpoints. Each annotated export must contain one session. For example:

    {"first.zip":{"soc":[100,87],"km":53.1},"second.zip":{"soc":[87,75]}}

The optional km value overrides integer odometer distance for range calculations. Never use cumulative dashboard distances for separate legs. Include all previous exports and annotations on each run. No persistent store or automatic upload is used.

The owner supplied 72.6 kWh gross and 68.3 kWh original usable. Their difference is nominal. Each session uses its upper median valid reported B061 health to scale original usable capacity linearly. Remaining energy uses displayed charge, or the calibrated estimate if absent. Range divides this by distance-weighted consumption across eligible discharge scans of at least 5 km up to that session. It excludes weather, route and reserve modelling. Treat all three as projections. Health history counts repeat readings and reports elapsed days and first-to-last change. It does not infer annual degradation.

The separate energy_based_estimate uses sampled net energy divided by observed display drop. It requires at least 50 percentage points of both raw and displayed discharge in a qualifying period, observed endpoints on every leg, positive drops and matching display boundaries. Estimated SOC is never substituted. This estimates usable energy over a wider span independently of B061, subject to display rounding, BMS behaviour, timing gaps and the assumption of proportional energy per displayed point. The inherited raw_span_kwh is on a different scale. Null means insufficient evidence. A negative inferred loss indicates a projection above nominal and warrants checking the data.

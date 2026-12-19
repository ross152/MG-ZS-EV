# MG ZS EV 2023 Long Range — offline v0.9

Run from the repository root with Python 3.10+ and the standard library.

    python tools/regen.py drive.zip --csv trace.csv
    python -m unittest discover -s tools

JSON summaries are per session. The optional CSV uses elapsed seconds and refuses to overwrite files. Keep scans and traces private. No live car access or profile update is required.

Positive battery power means discharge. Return power and cumulative energy include any pack inflow, including charging. Use driving-only logs for regeneration comparisons. The existing scan_energy integration excludes gaps over five seconds. Missing data can understate totals.

Signal context uses nearest samples within 0.5 seconds. At speeds of at least 5 km/h a positive B120 signal marks brake association. With zero brake, 015A separates zero and positive relative accelerator readings when available. Missing accelerator data stays unknown. State changes, low speed, missing brake/speed and gaps over 1.5 seconds go into transition_or_unknown. These buckets describe coincidence, never hydraulic braking or causation. Only unpadded single-frame 7EB replies are currently decoded for pedal and motor analysis.

Estimated shaft power uses B401 torque times B402 angular velocity within 0.25 seconds. The nearest-level experiment compares the 95th percentile of braking torque magnitude at 50–90 km/h, zero brake and more than 2 kW pack return against one reference trip per setting. It requires 30 qualifying samples and a provisional 15–95 Nm range. It assumes a single level throughout. These training trips cannot independently validate predictions. Use the driver's setting as ground truth.

The dashboard estimate is inherited from scan_energy and withheld outside the observed BMS range. Treat it as approximate even within range. No direct dashboard, KERS selector or hydraulic brake pressure PID is assumed.

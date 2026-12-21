# v0.9.3 offline journey grouping

Run python tools/journeys.py first.zip second.zip --notes notes.json with distinct Pelican exports from one car. The optional local JSON file maps the exact filename of the later export to a note about the preceding gap. Example:

    {"second.zip":"ac_trickle_approx_30min"}

Other choices are plugged, unplugged or ac_trickle_approx_Nmin with integer N. Duration is a user estimate. Keep notes and logs private. Scans are ordered by recorded time. One session is one scan. No dashboard counter reset is assumed. Overlapping exports are rejected.

Any BMS SOC rise across a gap splits periods, even if unplugged. No cause is assigned without evidence. Plug or charging signals exclude that session from period estimates. Gaps over five seconds require explicit unplugged confirmation to join. Missing SOC or a gap loss over 0.2 points also splits periods. Verify no unrecorded trips occurred before using unplugged. Short gaps cannot rule out unobserved events.

Trip estimates are retained even when excluded. A period requires net discharge, falling raw SOC, 95% coverage, no skipped segments and median sampling at most one second. Only sampled energy and within-session raw drops are summed. The optional raw_span_kwh extrapolation requires two or more qualifying scans totalling at least 50 raw percentage points. This assumes linear energy per raw point and cannot establish usable capacity or charger efficiency. No energy is imputed between recordings.

Run python -m unittest discover -s tools for regression tests.

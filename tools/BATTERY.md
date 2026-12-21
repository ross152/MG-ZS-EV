# v0.9.2 offline battery review

Run python tools/battery.py drive.zip from the repository root. Optionally append --dashboard 83 78 with the two actual display percentages only for a single discharge recording aligned to those readings. Run python -m unittest discover -s tools for regression tests. No Pelican changes are needed.

The score measures separation from the second nearest torque reference multiplied by the sample count capped at 100, with a maximum of 100. It is not a probability. It assumes a constant setting and inherits the v0.9.1 minimum sample and cadence rules.

Module summaries use 24 candidate 7ED block codes, the first two voltage words and the first two temperature bytes. Ranges span the recording. Individual cells cannot be located from these block statistics. B058 and B059 extrema must be within 250 ms and are used once. Load variation can still distort the spread.

Load response is the median negative voltage change divided by current change on discharge steps of at least 40 A within 0.2–1 s, with voltage/current skew up to 150 ms. Require ten steps and 80% positive slopes. This exploratory measure includes sensor timing, wiring and polarisation. Do not interpret it as a calibrated resistance test.

Energy per BMS point requires at least five points, dense aligned samples and no large gaps. Raw and display extrapolations require at least 50 points on the relevant scale. Display extrapolation also requires 99% coverage and no skipped segments. These are estimates assuming proportional energy per percentage point. Neither replaces a controlled usable-capacity test. Low-charge display comparisons retain the raw offset even when the existing model abstains. Missing accelerator position precludes confirmed lift-off classification.

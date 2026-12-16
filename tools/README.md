# MG ZS EV scan energy analyzer (v0.7.1)

A read-only offline tool for Pelican (formerly Sidecar) scan exports from the
2023 Australian MG ZS EV Long Range. It uses the validated BMS and odometer
encodings from the repository, not the inactive alternate EVCC readings.
No commands are sent to the vehicle. No third-party Python packages are needed.

## Run locally

Use Python 3.10 or later. From the repository root:

```sh
python tools/scan_energy.py "path/to/Zip archive.zip"
python tools/scan_energy.py "path/to/Zip archive.zip" --csv new-power.csv
python -m unittest discover -s tools -p 'test_scan_energy.py'
```

A raw `db.sqlite` with its accompanying WAL/SHM files is also supported.
Export the scan first; do not point at a database that is currently being
written. The script copies the SQLite files into an isolated temporary
directory before opening them. It analyses sessions individually and does
not expose the VIN, device identifier, or absolute timestamps. Do not commit
private recordings or CSV output to this public repository.

## Interpretation

- Voltage: `7E5 → 7ED / 22 B042`, raw ÷ 4 V.
- Current: `7E5 → 7ED / 22 B043`, raw ÷ 40 − 1000 A.
- Odometer: `760 → 768 / 22 B101`, 24-bit kilometres.
- Raw BMS SOC: `7E5 → 7ED / 22 B046`, raw ÷ 10%.
- Pack power (kW) = voltage × current ÷ 1000.
- Positive power represents discharge; negative represents energy entering
  the battery, provisionally confirmed by a charging scan. Negative power
  is not automatically regenerative braking (it may be external charging).
- Energy uses trapezoidal integration between paired samples and splits
  segments at zero crossings. It skips gaps above the specified limit and
  does not extrapolate missing beginning/end data.
- Pairing requires unused voltage and current samples within 0.5 seconds by
  default; matches are chronological and single-use. The JSON reports pairing
  count, timing, coverage, and skipped segments.
- The default maximum integration gap is **5 seconds**. For meaningful road
  estimates, aim for actual sampling intervals of 0.5–1 second. Sparse sampling
  can undercount or overcount energy even when coverage appears high.
- Net energy is pack-side, not AC wall energy. The returned/drawn fraction is
  not a braking-efficiency measurement.
- Net kWh/100 km is withheld when coverage is below 90%, the distance is zero,
  or the odometer window is missing, nonmonotonic, or inadequately aligned.
  The odometer has whole-kilometre resolution. Use this consumption estimate
  only for a driving-only scan, and never to infer accurate battery capacity.
- No automatic model/VIN check is performed. Use only on known compatible
  MG ZS EV recordings, and treat all results as estimates.

For historical debug exports that request readings every 30 seconds, the
default deliberately withholds energy totals. An explicit exploratory override
is available, but cannot recover short acceleration or braking events:

```sh
python tools/scan_energy.py "path/to/Zip archive.zip" --max-gap 35
```

## v0.7.0 vehicle-profile road test

The existing validated B042/B043 signal formats are unchanged, but they now
suggest `tractionBatteryVoltage` and `tractionBatteryCurrent` to Pelican.
The desired command interval remains 0.25 s. Pelican chooses the actual
polling schedule; this is not a guarantee of four samples per second.

1. Refresh/re-import the custom GitHub signalset in Pelican as usual,
   while parked.
2. Confirm HV battery voltage and current are visible and that the native
   metric connections use the 7E5 (not 781 or EVCC) readings.
3. While parked, prioritise voltage and current in a focused or turbo scan
   group if supported by the installed app. Include SOC, speed, odometer,
   and BMS status if possible. Broad debug polling can remain available for
   a separate diagnostic scan, but minimise it for the energy test if the
   app permits.
4. Record a normal 10–20 minute drive; do not interact with the phone while
   driving. Export the full ZIP after parking. Note start/end dashboard SOC,
   range, odometer/trip distance, mode, and regeneration level.
5. Run the analyzer; check actual interval, pair skew and skipped segments.
   Target median interval ≤1 s, pair skew ≤0.5 s, and ≥90% integrated coverage.
6. If possible, compare the dashboard trip consumption against the estimated
   pack consumption, allowing for measurement definitions and sampling.

Pelican supports native voltage/current metric bindings and several polling
priorities, but the OBDb synthetic formula format does not currently provide
multiplication or integration. The offline analyzer therefore leaves the
signalset compatible rather than inventing unsupported formula fields.
Native in-app power calculation has not yet been verified on this vehicle.

References:
- [Pelican connectables](https://pelican.clutch.engineering/handbook/obd/extended-pids/connectable)
- [Polling priorities](https://pelican.clutch.engineering/handbook/obd/polling-priorities)
- [Synthetic parameters](https://pelican.clutch.engineering/handbook/obd/extended-pids/synthetics)
- [OBDb schema](https://github.com/OBDb/.schemas/blob/main/signals.json)

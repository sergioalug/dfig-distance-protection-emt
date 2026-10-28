# Relay validation and instrumentation

This folder does not change the reference relay (`pipeline/reference_relay.py`, `pipeline/analyze_event_matrix.py`)
and does not run PowerFactory. It adds tests and a separate reprocessing of the existing records.

## What is tested

- DFT and loops of the original code with known impedances: 14 terminals and export rates of 64/128 samples per cycle.
- Residual compensation against an independent construction from sequence components.
- Direction, frequency deviation, insufficient polarization and invalid data.
- Continuous timer, reset, change between loops and PSB blocking.
- Original PSB with slow and fast crossings of known characteristics.

Run from this folder: `python -m unittest discover -v` (`test_integration.py` needs the pipeline folder; set its
`BASE` path).

## Compared policies

`legacy` keeps the original direction. `bounded` keeps the memory for three cycles and then uses the current voltage.
`instant` uses the current voltage. The last two require a polarizing voltage above 10 % of a pre-fault reference
and a current above the existing threshold; without a valid reference they block.

**The three cycles and the 10 % are diagnostic parameters, not recommended settings. These alternatives are not
presented as validated commercial relays.** There is no adaptive frequency tracking. Fault-loop selection still uses
the true label of the scenario: it does not represent an autonomous selector in service.

## Processing

`python reprocess.py --base <folder with analyze_event_matrix.py, reference_relay.py and the campaigns> --out <new folder>`

The destination must be new. It reads the BASE, RED_DEBIL and DESPLAZA campaigns, excludes profile PRUEBA and keeps
the last row per file. By default it evaluates the 14 relays; `--limit 2` gives a short check per network and
`--relays` selects terminals.

To split the computation, use four different destinations with `--shards 4 --shard 0` (and 1, 2, 3).
`merge_batches.py --out FINAL_DESTINATION BATCH0 BATCH1 BATCH2 BATCH3` checks configuration, code, fingerprints and
the absence of duplicated signals before creating the final set; an interrupted batch cannot be merged. The complete
run of 14 October 2026 (`reprocesado_integral_v1`) is the one used by the verification (gate G8).

Outputs: `elementos.csv.gz`, SHA-256 fingerprints of the inputs, a snapshot of the code and a configuration/version
manifest (`manifiesto.json`). There is no cache by date. A `complete` manifest is written only after finishing and
checking that the source code did not change.

Each row is one network, case, relay, window, zone and policy. Geometric inclusion, direction, PSB, dwell time,
expiry with a common or per-loop timer and reset causes are kept separate. Expiries are element outputs: they do not
imply breaker opening. The first global trip order is derived separately.

The sample convention reproduces the original: eight qualifying samples plus the nominal delay. At 1600 Hz Zone 3
requires 1608 consecutive samples; the expiry instant is the last sample of that sequence. Each window is evaluated
from zero: stress time is not carried into a later fault. This is an explicit definition for evaluating events, not a
statement about the physical reset of a real device.

`python summarize.py <reprocessing folder>` builds DFIG/SYNC_EQ pairs (including the subpopulation where both are
stable), results per zone, first orders and a comparison of dwell times with the historical CSV files. The
first-order comparison must take the window-boundary definition into account. The `legacy` dwell times must match
except for the historical rounding to milliseconds. `report.py`, `notebook_runner.py`, `diagnostic_figure.py` and
`finalize_delivery.py` write the summary report (`RESULTADOS.md`), the review notebook, the diagnostic figure and the
final manifest check.

## Open limits

Passing controlled tests is not a complete validation of the grid/DFIG model. The basic original PSB is kept, without
fault unblocking during swings. Filters, zones and current supervision are kept. The bounded-memory alternative can
lose direction in faults with a very depressed voltage: this is quantified, not hidden. Element expiry rates must not
be used as first-order rates, and not every difference from the original is an improvement.

# Reproducible EMT studies of distance protection with DFIG wind farms and power swings

Code that accompanies the conference paper *"A Methodology for Reproducible EMT Studies of Distance Protection with
DFIG Wind Farms and Power Swings"* (S. A. Uribe Gómez, C. A. Orozco Henao, J. M. Rey López, Universidad Industrial de
Santander). It implements the eight-stage methodology of the paper on an adapted IEEE nine-bus system with a
100 × 2 MW DFIG wind farm in DIgSILENT PowerFactory 2021 SP2 (EMT, 50 Hz), fitted against the public dataset of
Bera *et al.* [1], [2].

The repository contains **code and documentation only**. The PowerFactory project, the reference dataset and the
generated records (4711 base cases, 2295 network-variant cases, 148 119 labelled relay windows) are not stored here;
see [Data](#data).

## Contents

```
pipeline/            PowerFactory and analysis scripts of stages 2-7 (flat folder, run side by side)
reference_dataset/   exploration, labelling and consolidation of the reference dataset of Bera et al.
relay_validation/    instrumented reprocessing of the reference relay and its unit tests (stage 7-8)
verification/        computational verification of the published records (stage 8): gates G1-G11
docs/                methodology, data dictionary and known limitations
provenance/          map between the original (Spanish) files and this English version
tools/               English index builder for the dataset and translation checker
```

## Methodology stages and code

| Stage (paper, Fig. 1) | Check | Code |
|---|---|---|
| 1 Study specification | question coverage | [`docs/methodology.md`](docs/methodology.md); families F1-F9 in `pipeline/generate_event_matrix.py` |
| 2 Model, sources, operating points | data, flat start | `pipeline/inventory_ninebus_emt.py`, `adapt_ninebus_50hz.py`, `set_line_lengths_z0.py`, `validate_wind_farm.py`, `validate_emt_setup.py`, `fit_farm_power.py`, `grid_scenario.py`, `compare_faults_with_reference.py`, `fit_crowbar_rule.py`, `apply_fitted_parameters.py`; reference data in `reference_dataset/` |
| 3 Scenario design | coverage, ranges | `pipeline/generate_event_matrix.py` (base campaign), `generate_network_variants.py` (weak grid, displaced G1), `generate_reference_pilot.py` (316 reference cases) |
| 4 Execution, state control | event applied | generators above: prescribed initial state, event read-back, restoration, resumable runs |
| 5 Signal acquisition | export vs. direct read | generators above: fast ComRes export checked against `GetValue` |
| 6 Reference labelling | phases, zone | case indices written by the generators; phases and geometric zone in `pipeline/analyze_event_matrix.py` |
| 7 Reference relay | loop, terminal | `pipeline/reference_relay.py` (filter, DFT, loops, quadrilateral zones), `pipeline/analyze_event_matrix.py` (14 relays, timers, PSB), `relay_validation/` |
| 8 Consistency, reproducibility | recomputation | `pipeline/compare_pilot_with_reference.py` (agreement with the reference dataset), `verification/` (gates G1-G11), `relay_validation/` (reprocessing and tests) |

The order in which the scripts were run, with their inputs and outputs, is given in
[`docs/methodology.md`](docs/methodology.md).

## Requirements

| Header mark | How to run | Notes |
|---|---|---|
| `py -3.9` | `py -3.9 script.py` with the **PowerFactory interface closed** | uses the `powerfactory` module of the PowerFactory 2021 SP2 installation (DIgSILENT Python 3.9); it cannot be installed with pip |
| plain Python | `python script.py` (Python ≥ 3.10) | `pip install -r requirements.txt` |

`pipeline/` is flat on purpose: several scripts load the definitions section of another script from the same folder
(`analyze_event_matrix.py` takes the filter, loops and zones of `reference_relay.py`; the verification and the
reprocessing load `analyze_event_matrix.py`; the validation runs load `generate_event_matrix.py`). In the original
setup these files live in the PowerFactory Python folder
(`D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\`) and write their outputs in subfolders next to
them. Paths that must be adapted on another computer: `PF_DIR` (PowerFactory installation), `PROYECTO`
("Nine-bus System"), the reference-dataset folder (`D:\Dataset\...`) and `--base` of the reprocessing.

Scripts that write to the PowerFactory project follow one convention: `DRY_RUN = True` only reads and shows the plan;
with `DRY_RUN = False` they first save a backup JSON and `RESTAURAR = True` restores it.

## Data

Not in this repository (location of the public release to be defined):

| Item | Original location |
|---|---|
| Reference dataset of Bera *et al.* [2] | IEEE DataPort, doi [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47) |
| Consolidated reference dataset (`etiquetas.csv`, `senales_*.npy`) | output of `reference_dataset/consolidate_reference_dataset.ipynb` |
| Fitted PowerFactory project "Nine-bus System" | PowerFactory database |
| Records: `campaign_base/` (`matriz_z3_ninebus/`), `campaign_networks/`, `reference_pilot/` and analysis outputs `relay_results_*` (`rx_*`) | next to the scripts |

**Language of the data.** In v1.1, all data labels, folder names, files, columns and values are standardized to English (for example `case_index.csv`, `family = F1_FAULT`, `source_variant = NO_FARM`). The module `pipeline/labels.py` seamlessly supports legacy Spanish names as read aliases. [`docs/data_dictionary.md`](docs/data_dictionary.md) documents every canonical English name and its corresponding legacy alias. Waveform files (`.csv.gz`) are preserved without modification (`t_cycles` and `t_ciclos` are accepted interchangeably).

## Limitations

The scope of the records and of the reference relay is stated in
[`docs/known_limitations.md`](docs/known_limitations.md): the crowbar rule is a fitted assumption, the fault inception
instant is fixed per operating point, the reference relay selects fault loops from the event label, and the
directional element uses a pre-fault memory voltage.

## Translation

The code was written and run in Spanish and translated for this release: comments, docstrings, messages and file
names only. The syntax trees of the original and English files are identical once string constants are blanked;
`tools/check_translation.py` verifies this against the original files, which are kept in the branch
`archive/es-2026-10`. Two deliberate code changes, both needed to run the verification with the English file names,
are recorded in [`provenance/README.md`](provenance/README.md).

## License

To be defined.

## References

[1] P. K. Bera, V. Kumar, S. R. Pani, and O. P. Malik, "Autoregressive coefficients based intelligent protection of
transmission lines connected to Type-3 wind farms," *IEEE Trans. Power Del.*, vol. 39, no. 1, pp. 71-82, Feb. 2024.

[2] P. K. Bera *et al.*, "Transients in transmission lines connected with DFIG based wind farms," IEEE DataPort, 2023,
doi: 10.21227/a8wa-zw47.

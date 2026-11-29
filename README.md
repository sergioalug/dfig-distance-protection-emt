# Reproducible EMT studies of distance protection with DFIG wind farms and power swings

Code that accompanies the conference paper *"A Methodology for Reproducible EMT Studies of Distance Protection with
DFIG Wind Farms and Power Swings"* (S. A. Uribe Gómez, C. Orozco-Henao, J. M. Rey, School of Electrical,
Electronic and Telecommunications Engineering, Universidad Industrial de Santander, Colombia), part of the MSc project
*Distance protection strategy for power transmission lines based on data analytics*.

The repository contains the code, the documentation and the PowerFactory project of the test system
([`model/`](model/)). The generated records are published on Zenodo,
doi [10.5281/zenodo.23867933](https://doi.org/10.5281/zenodo.23867933); see [Data](#data). The records comprise
4711 base cases, 2295 network-variant cases and 148 119 labelled relay windows.

## Motivation

Distance relays near doubly fed induction generator (DFIG) wind farms see fault currents shaped by converters and
crowbars:
- the current is limited;
- during crowbar operation it carries the rotor-speed frequency $(1-s)f_0$;
- the source impedance varies with control and slip [3], [4].

They also face two network effects:
- remote infeed shortens the Zone-3 reach [5], [6];
- load, voltage depression and power swings can bring the apparent impedance into Zone 3 without a fault [7]-[9].

DFIG integration also changes the swing modes that power-swing blocking (PSB) must recognise [10].

New conventional and data-driven protection strategies for this setting are usually tested on the authors' own
simulations, and the papers rarely state how the scenarios were chosen or verified. Labelled event data are a main
barrier for the data-driven ones [11]. This work addresses that gap. It does not propose a new protection function.
It provides a way to build, label and verify EMT event records so that conventional and data-driven distance
protection can be assessed on comparable, traceable data.

## What the paper contributes

1. **A simulator-independent methodology of eight verified stages.** It links each protection question to operating
   points, event families, terminal measurements and reference labels. Each stage is closed by a consistency check, and
   a failed check returns the study to that stage.
2. **A reference EMT implementation** in DIgSILENT PowerFactory 2021 SP2 (EMT, 50 Hz) on an adapted nine-bus system
   [12]:
   - a 100 × 2 MW DFIG farm and a synchronous equivalent connected at the same bus with the same P and Q;
   - two network variants;
   - 4711 base cases in nine event families;
   - 14 emulated relays.
3. **Evidence that the records reproduce the source-dependent phenomena reported in the literature.** Ten of eleven
   checks agree. Among them: a limited DFIG fault current with a rotor-speed component, a larger infeed factor that
   reduces Zone-3 coverage, and source-specific impedance trajectories during loss of synchronism.

### Six study requirements (paper, Section II)

1. Compare sources at the same dispatch.
2. Cover both slip signs and both crowbar states.
3. Derive the events from each protection question.
4. Store time-domain signals at every terminal under study.
5. Keep reference labels independent of relay outputs.
6. Verify every stage.

## Methodology stages and code

| Stage (paper, Fig. 1) | Check | Code |
|---|---|---|
| 1 Study specification | question coverage | [`docs/methodology.md`](docs/methodology.md); families F1-F9 in `pipeline/generate_event_matrix.py` |
| 2 Model, sources, operating points | data, flat start | `pipeline/inventory_ninebus_emt.py`, `adapt_ninebus_50hz.py`, `set_line_lengths_z0.py`, `validate_wind_farm.py`, `validate_emt_setup.py`, `fit_farm_power.py`, `grid_scenario.py`, `compare_faults_with_reference.py`, `fit_crowbar_rule.py`, `apply_fitted_parameters.py` |
| 3 Scenario design | coverage, ranges | `pipeline/generate_event_matrix.py` (base campaign), `generate_network_variants.py` (weak grid, displaced G1), `generate_reference_pilot.py` (316 cases matched to the published reference) |
| 4 Execution, state control | event applied | generators above: prescribed initial state, event read-back, restoration, resumable runs |
| 5 Signal acquisition | export vs. direct read | generators above: fast ComRes export checked against `GetValue` |
| 6 Reference labelling | phases, zone | case indices written by the generators; phases, geometric impedance and zone in `pipeline/analyze_event_matrix.py` |
| 7 Reference relay | loop, terminal | `pipeline/reference_relay.py` (filter, DFT, loops, quadrilateral zones), `pipeline/analyze_event_matrix.py` (14 relays, directional element, timers, PSB), `relay_validation/` |
| 8 Consistency, reproducibility | recomputation | `pipeline/compare_pilot_with_reference.py`, `verification/` (gates G1-G11), `relay_validation/` (reprocessing and tests) |

The order in which the scripts were run, with their inputs and outputs, is given in
[`docs/methodology.md`](docs/methodology.md).

## Study design

### Test system

The test system is the PowerFactory nine-bus example [12] with the bus numbering of [1].
- **Wind farm:** a 100 × 2 MW DFIG farm reaches Bus 9 through the 100 km, 230 kV line 2'-9.
- **Line 4-9:** has a series capacitor with a metal-oxide varistor.
- **Relays:** emulated at both ends of the seven network lines. DR2'9 is the farm-terminal relay.
- **Model parameters:** parameters not given in the literature were fitted one at a time to the public dataset of
  Bera *et al.* [1], [2].
- **Crowbar rule (fitted assumption):** the crowbar acts for 70 ms in supersynchronous operation and does not fire in
  subsynchronous operation. It is declared as an assumption because the published converter controls are unknown [13].

### Scenario factors

| Factor | Levels | Purpose |
|---|---|---|
| Source | DFIG; synchronous equivalent (same P, Q); no farm | comparison |
| Operating point | 8, 9, 11 m/s (s = +0.15, -0.11, -0.20) | slip, crowbar |
| Grid | strong; weak (G2 out, SCR 2.35 at Bus 2'); G1 reduced | stability, infeed |
| Fault location | reverse; 10-90 % of 2'-9; beyond Bus 9 | zone limits |
| Fault type, R_f | 10 types; 0.01, 1, 10, 50 Ω | loop, weak source |
| Duration | 0.12 s; 1.2 s (> Zone-3 delay) | reach vs. backup |
| Clearing | 3-18 cycles; fault removed or line opened | swing severity |
| Stress, outages | load to 150-200 %; Q to 2-4×; G3 or line trips | security |
| Switching | +20/40 % load at 0° and 90° | non-fault transient |

### Event families

Each family answers one protection question. The column n counts the seven contexts: DFIG and synchronous equivalent
at three wind speeds, plus no farm.

| ID | Protection question | Design | n |
|---|---|---|---:|
| F1 | Reach, direction | 13 locations × 10 types × 3 R_f; 6-cycle faults | 2730 |
| F2 | Backup under infeed | 1.2 s faults beyond Bus 9; 4 types, 3 R_f | 672 |
| F3 | Security in swings | 3F on 4-5, 6-7; 3-18 cycles; fault removed or line opened | 336 |
| F4 | Fault during swing | 0.12 s fault 0.5 or 1.0 s after a swing starts | 672 |
| F5 | Load stress | steps to 150 %, ramp, 5-6 out | 42 |
| F6 | Voltage stress | reactive load to 2-4× | 28 |
| F7 | Backup under stress | sustained fault during F5/F6 stress | 112 |
| F8 | Generation/line loss | trip of G3; outage of 5-6, 6-7, 7-8 | 35 |
| F9 | Switching | +20/40 % load at 0° and 90° | 84 |
| | | 673 definitions × 7 contexts | **4711** |

The network variants add 2295 cases: 1275 for the weak grid and 1020 for displaced G1.

**Records.** They store bus voltages, currents at both ends of the seven lines, and machine and converter states, at
64-128 samples per cycle.

**Reference labels.** They are taken from the simulated event (class, location, phases), independently of any relay
output. The geometric impedance gives the reference reach.

### Reference relay

The reference relay is a transparent baseline, not a validated commercial relay. Its filter and phasor estimation
follow [1]:
- fifth-order Butterworth filter at 400 Hz;
- one-cycle DFT with N = 32;
- six loop impedances with zero-sequence compensation.

Zones and timers:
- quadrilateral zones with ρ1 = 0.8|Z1L|, ρ2 = 1.2|Z1L| and ρ3 = |Z1L| + 1.2|ZA|max [14], [5];
- 0.3 s and 1.0 s timers for Zones 2 and 3.

Supervision:
- a directional element polarised with the pre-fault memory voltage [14];
- a concentric PSB with blinders at 1.1 and 1.43 times the Zone-3 reach, which blocks when the crossing takes more
  than three cycles [9], [10].

## Main results (paper, Section V)

| Check | Result |
|---|---|
| Agreement with the published reference [2], 316 matched pairs | correlations 0.989 (peak/pre-fault current), 0.985 (\|I1\|), 0.972 (\|I2\|). The dataset also informed the fitting, so this is agreement with the calibration reference, not independent validation |
| Measurement chain, grid-fed terminals without infeed | 420 bolted faults within 0.43 % of mZ_L |
| Source-dependent fault current (3F at 50 % of 2'-9, about 194 MW) | positive-sequence peak 2.03 pu with the DFIG against 3.10 pu with the synchronous equivalent. The DFIG current decays during crowbar operation |
| Loss of synchronism (weak grid, fault at 80 % of 4-5, line opened after 15 cycles) | regular loops with the synchronous equivalent; locus of changing shape and size with the DFIG |
| Remote backup under infeed (BC faults on 8-9, 11 m/s) | the infeed law holds within 2.4 % over 72 bolted faults. \|K_c\| is larger with the DFIG in 34 of 36 matched faults, and Zone 3 covers 85 % of line 8-9 with the synchronous equivalent against 74 % with the DFIG |
| Consistency with reported phenomena | 10 of 11 checks agree. The faster DFIG swing mode [10] is inconclusive with 2 s records |

## Verification of the records (stage 8)

[`verification/`](verification/README.md) runs eleven pre-registered gates on the full dataset. Thresholds are fixed
before the run and are never relaxed after seeing the data.

The gates cover:
- **G1:** integrity;
- **G2:** coverage;
- **G3:** waveform sanity;
- **G4:** analytical response of the measurement chain;
- **G5:** convergence with respect to the EMT step;
- **G6:** pair equivalence;
- **G7:** contrast with the reference dataset;
- **G8:** reproducibility;
- **G9:** independent review;
- **G10:** physical consistency of events and measurement;
- **G11:** event re-simulation.

Results of the v1.1.1 run (28 Oct 2026):

| Gate | State | Cases outside criterion | Disposition |
|---|---|---|---|
| G1 integrity, G2 coverage, G6 pairs, G8 reproducibility | PASSED | — | — |
| G11 event re-simulation | PASSED | 0 of 129 | — |
| G7 published reference | INFORMATIVE | — | — |
| G3 waveform sanity | FAILED | 60 of 7006 | Data defect: no-farm cases with the fault on the farm side (loc1/loc2) have no fault current. To be excluded or relabelled |
| G4 measurement chain | FAILED | 21 of 1304 | Method limitation. 16 cases are at DR2'9 during crowbar operation: the 50 Hz DFT meets the rotor-speed current, up to 49 %. 5 cases are synchronous-equivalent frequency drift in 1.2 s faults, up to 5.9 % |
| G5 EMT step convergence | FAILED | 19 of 19 evaluated | Model sensitivity. The farm-line relays with the DFIG are not converged to 1 % in apparent impedance; zone decisions and pickup do not change with the step. The synchronous equivalent converges |
| G10 location | FAILED | 23 of 7378 | Estimator limitation (two-ended method). Errors of 3-7.1 % in faults during swings with off-nominal frequency and in high-R_f faults where line shunt is neglected |
| G9 independent review | PENDING | — | — |

A failed gate means that at least one case is outside the pre-registered criterion. It does not mean the dataset is
unusable. Each gate writes the affected cases to its evidence CSV, and the causes are summarised in
[`docs/known_limitations.md`](docs/known_limitations.md).

## Repository contents

```
pipeline/            PowerFactory and analysis scripts of stages 2-7 (flat folder, run side by side)
reference_dataset/   exploration, labelling and consolidation of the reference dataset of Bera et al.
relay_validation/    instrumented reprocessing of the reference relay and its unit tests (stages 7-8)
verification/        computational verification of the records (stage 8): gates G1-G11
docs/                methodology, data dictionary and known limitations
model/               PowerFactory 2021 SP2 project "Nine-bus System" used to generate the records
provenance/          map between the original (Spanish) files and this English version
tools/               dataset index builder, label migration and translation checker
```

## Requirements

| Header mark | How to run | Notes |
|---|---|---|
| `py -3.9` | `py -3.9 script.py` with the **PowerFactory interface closed** | uses the `powerfactory` module of the PowerFactory 2021 SP2 installation (DIgSILENT Python 3.9); it cannot be installed with pip |
| plain Python | `python script.py` (Python ≥ 3.10) | `pip install -r requirements.txt` |

**Why `pipeline/` is flat.** Several scripts load the definitions section of another script from the same folder:
- `analyze_event_matrix.py` takes the filter, loops and zones of `reference_relay.py`;
- the verification and the reprocessing load `analyze_event_matrix.py`;
- the validation runs load `generate_event_matrix.py`.

In the original setup these files live in the PowerFactory Python folder and write their outputs in subfolders next to
them.

**Paths to adapt on another computer:**
- `PF_DIR` (PowerFactory installation);
- `PROYECTO` ("Nine-bus System");
- the dataset folder;
- `--base` of the reprocessing.

**Scripts that write to the PowerFactory project:**
- `DRY_RUN = True` only reads and shows the plan;
- `DRY_RUN = False` first saves a backup JSON;
- `RESTAURAR = True` restores that backup.

## Data

The records are published on Zenodo with a ReadMe that documents their organization and format. The other items are
listed for reproduction.

| Item | Location |
|---|---|
| Published reference dataset of Bera *et al.* [2] | IEEE DataPort, doi [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47) |
| Consolidated reference dataset | output of `reference_dataset/consolidate_reference_dataset.ipynb` |
| Fitted PowerFactory project "Nine-bus System" | [`model/Nine-bus System.pfd`](model/) (PowerFactory 2021 SP2 export) |
| Records `campaign_base/`, `campaign_networks/`, `reference_pilot/` | Zenodo, doi [10.5281/zenodo.23867933](https://doi.org/10.5281/zenodo.23867933) |
| Analysis outputs `relay_results_*` | written next to the scripts |

**Language of the data.** Since v1.1, all data labels, folder names, files, columns and values are in English, for
example `case_index.csv`, `family = F1_FAULT` and `source_variant = NO_FARM`.
- `pipeline/labels.py` still reads the legacy Spanish names as aliases.
- [`docs/data_dictionary.md`](docs/data_dictionary.md) lists every canonical name and its legacy alias.
- Waveform files are unchanged from the 14 Oct 2026 manifest. Their SHA-256 is checked by gate G1.

## Limitations

The full statement is in [`docs/known_limitations.md`](docs/known_limitations.md).

- **The crowbar rule is a fitted assumption.**
- **The fault inception instant is fixed per operating point.**
- **The reference relay selects fault loops and windows from the event label.** An autonomous strategy must also detect
  event onset and phases before an end-to-end comparison.
- **The directional element uses a pre-fault memory voltage.** In 1.2 s faults the synchronous-equivalent voltage
  drifts by up to 160° from that memory. For that reason, Zone-3 coverage is assessed from the apparent impedance and
  not from operating times.
- **The farm-line measurement with the DFIG is sensitive to the EMT step** (gate G5).
- **The records are 2 s long.** This is too short to resolve slow swing modes.

## Translation and versions

The code was written and run in Spanish and translated for this release. Only comments, docstrings, messages and file
names were translated: the syntax trees of the original and English files are identical once string constants are
blanked.
- `tools/check_translation.py` verifies this against the original files.
- The original files are kept in the branch `archive/es-2026-10`.
- The deliberate code changes are recorded in [`provenance/README.md`](provenance/README.md).

| Tag | Content |
|---|---|
| `v1.0` | English code, Spanish data labels |
| `v1.1` | data labels standardised to English with read aliases. Superseded by v1.1.1 |
| `v1.1.1` | fixes to the verification after the relabelling (G7, G8, G10, G11). Outputs identical to v1.0 |
| `v1.1.2` | adds the PowerFactory project, license, citation metadata and the link to the published records. Code unchanged |

## License

The code and the PowerFactory project are released under the MIT License (see [`LICENSE`](LICENSE)). The records on
Zenodo are released under CC BY 4.0.

## How to cite

Until the conference paper is published, cite the records:

S. A. Uribe Gómez, C. Orozco-Henao, and J. M. Rey, "Paired DFIG and synchronous-generator EMT records for distance
protection studies in an IEEE nine-bus system," version 1.1, Zenodo, 2026, doi:
[10.5281/zenodo.23867933](https://doi.org/10.5281/zenodo.23867933).

The citation of this code is in [`CITATION.cff`](CITATION.cff) (GitHub shows it under "Cite this repository").

## References

[1] P. K. Bera, V. Kumar, S. R. Pani, and O. P. Malik, "Autoregressive coefficients based intelligent protection of
transmission lines connected to Type-3 wind farms," *IEEE Trans. Power Del.*, vol. 39, no. 1, pp. 71-82, 2024.

[2] P. K. Bera *et al.*, "Transients in transmission lines connected with DFIG based wind farms," IEEE DataPort, 2023,
doi: 10.21227/a8wa-zw47.

[3] Z. Yang, H. Wang, W. Liao, C. L. Bak, and Z. Chen, "Protection challenges and solutions for AC systems with
renewable energy sources: A review," *Prot. Control Mod. Power Syst.*, vol. 10, no. 1, pp. 18-39, 2025.

[4] Z. Yang, K. Jia, Y. Fang, Z. Zhu, B. Yang, and T. Bi, "High-frequency fault component-based distance protection for
large renewable power plants," *IEEE Trans. Power Electron.*, vol. 35, no. 10, pp. 10352-10362, 2020.

[5] S. H. Horowitz and A. G. Phadke, "Third zone revisited," *IEEE Trans. Power Del.*, vol. 21, no. 1, pp. 23-29, 2006.

[6] K. M. Silva, J. S. G. Pena, H. D. M. Braz, and M. Kezunovic, "An algorithm to mitigate the infeed effect on
overreaching distance zones settings," *IEEE Trans. Power Del.*, vol. 37, no. 4, pp. 3345-3356, 2022.

[7] B. Sahoo, S. R. Samantaray, and B. R. Bhalja, "An effective Zone-3 supervision of distance relay for enhancing wide
area back-up protection of transmission system," *IEEE Trans. Power Del.*, vol. 36, no. 5, pp. 3204-3213, 2021.

[8] K. Venkatanagaraju, M. Biswal, and O. P. Malik, "Adaptive third-zone distance protection scheme for power system
critical conditions," *IEEE Trans. Power Del.*, vol. 36, no. 3, pp. 1401-1410, 2021.

[9] B. Taheri, S. A. Hosseini, and S. Salehimehr, "An overview of power swing detection methods in distance relays and
the factors involved," *IET Gener. Transm. Distrib.*, vol. 17, no. 4, pp. 743-761, 2023.

[10] S. Bahari, H. Seyedi, and K. Zare, "Improving power swing detection in the presence of doubly-fed induction
generator wind farms based on setting adaptation," *Electr. Power Syst. Res.*, vol. 224, p. 109722, 2023.

[11] G. Porawagamage, K. Dharmapala, J. S. Chaves, D. Villegas, and A. Rajapakse, "A review of machine learning
applications in power system protection and emergency control," *Front. Smart Grids*, vol. 3, p. 1371153, 2024.

[12] P. M. Anderson and A. A. Fouad, *Power System Control and Stability*, 2nd ed. IEEE Press/Wiley, 2003.

[13] J. B. Ekanayake, L. Holdsworth, X. Wu, and N. Jenkins, "Dynamic modeling of doubly fed induction generator wind
turbines," *IEEE Trans. Power Syst.*, vol. 18, no. 2, pp. 803-809, 2003.

[14] B. Kasztenny and D. Finney, "Fundamentals of distance protection," in *Proc. 61st Annu. Conf. Protective Relay
Engineers*, 2008, pp. 1-34.

# Reproducible EMT studies of distance protection with DFIG wind farms and power swings

Code that accompanies the conference paper *"A Methodology for Reproducible EMT Studies of Distance Protection with
DFIG Wind Farms and Power Swings"* (S. A. Uribe Gómez, C. Orozco-Henao, J. M. Rey, Department of Electrical, Electronic, and Telecommunications
Engineering, Universidad Industrial de Santander, Bucaramanga, Colombia), part of the MSc project
*Distance protection strategy for power transmission lines based on data analytics*.

The repository contains the code, the documentation and the PowerFactory project of the test system
([`model/`](model/)). The generated records are published on Zenodo,
doi [10.5281/zenodo.23867933](https://doi.org/10.5281/zenodo.23867933), with a ReadMe that documents their
organization and format; see [Data](#data). The records comprise the 4711 scenarios of the strong grid and the 2295 of
the two network variants.

## Motivation

Distance relays near doubly fed induction generator (DFIG) wind farms see fault currents shaped by converters and
crowbars:
- the current is limited in magnitude, may deviate from the nominal frequency, and has a phase angle set by the
  converter control [1];
- during crowbar operation it carries a decaying component at the rotor-speed frequency $(1-s)f_0$ [2];
- the fault response depends on the machine and on the crowbar [2], [3].

They also face two network effects:
- remote infeed shortens the effective reach of Zone 3 [4], [5];
- heavy load, voltage depression and power swings can move the apparent impedance into Zone 3 without a fault
  [6], [7], [8].

DFIG integration also changes the dynamics of power swings that power-swing blocking (PSB) must recognize [9].

Both conventional and data-driven strategies have been proposed [10], [11], but data-driven approaches
are limited by the scarcity of labeled event data [12], and most proposals are tested on the authors'
own simulations without reporting how the scenarios were selected or verified [3], [11]. Public
data are also limited: the dataset of Bera *et al.* [10], [13] contains currents at a single measurement
point, includes no power swings, and does not describe the converter controls [14].

## What the paper contributes

1. **An eight-stage methodology** for generating comparable event records, together with reference labels, for
   distance-protection studies in systems with wind generation. Each stage is closed by a consistency check, and a
   failed check returns the study to the relevant stage. Only model construction and signal export depend on the
   simulator; the remaining stages are independent of the EMT tool.
2. **A reference EMT implementation with 4711 scenarios** in which each event is simulated both with a DFIG farm and
   with a synchronous generator of equal dispatch, in DIgSILENT PowerFactory 2021 SP2 on an adapted nine-bus system
   [15], based on [10].

The records reproduce eleven protection phenomena reported in the literature; for example, the lower DFIG fault
current reduces Zone-3 backup coverage, and Zone 1 misses resistive faults at the farm terminal.

### Six study requirements (paper, Section II)

1. Compare the DFIG with a synchronous generator connected at the same bus and with the same dispatch [9].
2. Cover both sub- and supersynchronous operation (both slip signs) and both crowbar states [2], [10].
3. Select the events according to the protection question under study [4], [8].
4. Store time-domain signals at the relay terminals, rather than only phasors or relay decisions [10].
5. Define reference labels independently of relay outputs [12].
6. Verify the output of every stage of the process.

## Methodology stages and code

| Stage (paper, Fig. 1) | Check | Code |
|---|---|---|
| 1 Study specification | coverage check | [`docs/methodology.md`](docs/methodology.md); families F1-F9 in `pipeline/generate_event_matrix.py` |
| 2 Model, source variants, operating points | data, flat start | `pipeline/inventory_ninebus_emt.py`, `adapt_ninebus_50hz.py`, `set_line_lengths_z0.py`, `validate_wind_farm.py`, `validate_emt_setup.py`, `fit_farm_power.py`, `grid_scenario.py`, `compare_faults_with_reference.py`, `fit_crowbar_rule.py`, `apply_fitted_parameters.py` |
| 3 Scenario design | coverage, ranges | `pipeline/generate_event_matrix.py` (strong grid), `generate_network_variants.py` (weak grid, G1 reduced), `generate_reference_pilot.py` (316 cases matched to the published reference; the paper uses the 236 at 8, 9 and 11 m/s) |
| 4 Execution and state control | event applied | generators above: prescribed initial state, event read-back, restoration, resumable runs |
| 5 Signal acquisition and organization | export vs. direct | generators above: fast ComRes export checked against `GetValue` |
| 6 Reference labeling | phases | case indices written by the generators; phases, geometric impedance and zone in `pipeline/analyze_event_matrix.py` |
| 7 Reference relay emulation | loop, terminal | `pipeline/reference_relay.py` (filter, DFT, loops, quadrilateral zones), `pipeline/analyze_event_matrix.py` (14 relays, directional element, timers, PSB), `relay_validation/` |
| 8 Consistency and reproducibility | recomputation | `pipeline/compare_pilot_with_reference.py`, `verification/` (gates G1-G11), `relay_validation/` (reprocessing and tests) |

The order in which the scripts were run, with their inputs and outputs, is given in
[`docs/methodology.md`](docs/methodology.md).

## Reference implementation (paper, Section IV)

### Test system

The simulation model is based on the system of [10], built on the PowerFactory nine-bus example [15].
The DFIG template runs at 50 Hz and the reference at 60 Hz; because network impedances are kept in ohms, the relays see
the same impedances, and times are compared in cycles. A 100 × 2 MW DFIG farm reaches Bus 9 through the 100 km, 230 kV
line 2'-9, protected at the farm end by relay DR2'9 fed by the current transformer CT_w [10]. Line 4-9 includes a
series capacitor with a metal-oxide varistor (MOV). Missing data were fitted to the published dataset one parameter at
a time. In the model, the three wind speeds give slips of +0.15, -0.11 and -0.20, while the reference reports +0.2, ≈0
and -0.2 [10]. The crowbar acts for 70 ms in supersynchronous operation only; since the controls of the
reference are unpublished [14], both the slips and this rule are declared assumptions.

EMT model (paper, Table I): values from [10] and values fitted to the published dataset [13].

| Element | Value (source) |
|---|---|
| Base system | IEEE nine-bus [15], based on [10] |
| Frequency | 50 Hz; impedances (Ω) of the 60-Hz reference |
| Line 2'-9 | Z1 = 0.96 + j31.18 Ω, Z0 = 33.6 + j112.9 Ω [10] |
| Grid behind Bus 9 | G2 = 5 × 120 MVA; SCR 13.3 (12.9 in [10]) |
| Farm power | 54/116/194 MW at 8/9/11 m/s; step 78.125 µs |
| Farm transformer | Dyn11, uk = uk0 = 3 % (fitted on reverse faults) |
| Zero-sequence path | equivalent uk0 of T2 = 156 % (fitted on \|I0\|) |
| Series capacitor | XC = 42.6 Ω (50 %); MOV at 2.3 pu |
| Crowbar | 70 ms in supersynchronous operation; raised threshold in subsynchronous operation (fitted) |
| Weak-grid variant | G2 out; SCR 3.14 at Bus 9, 2.35 at Bus 2' (2.4 in [10]) |

### Event families (paper, Table II)

Contexts: DFIG farm, synchronous generator with the same P and Q, or no farm (network reference); 8, 9, 11 m/s
(s = +0.15, -0.11, -0.20 in the model) [9], [10].

| Family | Protection question | Event | Factors varied in each context | Per context | n |
|---|---|---|---|---:|---:|
| F1 | Zone-1/2 reach and direction | 6-cycle fault (before the Zone-2 timer expires) | 13 locations × 10 types × 3 R_f (0.01, 1, 10 Ω) | 390 | 2730 |
| F2 | Zone-3 backup under infeed | 1.2-s fault (longer than Zone-3 delays) | 8 locations × 4 types × 3 R_f (0.01, 10, 50 Ω) | 96 | 672 |
| F3 | Security in stable and unstable swings | 3F fault, removed or line opened | 4 locations × 6 clearing times (3-18 cycles) × 2 modes | 48 | 336 |
| F4 | Fault detection during a swing | 0.12-s fault 0.5 or 1 s into an F3 swing | 2 swings × 2 delays × 4 locations × 3 types × 2 R_f | 96 | 672 |
| F5 | Load-stress security | Load step or ramp | 120-150 %; 150, 200 % with 5-6 out | 6 | 42 |
| F6 | Voltage-stress security | Reactive load in 6 steps | Q × 2, 3, 4; × 3 with 5-6 out | 4 | 28 |
| F7 | Zone-3 backup, stressed grid | 1.2-s fault under F5 or F6 stress | 2 stresses × 2 locations × 2 types × 2 R_f | 16 | 112 |
| F8 | Generation or line loss | Trip or outage | G3 at 100, 135 % load; 5-6, 6-7, 7-8 | 5 | 35 |
| F9 | Switching transients | Load switching | 3 loads × 2 sizes (+20, +40 %) × 2 angles (0, 90°) | 12 | 84 |
| | Strong grid: all families in the 7 contexts | | | 673 | **4711** |
| | Weak grid (G2 out): F2-F6 and F8 with DFIG and synchronous generator at 9, 11 m/s, and no farm (5 contexts) | | | 255 | 1275 |
| | G1 reduced by the farm power: F2-F6 and F8 with DFIG and synchronous generator at 9, 11 m/s (4 contexts) | | | 255 | 1020 |

The references of each family are given in Table II of the paper.

**Records and reference labels.** Each case starts from its prescribed operating state, and the applied event is
verified in the measured signals before the case is accepted. Voltages, currents, and machine and converter states are
stored at every terminal under study on a common time base. The reference labels (event class, location, and faulted
phases) are taken from the event definition rather than from any relay output. The reference zone is defined by the
geometric impedance between the relay and the fault, measured along the faulted path [16]. Loss of
synchronism is screened from the rotor-angle separation of the machines [15].

### Reference relay

Fourteen relays are emulated, one at each end of the seven lines. Relay Rx-y is at Bus x on the line to Bus y, and
DR2'9 is the farm-end relay of line 2'-9. All relays follow [10]:
- a 400-Hz Butterworth anti-aliasing filter and N = 32 samples per cycle;
- one-cycle DFT phasors and the six loop impedances, with residual compensation k0 = (Z0L - Z1L)/(3 Z1L)
  [16], [17];
- quadrilateral characteristics with reaches ρ1 = 0.8|Z1L|, ρ2 = 1.2|Z1L| and ρ3 = |Z1L| + 1.2|ZA|max, where |ZA|max is
  the impedance magnitude of the longest line [4], [16], with typical quadrilateral geometry
  [17];
- 0.3-s and 1.0-s timers for Zones 2 and 3 [18];
- a directional element polarized with the pre-fault memory voltage [16];
- a concentric PSB, with blinders at 1.1 and 1.43 times the Zone-3 reach, that blocks crossings slower than three
  cycles [8], [9].

Because the full waveforms are stored, relay responses can be recomputed with other algorithms or settings without
rerunning the simulations.

## Main results (paper, Section V)

| Check | Result |
|---|---|
| Agreement with the published reference [13], 236 re-simulated cases at 8, 9 and 11 m/s (the 22 m/s cases repeat the 11 m/s operating point) | correlations 0.989 (first-cycle peak), 0.984 (\|I1\|), 0.970 (\|I2\|). Grid-supplied \|I1\| differs by 6-8 % at 9 and 11 m/s and by 14 % at 8 m/s, where the model slip deviates from the reference. The dataset also informed the fitting, so this calibrates the model but does not validate the unpublished converter controls |
| Impedance without infeed, grid-fed terminals | 420 bolted faults within 0.43 % of mZ1L with both sources |
| Source-dependent fault current (3F at 50 % of 2'-9, about 194 MW) | positive-sequence peak 2.03 pu with the DFIG against 3.10 pu with the synchronous generator. The DFIG current then decays while the crowbar is inserted and recovers after the crowbar is released [2] |
| Loss of synchronism (weak grid, fault at 80 % of 4-5, line opened after 15 cycles) | regular loops with the synchronous generator; locus of changing shape and size with the DFIG |
| Remote backup under infeed (BC faults on 8-9, 11 m/s) | the infeed law holds within 2.4 % over 72 bolted faults. \|K_c\| is larger with the DFIG in 34 of 36 matched faults, and Zone 3 covers 85 % of line 8-9 with the synchronous generator against 74 % with the DFIG |
| Zone 1 at the farm terminal (AG faults on 2'-9, R_f = 10 Ω) | DR2'9 detects none with the DFIG and 56 % with the synchronous generator; the grid-end relay detects all of them [1] |
| Consistency with reported phenomena | the records agree with all eleven checks of the paper (Table IV) |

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

| Gate | Result | Cases outside criterion | Note |
|---|---|---|---|
| G1 integrity, G2 coverage, G6 pairs, G8 reproducibility | all cases within criterion | — | — |
| G11 event re-simulation | all cases within criterion | 0 of 129 | — |
| G7 published reference | informative (no threshold) | — | see Main results |
| G3 waveform sanity | see note | 60 of 7006 | Data defect: no-farm cases with the fault on the farm side (loc1/loc2) have no fault current. To be excluded or relabeled |
| G4 measurement chain | see note | 21 of 1304 | Method limitation. 16 cases are at DR2'9 during crowbar operation: the 50 Hz DFT meets the rotor-speed current, up to 49 %. 5 cases are synchronous-generator frequency drift in 1.2 s faults, up to 5.9 % |
| G5 EMT step convergence | see note | 19 of 19 evaluated | Model sensitivity. The farm-line relays with the DFIG are not converged to 1 % in apparent impedance; zone decisions and pickup do not change with the step. The synchronous generator converges |
| G10 location | see note | 23 of 7378 | Estimator limitation (two-ended method). Errors of 3-7.1 % in faults during swings with off-nominal frequency and in high-R_f faults where line shunt is neglected |
| G9 independent review | pending | — | — |

Where some cases fall outside a pre-registered criterion, the table gives their number and cause. Each gate writes
the affected cases to its evidence CSV, and the causes are summarized in
[`docs/known_limitations.md`](docs/known_limitations.md).

## Repository contents

```
pipeline/            PowerFactory and analysis scripts of stages 2-7 (flat folder, run side by side)
reference_dataset/   exploration, labeling and consolidation of the reference dataset of Bera et al.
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
| Published reference dataset of Bera *et al.* [13] | IEEE DataPort, doi [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47) |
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

Four limitations apply (paper, Section VI):
- **The slips and the crowbar rule are fitted assumptions.** The dataset comparison calibrates the model but does not
  validate the unpublished converter controls, which likely explains the larger deviations for farm-supplied faults.
- **The reference relay uses the fault labels to select the impedance loops,** so an autonomous scheme would also have
  to detect the event onset and faulted phases [12].
- **During 1.2-s faults the synchronous-generator voltage drifts by up to 160° from the pre-fault memory voltage** that
  polarizes the directional element [16]; Zone-3 coverage is therefore assessed from the apparent impedance
  rather than from operating times.
- **The 2-s records contain only two or three swing cycles,** too few to characterize the swing-mode shift reported
  with DFIG integration [9].

Notes for users of the records, from the verification of the dataset, are in
[`docs/known_limitations.md`](docs/known_limitations.md).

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
| `v1.1` | data labels standardized to English with read aliases. Superseded by v1.1.1 |
| `v1.1.1` | fixes to the verification after the relabeling (G7, G8, G10, G11). Outputs identical to v1.0 |
| `v1.1.2` | adds the PowerFactory project, license, citation metadata and the link to the published records. Code unchanged |
| `v1.1.3` | README and known limitations aligned with the final paper (results, citations, references). Code unchanged |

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

The references follow the bibliography of the paper.

[1] Z. Yang, K. Jia, Y. Fang, Z. Zhu, B. Yang, and T. Bi, "High-frequency fault component-based distance protection for large renewable power plants," *IEEE Trs. Power Elec.*, vol. 35, no. 10, pp. 10352-10362, 2020.

[2] Z. Yang, H. Wang, W. Liao, C. L. Bak, and Z. Chen, "Protection challenges and solutions for AC systems with renewable energy sources: A review," *Prot. Contr. Mod. Power Syst.*, vol. 10, no. 1, pp. 18-39, 2025.

[3] R. Shahbazzadeh, M. Tarafdar Hagh, and R. Ghanizadeh, "Comprehensive analysis of challenges and two practical methods for protective coordination of distance relays in transmission lines connected to DFIG-based wind farms," *Sci. Rep.*, vol. 15, no. 1, p. 17374, May 2025.

[4] S. H. Horowitz and A. G. Phadke, "Third zone revisited," *IEEE Trans. Power Del.*, vol. 21, no. 1, pp. 23-29, Jan. 2006.

[5] K. M. Silva, J. S. G. Pena, H. D. M. Braz, and M. Kezunovic, "An algorithm to mitigate the infeed effect on overreaching distance zones settings," *IEEE Trans. Power Del.*, vol. 37, no. 4, pp. 3345-3356, 2022.

[6] B. Sahoo, S. R. Samantaray, and B. R. Bhalja, "An effective Zone-3 supervision of distance relay for enhancing wide area back-up protection of transmission system," *IEEE Trans. Power Del.*, vol. 36, no. 5, pp. 3204-3213, Oct. 2021.

[7] K. Venkatanagaraju, M. Biswal, and O. P. Malik, "Adaptive third-zone distance protection scheme for power system critical conditions," *IEEE Trans. Power Del.*, vol. 36, no. 3, pp. 1401-1410, Jun. 2021.

[8] B. Taheri, S. A. Hosseini, and S. Salehimehr, "An overview of power swing detection methods in distance relays and the factors involved," *IET Gener. Transm. Distrib.*, vol. 17, no. 4, pp. 743-761, Feb. 2023.

[9] S. Bahari, H. Seyedi, and K. Zare, "Improving power swing detection in the presence of doubly-fed induction generator wind farms based on setting adaptation," *Electr. Power Syst. Res.*, vol. 224, p. 109722, 2023.

[10] P. K. Bera, V. Kumar, S. R. Pani, and O. P. Malik, "Autoregressive coefficients based intelligent protection of transmission lines connected to Type-3 wind farms," *IEEE Trans. Power Del.*, vol. 39, no. 1, pp. 71-82, Feb. 2024.

[11] M. N. Uddin, N. Rezaei, and M. S. Arifin, "Hybrid machine learning-based intelligent distance protection and control schemes with fault and zonal classification capabilities for grid-connected wind farms," *IEEE Trans. Ind. Appl.*, vol. 59, no. 6, pp. 7328-7340, Nov. 2023.

[12] G. Porawagamage, K. Dharmapala, J. S. Chaves, D. Villegas, and A. Rajapakse, "A review of machine learning applications in power system protection and emergency control: Opportunities, challenges, and future directions," *Front. Smart Grids*, vol. 3, p. 1371153, Apr. 2024.

[13] P. K. Bera *et al.*, "Transients in transmission lines connected with DFIG based wind farms," IEEE DataPort, 2023, doi: [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47).

[14] J. B. Ekanayake, L. Holdsworth, X. Wu, and N. Jenkins, "Dynamic modeling of doubly fed induction generator wind turbines," *IEEE Trans. Power Syst.*, vol. 18, no. 2, pp. 803-809, May 2003.

[15] P. M. Anderson and A. A. Fouad, *Power System Control and Stability*, 2nd ed. IEEE Press/Wiley, 2003.

[16] B. Kasztenny and D. Finney, "Fundamentals of distance protection," in *Proc. 61st Annu. Conf. Protective Relay Engineers*, 2008, pp. 1-34.

[17] E. O. Schweitzer and B. Kasztenny, "Distance protection: Why have we started with a circle, does it matter, and what else is out there?," in *Proc. 71st Annu. Conf. Protective Relay Engineers (CPRE)*, 2018, pp. 1-19.

[18] K. Venkatanagaraju, M. Biswal, and K. K. Murty, "Operations of distance relay third zone protection during power system critical conditions: A case study on Indian Eastern Regional Grid," *J. Inst. Eng. India Ser. B*, vol. 102, no. 3, pp. 595-603, Jun. 2021.

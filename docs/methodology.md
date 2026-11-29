# Methodology and execution order

The paper describes eight stages, each closed by a consistency check (Fig. 1 of the paper). This document lists the
scripts of each stage in the order they were run for the paper, with their inputs and outputs. Folder names of the
outputs are the original (Spanish) ones; see [`data_dictionary.md`](data_dictionary.md).

## Stage 1 - Study specification

Protection questions and response variables (zone pickup, operating time, blocking). Each question is mapped to an
event family and its factors (paper, Tables III and IV):

| ID | Folder | Question | Design | n |
|---|---|---|---|---|
| F1 | `F1_FALLA` | Reach, direction | 13 locations × 10 types × 3 R_f; 6-cycle faults | 2730 |
| F2 | `F2_Z3_SOSTENIDA` | Backup under infeed | 1.2-s faults beyond Bus 9; 4 types, 3 R_f | 672 |
| F3 | `F3_OSCILACION` | Security in swings | 3F on 4-5, 6-7; 3-18 cycles; fault removed or line opened | 336 |
| F4 | `F4_FALLA_EN_OSC` | Fault during swing | 0.12-s fault 0.5 or 1.0 s after a swing starts | 672 |
| F5 | `F5_CARGA` | Load stress | steps to 150 %, ramp, 5-6 out | 42 |
| F6 | `F6_TENSION` | Voltage stress | reactive load to 2-4× | 28 |
| F7 | `F7_FALLA_EN_ESTRES` | Backup under stress | sustained fault during F5/F6 stress | 112 |
| F8 | `F8_CONTINGENCIA` | Generation/line loss | trip of G3; outage of 5-6, 6-7, 7-8 | 35 |
| F9 | `F9_MANIOBRA` | Switching | +20/40 % load at 0 and 90° | 84 |
| | | | 673 definitions × 7 contexts | 4711 |

The seven contexts are DFIG and synchronous generator (SYNC_EQ) at 8, 9 and 11 m/s, and no farm (SIN_PARQUE). The
family definitions are in `familias()` of `pipeline/generate_event_matrix.py`.

## Stage 0 - Reference dataset (`reference_dataset/`, plain Python)

| Order | File | What it does | Output |
|---|---|---|---|
| 0.1 | `explore_reference_dataset.py` | first pass over the dataset: folders, format (1766 samples at 7680 Hz), onset detection | `explore_reference_dataset.txt`, CSV next to the script |
| 0.2 | `label_reference_dataset.ipynb` | inventory, format, fault-type labels by MD5 content match, Rf and inception-angle order, validations | `inventario.csv`, `etiquetas_tipo.csv`, `etiquetas_completas_9bus_tipo3.csv` |
| 0.3 | `build_master_index.ipynb` | master index of faults, switching events and noise sets | `indice_maestro_etapa1.csv` |
| 0.4 | `consolidate_reference_dataset.ipynb` | one array per set and one label table | `bera_consolidado/` (`etiquetas.csv`, `senales_limpio.npy`, `senales_ruido20.npy`, `senales_ruido30.npy`, `README.md`) |

## Stage 2 - Model, sources and operating points (`pipeline/`)

| Order | Script | Interpreter | What it does |
|---|---|---|---|
| 2.1 | `inventory_ninebus_emt.py` | py -3.9 | read only: user projects, nine-bus examples and DFIG templates of the installation |
| 2.2 | `adapt_ninebus_50hz.py` | py -3.9 | converts the PowerFactory "Nine-bus System" to 50 Hz ("same ohms") and to the bus numbering of Bera *et al.* |
| 2.3 | `set_line_lengths_z0.py` | py -3.9 | line lengths and zero-sequence data from the farm line of the reference |
| 2.4 | `validate_wind_farm.py` | py -3.9 | checks (and corrects) the DFIG farm and the series capacitor built by hand, by topology |
| 2.5 | `validate_emt_setup.py` | py -3.9 | EMT gates: initial conditions, flat start, 3F and 1F faults at Bus 2' (temporary objects) |
| 2.6 | `fit_farm_power.py` | plain Python | power per machine that matches the pre-fault current of the reference at CTw |
| 2.7 | `grid_scenario.py` | py -3.9 | strong/weak grid scenarios of the reference and SCR at Bus 9 and Bus 2' |
| 2.8 | `compare_faults_with_reference.py` (v9) | py -3.9 | faults equivalent to reference cases, compared cycle by cycle (I1, I2, I0); T WF and T2 zero-sequence fit; series-capacitor MOV check |
| 2.9 | `fit_crowbar_rule.py` | py -3.9 | one crowbar rule for all wind speeds (slip-dependent rule adopted) |
| 2.10 | `apply_fitted_parameters.py` | py -3.9 | makes the fitted transformer types permanent in the project |

Check of the stage: flat start without drift (2.5), load flow identical before and after each adaptation (2.2, 2.3),
pre-fault operating point of each source (2.6, 2.7).

## Stages 3-6 - Scenarios, execution, acquisition and labels (`pipeline/`, py -3.9)

| Order | Script | What it does | Output |
|---|---|---|---|
| 3.1 | `generate_reference_pilot.py` | 316 reference cases (8 locations × 10 types per wind speed) aligned with the point on wave of the reference | `piloto_ninebus/` (`indice_piloto.csv`, one CSV per case) |
| 3.2 | `generate_event_matrix.py` | base campaign: 673 definitions × 7 contexts = 4711 cases (`PERFIL = "COMPLETO"`) | `matriz_z3_ninebus/<variant_wind>/<family>/<id>.csv.gz`, `indice_matriz.csv` |
| 3.3 | `generate_network_variants.py` | weak grid (G2 out) and displaced synchronous capacity (G1 scaled): 2295 cases | `matriz_z3_ninebus_red/<NETWORK>/...` |

Each case starts from its prescribed state; events are read back from PowerFactory; DFIG, SYNC_EQ, loads and solver
settings are restored after each case; a run can be resumed. Signals are exported through ComRes and checked against
`GetValue` for each variant. The index row of each case stores its labels (event class, family, location, fault type,
resistance, timing, stability state); labels are taken from the simulated event, never from relay outputs.

## Stage 7 - Reference relay

| Order | Script | Interpreter | What it does | Output |
|---|---|---|---|---|
| 7.1 | `pipeline/compare_pilot_with_reference.py` | plain Python | errors and correlations of the pilot against the reference (I1, I2, I0, peak) | `comparacion_bera/` |
| 7.2 | `pipeline/reference_relay.py` | plain Python | R-X trajectories and zones of DR2'9, R4-9, R8-9 for the pilot | `rx_piloto/` |
| 7.3 | `pipeline/analyze_event_matrix.py` | plain Python | 14 relays, timers and PSB over the campaign; phases, security, faults, Zone-3 backup, PSB, unpredictability, stability (`python analyze_event_matrix.py todo` redoes everything; `carpeta=<folder>` analyses a network variant) | `rx_matriz_z3/`, `rx_matriz_z3_ninebus_red/` |
| 7.4 | `relay_validation/reprocess.py` and companions | plain Python | instrumented reprocessing of the 7006 records (geometry, direction, PSB, dwell, timers) | reprocessing folder |

Relay model (paper, Section IV): fifth-order Butterworth filter at 400 Hz, 32 samples per cycle, one-cycle DFT, loops
AG/BG/CG (with k0) and AB/BC/CA, quadrilateral zones Z1 80 %, Z2 120 %, Z3 = line + 120 % of the longest adjacent
line, Z2 0.3 s, Z3 1.0 s, directional element with pre-fault memory voltage, concentric PSB with blinders at 1.1 and
1.43 times the Zone-3 reach and a 3-cycle crossing time.

## Stage 8 - Consistency and reproducibility

| Item | Code |
|---|---|
| Agreement with the published reference (236 pilot cases at 8, 9 and 11 m/s, correlations 0.970-0.989) | `pipeline/compare_pilot_with_reference.py` |
| Relay chain against known impedances, sequence construction, timers and PSB | `relay_validation/test_core.py`, `test_integration.py` |
| Integrity, coverage, waveform sanity, analytical response (m·Z_L and infeed law), EMT-step convergence, pair equivalence, event re-simulation, reproducibility | `verification/` (see its README) |

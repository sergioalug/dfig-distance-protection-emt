# Data dictionary (v1.1)

In dapds v1.1, all data labels, folder names, file names, index columns, and categorical values are standardized to English. The code in `pipeline/labels.py` seamlessly supports legacy Spanish names as read aliases (reading both formats and writing only the v1.1 English format). Waveform records are preserved without modification to maintain their 14-Oct SHA-256 hashes (`t_cycles` and `t_ciclos` are accepted interchangeably).

## Folder layout of the records (v1.1 vs v1.0 alias)

| v1.1 English (canonical) | v1.0 Legacy Alias | Description |
|---|---|---|
| `campaign_base/` | `matriz_z3_ninebus/` | Base campaign (4711 cases) |
| ├── `case_index.csv` | `indice_matriz.csv` | Case index log |
| └── `<variant>_v<wind>/<family>/<id>.csv.gz` | `<variante>_v<viento>/<familia>/<id>.csv.gz` | Waveforms; e.g. `DFIG_v11/F1_FAULT/F1_loc5_bc_R0p01.csv.gz` |
| `campaign_networks/<NETWORK>/` | `matriz_z3_ninebus_red/<RED>/` | Network variants (`WEAK_GRID` 1275 cases, `G1_DISPLACED` 1020 cases) |
| `reference_pilot/` | `piloto_ninebus/` | 316 reference pilot cases and `pilot_index.csv` |
| `relay_results_base/`, `relay_results_networks/` | `rx_matriz_z3/`, `rx_matriz_z3_ninebus_red/` | Relay analysis outputs (`trips.csv`, `windows.csv`, `phases.csv`) |
| `reference_consolidated/` | `bera_consolidado/` | Consolidated reference dataset (`labels.csv`, `signals_*.npy`) |

## Campaign index (`case_index.csv` / `indice_matriz.csv`)

The index is an append-only log. **Use the last row per `file` and exclude `profile = TEST`** (test runs); this is
the policy applied by the verification (gate G2).

| Column | English name | Meaning | Unit / values |
|---|---|---|---|
| `id` | case_id | case definition identifier (shared by the seven contexts) | e.g. `F1_loc5_bc_R0p01` |
| `variante` | source_variant | source at the farm bus | `DFIG`; `SYNC_EQ` = synchronous equivalent with the same P and Q; `SIN_PARQUE` = no farm |
| `viento_ms` | wind_speed_ms | wind speed of the operating point (empty for SIN_PARQUE) | m/s: 8, 9, 11 |
| `familia` | family | event family | see table below |
| `clase` | event_class | `falla` = fault; `no_falla` = no fault | |
| `archivo` | file | waveform file relative to the campaign folder (Windows separators) | |
| `t_evento_s` | t_event_s | first event instant | s |
| `t_ultimo_evento_s` | t_last_event_s | last event instant | s |
| `tstop_s` | t_stop_s | end of simulation | s |
| `n_ciclo` | samples_per_cycle | samples per 50 Hz cycle of the exported record | 128 (short cases), 64 (long cases) |
| `falla_ubic` | fault_location | fault position, e.g. `Line 8-9@50%(B9)` = line 8-9 at 50 % measured from Bus 9 | |
| `falla_linea_barra` | fault_element | faulted line or bus (PowerFactory name) | |
| `falla_pct` | fault_position_pct | position along the line | % |
| `falla_pct_desde` | fault_position_measured_from | bus from which `falla_pct` is measured | |
| `region_DR29` | region_wrt_DR2p9 | position relative to relay DR2'9 | `inversa` = reverse, `interna` = internal, `directa` = forward, `remota` = remote |
| `falla_tipo` | fault_type | faulted phases, `g` = to ground | `ag`, `bg`, `cg`, `ab`, `bc`, `ac`, `abg`, `bcg`, `acg`, `abcg` |
| `falla_rf_ohm` | fault_resistance_ohm | fault resistance | Ω: 0.01, 1, 10, 50 |
| `falla_dur_s` | fault_duration_s | fault duration | s: 0.12, 1.2 |
| `t_falla2_s` | t_second_event_s | instant of the second event (F4, F7) | s |
| `osc_inicio` | swing_initiator_location | location of the fault that initiates the swing (F3, F4) | |
| `osc_despeje_ciclos` | swing_initiator_clearing_cycles | clearing time of the initiating fault | cycles: 3-18 |
| `osc_modo` | swing_initiator_clearing_mode | `quita_falla` = fault removed; `abre_linea` = line opened | |
| `osc_estado` | stability_state | from the rotor-angle separation of G1-G3 | `estable` = stable, `inestable` = unstable |
| `osc_dang_max_deg` | max_rotor_angle_separation_deg | maximum rotor-angle separation | degrees |
| `cargas` | loads | loads acted upon (F5, F6, F7, F9) | e.g. `Load 4+Load 6+Load 8` |
| `fac_p`, `fac_q` | load_p_factor, load_q_factor | final factor applied to P and Q of the loads | p.u. of the initial value |
| `pasos` | stress_steps | number of load steps | |
| `dt_pasos_s` | stress_step_interval_s | interval between steps | s |
| `linea_fuera` | line_out_of_service | line taken out of service (F5) | |
| `contingencia` | contingency | `gen G3` = trip of G3; `lin Line x-y` = outage of line x-y | |
| `estres` | stress_type | stress of F7: `carga` = load, `tension` = voltage | |
| `crowbar_ms` | crowbar_active_ms | crowbar active interval after the first event (DFIG) | ms, `start-end` |
| `errores_emt` | emt_errors | errors reported by the EMT simulation | 0 in all published runs |
| `seg_computo` | compute_time_s | computing time | s |
| `perfil` | profile | run profile | `COMPLETO` = full, `PRUEBA` = test (exclude), `PAPER_RED` = network-variant campaign |

Additional columns of the network variants (`matriz_z3_ninebus_red/<NETWORK>/indice_matriz.csv`):

| Column | English name | Meaning |
|---|---|---|
| `red` | network_variant | `RED_DEBIL` = weak grid (G2 out of service); `DESPLAZA` = synchronous capacity displaced by the farm (G1 rated power scaled, same H) |
| `scr_bus9`, `scr_bus2p` | scr_bus9, scr_bus2p | short-circuit ratio at Bus 9 and Bus 2' |
| `g1_sn_mva` | g1_rated_mva | rated power of G1 in the variant (MVA) |
| `inercia_mws` | synchronous_inertia_mws | synchronous inertia of the system (MW·s) |
| `ajustes_dfig` | dfig_setting_changes | DFIG parameter changes applied by the user (empty in the published runs) |

### Families

| Value | English | Description |
|---|---|---|
| `F1_FALLA` | F1_FAULT | faults of 6 cycles: reach and direction |
| `F2_Z3_SOSTENIDA` | F2_SUSTAINED_ZONE3_FAULT | 1.2-s faults beyond Bus 9: Zone-3 backup under infeed |
| `F3_OSCILACION` | F3_SWING | power swing after a cleared three-phase fault |
| `F4_FALLA_EN_OSC` | F4_FAULT_DURING_SWING | fault 0.5 or 1.0 s after a swing starts |
| `F5_CARGA` | F5_LOAD_STRESS | load steps, ramp and line outage |
| `F6_TENSION` | F6_VOLTAGE_STRESS | reactive-load steps |
| `F7_FALLA_EN_ESTRES` | F7_FAULT_DURING_STRESS | sustained fault during load or voltage stress |
| `F8_CONTINGENCIA` | F8_CONTINGENCY | trip of G3 and line outages |
| `F9_MANIOBRA` | F9_SWITCHING | load connection at 0 and 90° |

## Waveform files (`<id>.csv.gz`)

Uniform time grid. Short cases (F1, F9): 128 samples per cycle from −6 to +7.8 cycles around the first event; long
cases: 64 samples per cycle from 0.1 s before the first event to the end.

| Column | Meaning | Unit |
|---|---|---|
| `t_ciclos` | time relative to the first event | cycles of 50 Hz |
| `t_s` | simulation time | s |
| `V<bus>_<phase>` | instantaneous phase-to-ground voltage at Bus 2' (`V2p`), 4, 5, 6, 7, 8, 9 and 9C | kV |
| `Iw_<phase>`, `Ig_<phase>` | current of line 2'-9 at Bus 2' (CTw, relay DR2'9) and at Bus 9 | kA |
| `I4_49`, `I9C_49` | line 4-9 at Bus 4 and at Bus 9C | kA |
| `I8_89`, `I9_89` | line 8-9 at Bus 8 and at Bus 9 | kA |
| `I<xy>_<bus>` | line x-y at the given bus, e.g. `I45_4` = line 4-5 at Bus 4 | kA |
| `G1_speed`, `G2_speed`, `G3_speed` | rotor speed of the synchronous machines | p.u. |
| `G1_ang`, `G2_ang`, `G3_ang` | rotor angle (PowerFactory `c:firel`) | degrees |
| `G1_P`, `G2_P`, `G3_P` | active power | MW |
| `Load4_P`, `Load4_Q`, ... | active and reactive power of the loads | MW, Mvar |
| `bypass` | crowbar state of the DFIG (1 = crowbar active) | - |
| `Irot` | rotor current measured by the DFIG protection | p.u. |
| `DFIG_P`, `DFIG_Q`, `DFIG_speed` | farm active and reactive power, generator speed | MW, Mvar, p.u. |
| `SYNC_P`, `SYNC_speed` | synchronous equivalent (SYNC_EQ runs) | MW, p.u. |

Line currents are PowerFactory terminal currents (`m:I:bus1/bus2`), positive from the bus into the line. Phases are
`a`, `b`, `c`. Columns of a machine that is out of service in a variant are empty (NaN).

## Pilot index (`piloto_ninebus/indice_piloto.csv`)

| Column | English name | Meaning |
|---|---|---|
| `id` | case_id | `v<wind>_loc<location>_<type>_k0` |
| `viento_ms` | wind_speed_ms | 8, 9, 11, 22 m/s |
| `ubicacion` | location | location 1-8 of the reference (1-3 reverse, 4-5 internal, 6-8 forward) |
| `tipo`, `rf_ohm`, `conexion` | fault_type, fault_resistance_ohm, transformer_connection | as in the reference case |
| `k`, `angulo_real_deg` | inception_index, point_on_wave_deg | inception of the reference case |
| `t_falla_s` | t_fault_s | fault instant chosen to match the pre-fault phase of Ia of the reference |
| `fase_ia_ds_deg` | reference_ia_phase_deg | pre-fault phase of Ia in the reference record |
| `archivo_dataset`, `id_dataset` | reference_file, reference_id | matched reference record |
| `crowbar_ms`, `errores_emt` | crowbar_active_ms, emt_errors | as in the campaign index |
| `err_I1_pct`, `err_I2_pct`, `err_I0_pct`, `err_pico_pct` | err_*_pct | error of the model against the reference (cycles 1-6) |
| `csv` | file | waveform file of the case |

## Consolidated reference dataset (`bera_consolidado/etiquetas.csv`)

| Column | English name | Meaning |
|---|---|---|
| `conjunto` | set | `limpio` = clean, `ruido20`/`ruido30` = with 20/30 dB noise; `fila` = row in `senales_<conjunto>.npy` |
| `clase`, `evento` | event_class, event | `falla` = fault / `maniobra` = switching; event `falla`, `cap`, `load` |
| `tipo`, `tierra`, `rf_ohm` | fault_type, ground, fault_resistance_ohm | fault labels |
| `k`, `t_evento_ms` | inception_index, t_event_ms | inception: `t_evento_ms = 100 + 3.333·k` ms from 10.9 s |
| `angulo_readme_deg`, `angulo_real_deg` | angle_readme_label_deg, point_on_wave_deg | nominal README label and actual point on wave at 60 Hz |
| `viento_ms`, `conexion`, `ubicacion`, `region` | wind_speed_ms, transformer_connection, location, region | region `inversa`/`interna`/`directa` = reverse/internal/forward |
| `barra_nombre`, `gen_bus2`, `grupo_potencia`, `angulo_pos`, `potencia_nivel` | switching labels | `gen_bus2`: `conectado` = connected, `abierto` = open |
| `excluir`, `motivo_exclusion` | excluded, exclusion_reason | anomalous group 9bus_8ms_loc61 and two noise files with a broken name |
| `problema_lectura` | read_problem | empty if the file had shape 1766 × 3 |
| `grupo`, `indice`, `archivo`, `ruta_original` | group, run_index, file, original_path | origin in the IEEE DataPort dataset |

Signals: `senales_<conjunto>.npy`, float32, shape (cases, 1766, 3) = phase currents ia, ib, ic at CTw (probable unit
kA), fs = 7680 Hz, from 10.9 s to 11.13 s.

## Relay and verification outputs

Relay names: `DR2'9` (relay of the reference at CTw, Bus 2' towards Bus 9) and `R<x>-<y>` = relay at Bus x looking
towards Bus y. Verdict values written by `reference_relay.py` are kept in Spanish: `OK`, `NO VE LA FALLA` (does not
see the fault), `SUBALCANCE` (underreach), `SOBREALCANCE` (overreach), `DISPARO INVERSO` (reverse trip), `no ve` (does
not see), `ve Z<n>` (sees Zone n). Gate states of the verification: `APROBADA` passed, `FALLIDA` failed, `PARCIAL`
partial, `PENDIENTE` pending, `INFORMATIVA` informative, `MUESTRA` sample run, `ERROR`; global states
`CONFORME_PARA_ALCANCE` (all gates closed), `INCOMPLETO`, `NO_CONFORME`, `NO_CERTIFICADO`.

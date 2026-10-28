# Computational verification of the dataset (v1.10)

**Declared scope:** verification of the published records and of their processing (integrity, exact coverage,
signal sanity, analytical response of the measurement chain, convergence of the relay measurement with respect to the
EMT step, equivalence of pairs and reproducibility). It does **not** validate the physical model (master plan
T10-T16, T30-T44), the replication of Bera *et al.*, or protection performance (T50-T62).

| File | What it is |
|---|---|
| `Verification_Dataset_NineBus.ipynb` | notebook: one section per gate and the global state |
| `checks.py` | logic; pass/fail decisions are pure functions `decidir_*` |
| `test_checks.py` | 78 tests of the pass/fail rules, including the counterexamples of the independent reviews of 23 and 24 October 2026 |
| `criterios_certificacion.json` | criteria v1.10 (pre-registered; v1.0-v1.9 kept unchanged in `criteria_history/`) |
| `build_notebook.py` | regenerates the notebook |
| `generate_validation_runs.py` | validation simulations in PowerFactory (convergence and events); see below |
| `validation_utils.py` | pure functions shared by the PowerFactory script and the gates |
| `analyze_fine_convergence.py` | DFIG diagnostic: differences between neighbouring steps down to /16 and observed convergence order |
| `package_manifest.py` | freezes the package: `PACKAGE_MANIFEST.json` with the version and SHA-256 of each file |

The criteria file keeps its original (Spanish) text and name: it is a pre-registered record whose SHA-256 is written in
every report. Its keys are read by the code; the English meaning of each gate is given below and in the notebook.

## Gates

| Gate | Title | Criterion (summary) |
|---|---|---|
| G1 | Cryptographic integrity | SHA-256 of every waveform and index equal to the manifest of 14 October 2026 |
| G2 | Exact design coverage | exact id × context product per network, counts per family, no contradictory repetitions, `errores_emt = 0`, complete DFIG/SYNC_EQ pairs |
| G3 | Waveform sanity | exact V/I channel inventory of the 14 relays, finite values, strict time grid, measurable and stable pre-fault, visible event, fault windows inside the record, phases = label |
| G4 | Analytical response of the measurement chain | bolted fault on the own line: \|Z − mZ_L\| ≤ tolerance at all terminals; infeed law at DR2'9 for bolted phase-to-phase faults on line 8-9 |
| G5 | Convergence of the relay measurement with respect to the EMT step (T14.6) | pre-registered usage gate: phasor ΔV/ΔI ≤ 1 %, RMS ΔZ ≤ 1 % and max ≤ 2 % of the Zone-3 reach, same zone outside a 2 % band, pickup ≤ 1 sample + solver step, comparable pre-fault |
| G6 | Electrical equivalence of all DFIG/SYNC_EQ pairs before the fault | \|dP\|, \|dQ\|, \|dV1\| at Bus 2' within tolerance |
| G7 | Contrast with the published reference (informative) | error per wind speed and correlations |
| G8 | Reproducibility and package to be published | sources equal to the integral manifest, unit tests OK, new reprocessing identical to the integral one, package (repository) = active copy |
| G9 | Independent review | review record by a person who did not generate the data |
| G10 | Physical consistency of events and measurement | pre-fault KCL per line with the shunt charging current; two-ended location of every line fault; loops behind T WF (informative) |
| G11 | Event re-simulation | events read back = requested; type observed by KCL = label; re-simulated waveform reproduces the published one; loop with the smallest \|Z\| (diagnostic) |

Gate states (kept in Spanish, they are data values): `APROBADA` passed, `FALLIDA` failed, `PARCIAL` partial,
`PENDIENTE` pending, `INFORMATIVA` informative, `MUESTRA` sample run, `ERROR`.

| Global state | Meaning |
|---|---|
| `NO_CERTIFICADO` | sample run, a gate in ERROR, or code/criteria/indices changed during the run |
| `NO_CONFORME` | some gate FALLIDA |
| `INCOMPLETO` | pending or partial gates |
| `CONFORME_PARA_ALCANCE` | all gates closed; the only state whose report is titled "certificate" |

## Running

The verification reads the active relay code from the PowerFactory Python folder, so the English pipeline must be
copied there first (`pipeline/*.py` next to the campaign folders). Gate G8 also expects a clone of this repository at
`<DATASET>\proteccion_distancia_dfig_ninebus` (argument `repo` of `checks.Config`), where it runs the unit tests of
`relay_validation/` and reads `provenance/translation_map.json`.

```
python -m unittest test_checks -v
python package_manifest.py
python -m jupyter nbconvert --to notebook --execute Verification_Dataset_NineBus.ipynb ^
    --output verification_executed.ipynb --ExecutePreprocessor.timeout=-1
```

Output in `<DATASET>\certificacion\<date_time_id>\` (new, exclusive folder per run): `informe_verificacion.md/.json`
with the global state and one evidence CSV per gate (evidence file names are kept in Spanish).

## Validation simulations (PowerFactory)

`generate_validation_runs.py` uses the campaign generator unchanged: it checks its SHA-256 (original or English
version) and runs its definitions section, replacing only the main loop; nothing is written in the campaign folder.
At the end it restores events, variants, crowbar, ElmRes, tstop, dtout and dtemt and reads every value back; if a run
is cut, the next one restores before starting. Run it from this folder with the PowerFactory interface closed; the
batch and the mode are arguments:

| # | Command | What it does | Output |
|---|---|---|---|
| 1 | `py -3.9 generate_validation_runs.py CONVERGENCIA prueba` | 1 F2 case at production step and /2: measures the time | `convergencia_campana_prueba\` |
| 2 | `py -3.9 generate_validation_runs.py CONVERGENCIA completo` | 11 cases × production, /2, /4 | `convergencia_campana\paso_1, paso_2, paso_4\` |
| 3 | `py -3.9 generate_validation_runs.py EVENTOS prueba` | 1 case (loc5 bcg) | `validacion_eventos_prueba\` |
| 4 | `py -3.9 generate_validation_runs.py EVENTOS completo` | 129 F1 cases | `validacion_eventos\` |
| - | `py -3.9 generate_validation_runs.py CONVERGENCIA_FINA completo`, then `python analyze_fine_convergence.py` | DFIG diagnostic down to /16 (not a gate) | `convergencia_fina\` |

What each batch guarantees:

- **Convergence:** dtemt is read back and recorded in `integracion.json`; the ElmRes stores every solver step; the
  fault falls on a production step, the same in the three steps; production rows are native samples (`t_nativo_s`);
  /2 and /4 are linearly interpolated to those instants, because the solver does not share instants after an event,
  and an empirical estimator of the interpolation error is stored in `cota_interpolacion.jsonl`; both runs must give
  their values at the same real instants (`t_efectivo_s`, |Δ| ≤ 1 ns); the fast reading is checked against GetValue.
- **Events:** the instant and interpolation are those of the campaign, so the waveform can be compared with the
  published one; all EvtShc attributes are read back and the run aborts if one does not match; the fault current is
  obtained by KCL (I_S + I_R on a line; on a bus, the sum of all connected elements, with completeness and pre-fault
  residual checks).

## Version history of the criteria

- **v1.0-v1.1** (23 Oct): first gates; method fixes after the first quick run (pre-fault window, event detection in
  non-fault cases, fault windows).
- **v1.2** (independent review C01-C09): serialisable results; pre-registered G5 usage gate with a mandatory
  comparison matrix; exact channel inventory in G3; expected populations from the index in G4 and G6; exclusive
  output and cache tied to code, criteria, indices and input hashes; G8 minimums; G2 on the raw index; global state;
  G9 requires a review record.
- **v1.3** (second review V12-01-06): explicit missing-value masks in G8; G5 coverage per comparison × relay × loop ×
  channel; only finite metrics count in G4; only G7 can close as INFORMATIVA; samples always include both members of
  a pair; duplicated rows fail in G3.
- **v1.4** (third review, G5): coverage decided by the expected relay × loop set; a non-finite metric leaves the
  combination incomplete; without native times G5 cannot pass.
- **v1.5** (24 Oct): gate G10 (events and measurement without using the loop selection).
- **v1.6** (24 Oct): 22 comparisons in the production model added to G5; gate G11 (event re-simulation).
- **v1.7** (24 Oct): the production side must be native; /2 and /4 may be interpolated with a measured bound ≤ 0.1 %
  of the pre-fault peak.
- **v1.8** (24 Oct, independent review): identical `t_efectivo_s` between runs; G11 (c) requires all channels in
  both waveforms; G11 (d) becomes diagnostic; validation generator with persistent inventory and verified restoration.
- **v1.9** (24 Oct): code correction of the expected G10b population (F3 initiators); no criterion changes.
- **v1.10** (27 Oct 2026, English repository): no criterion or threshold changes. G8 package paths renamed to the
  English file names; G8 accepts each source of the integral manifest either as the original file or as its English
  translation recorded in `provenance/translation_map.json`; the validation generator accepts the campaign generator
  in either version.

The DFIG recalibration experiments for a second dataset version (`calibrar_dfig_ninebus.py`, plans and
`regenerar_v2_ninebus.py`) were not adopted for the paper; they are kept in the branch `archive/es-2026-10`.

# Pipeline (stages 2-7)

Flat folder on purpose: copy all `*.py` files into the PowerFactory Python folder
(`<PowerFactory 2021 SP2>\Python\3.9\`) and run them from there. Several scripts load the definitions section of
another script from the same folder (everything above the line `# ---...--- principal`), and all of them write their
outputs in subfolders next to the scripts. Do not edit or remove those marker lines.

| Interpreter | Scripts |
|---|---|
| `py -3.9` (PowerFactory closed) | `inventory_ninebus_emt.py`, `adapt_ninebus_50hz.py`, `set_line_lengths_z0.py`, `validate_wind_farm.py`, `validate_emt_setup.py`, `grid_scenario.py`, `compare_faults_with_reference.py`, `fit_crowbar_rule.py`, `apply_fitted_parameters.py`, `generate_reference_pilot.py`, `generate_event_matrix.py`, `generate_network_variants.py` |
| plain Python | `fit_farm_power.py`, `compare_pilot_with_reference.py`, `reference_relay.py`, `analyze_event_matrix.py` |

The execution order, inputs and outputs are in `docs/methodology.md`. Settings at the top of each script (project
name, profile, `DRY_RUN`, `RESTAURAR`, paths) are kept as they were for the paper runs; the adaptation scripts were
already applied to the project, so set `DRY_RUN = True` before running them again.

Script names in English and the original names (as they appear in some log files and in the records):

| English | Original |
|---|---|
| `inventory_ninebus_emt.py` | `inventario_9barras_emt.py` |
| `adapt_ninebus_50hz.py` | `ajustar_ninebus_50hz_bera.py` |
| `set_line_lengths_z0.py` | `ajustar_ninebus_z0_longitudes.py` |
| `validate_wind_farm.py` | `validar_parque_ninebus.py` |
| `validate_emt_setup.py` | `validar_ninebus_emt.py` |
| `fit_farm_power.py` | `calibrar_potencia_bera.py` |
| `grid_scenario.py` | `escenario_red_ninebus.py` |
| `compare_faults_with_reference.py` | `fallas_bera_ninebus.py` |
| `fit_crowbar_rule.py` | `probar_crowbar_unico_ninebus.py` |
| `apply_fitted_parameters.py` | `aplicar_calibracion_ninebus.py` |
| `generate_reference_pilot.py` | `generar_piloto_ninebus.py` |
| `generate_event_matrix.py` | `generar_matriz_z3_ninebus.py` |
| `generate_network_variants.py` | `generar_matriz_red_ninebus.py` |
| `compare_pilot_with_reference.py` | `comparar_matriz_bera.py` |
| `reference_relay.py` | `rx_piloto_ninebus.py` |
| `analyze_event_matrix.py` | `analizar_matriz_z3_ninebus.py` |
| `labels.py` | *(new in v1.1)* data label standardization and backward-compatible alias resolution |

"""Builds verification/verification_criteria.json (v2.0) from criteria_history/criterios_certificacion_v1.10.json
with English keys, identical numerical thresholds, and a key_map v1.10 -> v2.0.
"""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent.parent
    v110_p = root / "verification" / "criteria_history" / "criterios_certificacion_v1.10.json"
    if not v110_p.exists():
        v110_p = root / "verification" / "criterios_certificacion.json"
    v110 = json.loads(v110_p.read_text(encoding="utf-8"))

    gate_map = {
        "G1_integridad": "G1_integrity",
        "G2_cobertura": "G2_coverage",
        "G3_sanidad": "G3_sanity",
        "G4_respuesta_conocida": "G4_known_response",
        "G5_convergencia": "G5_convergence",
        "G6_pares": "G6_pairs",
        "G7_referencia_bera": "G7_bera_reference",
        "G8_reproducibilidad": "G8_reproducibility",
        "G9_revision_independiente": "G9_independent_review",
        "G10_eventos_y_medida": "G10_events_and_measurement",
        "G11_resimulacion_eventos": "G11_event_resimulation",
    }

    subkey_map = {
        # G1
        "manifiesto": "manifest",
        "faltantes_max": "max_missing",
        "distintos_max": "max_different",
        "archivos_min": "min_files",
        # G2
        "familias_esperadas": "expected_families",
        "campos_pareados": "paired_fields",
        "errores_emt_max": "max_emt_errors",
        "definiciones": "definitions",
        "contextos": "contexts",
        "casos_totales": "total_cases",
        # G3
        "no_finitos_permitidos": "allowed_non_finites",
        "max_error_malla_ciclos": "max_grid_error_cycles",
        "prefalla_ventana_ciclos": "prefault_window_cycles",
        "prefalla_variacion_V1_max_pct": "max_prefault_v1_variation_pct",
        "evento_cambio_rms_min_pct": "min_event_change_rms_pct",
        "ventana_min_ciclos": "min_window_cycles",
        "fases_coincidencia_min_pct": "min_phase_agreement_pct",
        "evento_excluir_si_estres_contiene": "exclude_event_if_stress_contains",
        "prefalla_guarda_inicio_ciclos": "prefault_start_guard_cycles",
        "ventanas_criticas": "critical_windows",
        "canales_exentos": "exempt_channels",
        "fases_no_verificables_permitidos": "allowed_non_verifiable_phases",
        # G4
        "rf_max_ohm": "max_rf_ohm",
        "falla_propia_linea_tol_pct_ZL": "line_own_fault_tol_pct_zl",
        "infeed_tol_pct_Z": "infeed_tol_pct_z",
        "infeed_linea": "infeed_line",
        "infeed_rele": "infeed_relay",
        "ventana_F1_ciclos": "f1_window_cycles",
        "ventana_F2_ciclos": "f2_window_cycles",
        "subventanas_diagnostico": "diagnostic_subwindows",
        # G5
        "ventana_ciclos": "window_cycles",
        "prefalla_tol_pct": "prefault_tol_pct",
        "dfasor_max_pct": "max_phasor_diff_pct",
        "dZ_rms_max_pct": "dz_rms_max_pct",
        "dZ_max_max_pct": "dz_max_max_pct",
        "banda_frontera_pct_alcance": "reach_boundary_band_pct",
        "reles": "relays",
        "carpetas": "folders",
        "comparaciones_requeridas": "required_comparisons",
        "centinelas": "sentinels",
        "pasos": "steps",
        "casos": "cases",
        "carpeta": "folder",
        "piso_fasor_rel_prefalla": "rel_prefault_phasor_floor",
        "cobertura_min_frac": "min_coverage_frac",
        "columna_tiempo_nativo": "native_time_column",
        "cota_interp_max_rel": "max_interpolation_bound_rel",
        "evidencia_temporal_nota": "temporal_evidence_note",
        # G6
        "P_tol_pct": "p_tol_pct",
        "P_tol_MW": "p_tol_mw",
        "Q_tol_pct_S": "q_tol_pct_s",
        "Q_tol_Mvar": "q_tol_mvar",
        "V1_tol_pct": "v1_tol_pct",
        # G7
        "cifras_paper": "paper_figures",
        # G8
        "casos_por_red": "cases_per_network",
        "tol_numerica": "numerical_tol",
        "integral": "integral",
        "fuentes_min": "min_sources",
        "tests_min": "min_tests",
        "paquete": "package",
        # G9
        "revisor": "reviewer",
        "fecha": "date",
        "alcance": "scope",
        "resultado": "result",
        "acta": "minutes",
        # G10
        "a_residuo_max_frac": "a_max_residual_frac",
        "a_nota": "a_note",
        "a_perdidas_min_frac": "a_min_losses_frac",
        "a_corriente_min_kA": "a_min_current_ka",
        "b_tol_frac_linea": "b_tol_line_frac",
        "b_nota": "b_note",
        "lineas": "lines",
        # G11
        "plan": "plan",
        "a_nota": "a_note",
        "b_nota": "b_note",
        "b_sin_corriente_esperada": "b_no_expected_current",
        "c_repro_tol_rel": "c_repro_rel_tol",
        "c_nota": "c_note",
        "d_ventana_ciclos": "d_window_cycles",
        "d_reles_por_ubicacion": "d_relays_by_location",
        "d_informativo": "d_informative",
        "d_nota": "d_note",
        "d_tol_rel": "d_rel_tol",
        "d_informativo_todo": "d_informative_all",
        "nota": "note",
    }

    key_map = {}
    v20 = {
        "version": "2.0",
        "date_frozen": "2026-10-27",
        "note": "Verification criteria v2.0 with standardized English labels, identical thresholds as v1.10, and key_map.",
        "key_map": key_map
    }

    # Translate gates
    for g_es, g_en in gate_map.items():
        key_map[g_es] = g_en
        if g_es not in v110:
            continue
        v20[g_en] = {}
        # Also keep g_es alias inside v20 or map it so either lookup works
        for sub_es, val in v110[g_es].items():
            sub_en = subkey_map.get(sub_es, sub_es)
            key_map[f"{g_es}.{sub_es}"] = f"{g_en}.{sub_en}"
            # translate value if needed (e.g. paths, network names, family names)
            if isinstance(val, dict):
                translated_dict = {}
                for k_d, v_d in val.items():
                    k_tr = k_d.replace("F1_FALLA", "F1_FAULT").replace("F2_Z3_SOSTENIDA", "F2_SUSTAINED_ZONE3_FAULT") \
                               .replace("F3_OSCILACION", "F3_SWING").replace("F4_FALLA_EN_OSC", "F4_FAULT_DURING_SWING") \
                               .replace("F5_CARGA", "F5_LOAD_STRESS").replace("F6_TENSION", "F6_VOLTAGE_STRESS") \
                               .replace("F7_FALLA_EN_ESTRES", "F7_FAULT_DURING_STRESS").replace("F8_CONTINGENCIA", "F8_CONTINGENCY") \
                               .replace("F9_MANIOBRA", "F9_SWITCHING").replace("RED_DEBIL", "WEAK_GRID").replace("DESPLAZA", "G1_DISPLACED")
                    if isinstance(v_d, list):
                        v_d_tr = [x.replace("SIN_PARQUE_", "NO_FARM_").replace("SIN_PARQUE", "NO_FARM") if isinstance(x, str) else x for x in v_d]
                        translated_dict[k_tr] = v_d_tr
                    else:
                        translated_dict[k_tr] = v_d
                v20[g_en][sub_en] = translated_dict
                v20[g_en][sub_es] = translated_dict
            elif isinstance(val, list):
                translated_list = []
                for item in val:
                    if isinstance(item, str):
                        it_tr = item.replace("F1_FALLA", "F1_FAULT").replace("falla", "fault").replace("falla_ini", "fault_initiator") \
                                    .replace("RED_DEBIL", "WEAK_GRID").replace("DESPLAZA", "G1_DISPLACED") \
                                    .replace("SIN_PARQUE_", "NO_FARM_").replace("SIN_PARQUE", "NO_FARM")
                        translated_list.append(it_tr)
                    else:
                        translated_list.append(item)
                if sub_es == "campos_pareados":
                    translated_list = ["fault_type", "fault_resistance_ohm", "fault_element", "fault_position_pct", "fault_position_measured_from"]
                v20[g_en][sub_en] = translated_list
                v20[g_en][sub_es] = translated_list
            elif isinstance(val, str):
                v_tr = val.replace("piloto_ninebus", "reference_pilot").replace("matriz_z3_ninebus", "campaign_base")
                v20[g_en][sub_en] = v_tr
                v20[g_en][sub_es] = v_tr
            else:
                v20[g_en][sub_en] = val
                v20[g_en][sub_es] = val

    # Also keep gate aliases so crit["G1_integridad"] or crit["G1_integrity"] both return the gate dict
    for g_es, g_en in gate_map.items():
        v20[g_es] = v20[g_en]

    out_p = root / "verification" / "verification_criteria.json"
    out_p.write_text(json.dumps(v20, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Generated {out_p} with {len(key_map)} mapped keys.")


if __name__ == "__main__":
    main()

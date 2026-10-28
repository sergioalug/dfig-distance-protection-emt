"""Builds English versions of the case indices of the dataset (column names and categorical values), without touching
the original files. The original Spanish indices remain the reference used by the code; the English copies are for
readers of the dataset. See docs/data_dictionary.md.

    python tools/build_english_index.py --base "<folder with matriz_z3_ninebus, matriz_z3_ninebus_red, piloto_ninebus>"
           [--reference "<bera_consolidado folder>"] [--out <output folder>] [--hash-files]

Writes, for each index found, <name>_en.csv in --out (default: <base>/english_index) and data_manifest.json with the
SHA-256 of every original index, of its English copy and (with --hash-files) of every waveform file listed in it.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd

# ----------------------------------------------------------------------------- campaign indices (indice_matriz.csv)
COLUMNS_MATRIX = {
    "id": "case_id", "variante": "source_variant", "viento_ms": "wind_speed_ms", "familia": "family",
    "clase": "event_class", "archivo": "file", "t_evento_s": "t_event_s", "t_ultimo_evento_s": "t_last_event_s",
    "tstop_s": "t_stop_s", "n_ciclo": "samples_per_cycle", "falla_ubic": "fault_location",
    "falla_linea_barra": "fault_element", "falla_pct": "fault_position_pct",
    "falla_pct_desde": "fault_position_measured_from", "region_DR29": "region_wrt_DR2p9", "falla_tipo": "fault_type",
    "falla_rf_ohm": "fault_resistance_ohm", "falla_dur_s": "fault_duration_s", "t_falla2_s": "t_second_event_s",
    "osc_inicio": "swing_initiator_location", "osc_despeje_ciclos": "swing_initiator_clearing_cycles",
    "osc_modo": "swing_initiator_clearing_mode", "osc_estado": "stability_state",
    "osc_dang_max_deg": "max_rotor_angle_separation_deg", "cargas": "loads", "fac_p": "load_p_factor",
    "fac_q": "load_q_factor", "pasos": "stress_steps", "dt_pasos_s": "stress_step_interval_s",
    "linea_fuera": "line_out_of_service", "contingencia": "contingency", "estres": "stress_type",
    "crowbar_ms": "crowbar_active_ms", "errores_emt": "emt_errors", "seg_computo": "compute_time_s",
    "perfil": "profile", "red": "network_variant", "scr_bus9": "scr_bus9", "scr_bus2p": "scr_bus2p",
    "g1_sn_mva": "g1_rated_mva", "inercia_mws": "synchronous_inertia_mws", "ajustes_dfig": "dfig_setting_changes",
}
VALUES_MATRIX = {
    "variante": {"DFIG": "DFIG", "SYNC_EQ": "SYNC_EQ", "SIN_PARQUE": "NO_FARM"},
    "familia": {"F1_FALLA": "F1_FAULT", "F2_Z3_SOSTENIDA": "F2_SUSTAINED_ZONE3_FAULT", "F3_OSCILACION": "F3_SWING",
                "F4_FALLA_EN_OSC": "F4_FAULT_DURING_SWING", "F5_CARGA": "F5_LOAD_STRESS", "F6_TENSION": "F6_VOLTAGE_STRESS",
                "F7_FALLA_EN_ESTRES": "F7_FAULT_DURING_STRESS", "F8_CONTINGENCIA": "F8_CONTINGENCY",
                "F9_MANIOBRA": "F9_SWITCHING"},
    "clase": {"falla": "fault", "no_falla": "no_fault"},
    "region_DR29": {"inversa": "reverse", "interna": "internal", "directa": "forward", "remota": "remote"},
    "osc_modo": {"abre_linea": "line_opened", "quita_falla": "fault_removed"},
    "osc_estado": {"estable": "stable", "inestable": "unstable"},
    "estres": {"carga": "load", "tension": "voltage"},
    "perfil": {"PRUEBA": "TEST", "REDUCIDO": "REDUCED", "COMPLETO": "FULL", "PAPER_RED": "PAPER_NETWORKS"},
    "red": {"BASE": "BASE", "RED_DEBIL": "WEAK_GRID", "DESPLAZA": "G1_DISPLACED"},
}
PREFIX_MATRIX = {"contingencia": {"gen ": "generator ", "lin ": "line "}}

# ----------------------------------------------------------------------------- pilot index (indice_piloto.csv)
COLUMNS_PILOT = {
    "id": "case_id", "viento_ms": "wind_speed_ms", "ubicacion": "location", "tipo": "fault_type",
    "k": "inception_index", "angulo_real_deg": "point_on_wave_deg", "conexion": "transformer_connection",
    "rf_ohm": "fault_resistance_ohm", "t_falla_s": "t_fault_s", "fase_ia_ds_deg": "reference_ia_phase_deg",
    "archivo_dataset": "reference_file", "id_dataset": "reference_id", "crowbar_ms": "crowbar_active_ms",
    "errores_emt": "emt_errors", "err_I1_pct": "err_I1_pct", "err_I2_pct": "err_I2_pct", "err_I0_pct": "err_I0_pct",
    "err_pico_pct": "err_peak_pct", "csv": "file",
}

# ----------------------------------------------------------------------------- reference dataset (etiquetas.csv)
COLUMNS_REFERENCE = {
    "id": "case_id", "conjunto": "set", "fila": "row", "snr_db": "snr_db", "clase": "event_class", "evento": "event",
    "tipo": "fault_type", "tierra": "ground", "rf_ohm": "fault_resistance_ohm", "k": "inception_index",
    "t_evento_ms": "t_event_ms", "angulo_readme_deg": "angle_readme_label_deg", "angulo_real_deg": "point_on_wave_deg",
    "viento_ms": "wind_speed_ms", "conexion": "transformer_connection", "ubicacion": "location", "region": "region",
    "barra_nombre": "switching_bus_label", "gen_bus2": "bus2_generator", "grupo_potencia": "power_group",
    "angulo_pos": "switching_angle_index", "potencia_nivel": "power_level", "excluir": "excluded",
    "motivo_exclusion": "exclusion_reason", "problema_lectura": "read_problem", "grupo": "group",
    "indice": "run_index", "archivo": "file", "ruta_original": "original_path",
}
VALUES_REFERENCE = {
    "conjunto": {"limpio": "clean", "ruido20": "noise_20dB", "ruido30": "noise_30dB"},
    "clase": {"falla": "fault", "maniobra": "switching"},
    "evento": {"falla": "fault", "cap": "capacitor", "load": "load"},
    "region": {"inversa": "reverse", "interna": "internal", "directa": "forward"},
    "gen_bus2": {"conectado": "connected", "abierto": "open"},
    "motivo_exclusion": {"grupo anomalo 9bus_8ms_loc61 (malla incompleta)":
                         "anomalous group 9bus_8ms_loc61 (incomplete grid)",
                         "sin etiqueta por nombre": "no label by file name"},
}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def translate(df: pd.DataFrame, columns: dict, values: dict, prefixes: dict | None = None) -> pd.DataFrame:
    out = df.copy()
    unknown = {}
    for col, mapping in values.items():
        if col in out:
            v = out[col]
            seen = set(v.dropna().astype(str).unique())
            unknown[col] = sorted(seen - set(mapping))
            out[col] = v.map(lambda x: mapping.get(x, x) if isinstance(x, str) else x)
    for col, pref in (prefixes or {}).items():
        if col in out:
            def f(x):
                if isinstance(x, str):
                    for a, b in pref.items():
                        if x.startswith(a):
                            return b + x[len(a):]
                return x
            out[col] = out[col].map(f)
    missing = [c for c in out.columns if c not in columns]
    out = out.rename(columns=columns)
    if "file" in out:
        out["file_posix"] = out["file"].astype(str).str.replace("\\", "/", regex=False)
    return out, {k: v for k, v in unknown.items() if v}, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--reference", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--hash-files", action="store_true")
    a = ap.parse_args()
    out = a.out or a.base / "english_index"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(a.base / "matriz_z3_ninebus" / "indice_matriz.csv", "campaign_BASE", COLUMNS_MATRIX, VALUES_MATRIX, PREFIX_MATRIX)]
    for net in ("RED_DEBIL", "DESPLAZA"):
        jobs.append((a.base / "matriz_z3_ninebus_red" / net / "indice_matriz.csv", "campaign_" + net,
                     COLUMNS_MATRIX, VALUES_MATRIX, PREFIX_MATRIX))
    jobs.append((a.base / "piloto_ninebus" / "indice_piloto.csv", "pilot", COLUMNS_PILOT, {}, None))
    if a.reference:
        jobs.append((a.reference / "etiquetas.csv", "reference_labels", COLUMNS_REFERENCE, VALUES_REFERENCE, None))
    man = dict(created=time.strftime("%Y-%m-%d %H:%M:%S"), tool="tools/build_english_index.py", indices={})
    problems = 0
    for src, name, cols, vals, pref in jobs:
        if not src.exists():
            print("missing (skipped):", src)
            continue
        df = pd.read_csv(src, low_memory=False)
        en, unknown, missing = translate(df, cols, vals, pref)
        dst = out / f"{name}_index_en.csv"
        en.to_csv(dst, index=False)
        entry = dict(original=str(src), original_sha256=sha256(src), english=dst.name, english_sha256=sha256(dst),
                     rows=len(df), columns_without_translation=missing, unmapped_values=unknown)
        if unknown or missing:
            problems += 1
            print("  !! %s: unmapped values %s ; columns without translation %s" % (name, unknown, missing))
        if a.hash_files and "file" in en:
            root = src.parent
            hashes, absent = {}, []
            for rel in en["file_posix"].dropna().unique():
                p = root / rel
                if p.exists():
                    hashes[rel] = sha256(p)
                else:
                    absent.append(rel)
            entry["files_sha256"], entry["files_missing"] = hashes, absent
        man["indices"][name] = entry
        print("%-22s %6d rows -> %s" % (name, len(df), dst))
    (out / "data_manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
    print("manifest:", out / "data_manifest.json")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()

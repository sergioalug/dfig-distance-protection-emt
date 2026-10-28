"""Builds pipeline/labels.py from tools/vocabulary.json."""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent.parent
    vocab_p = root / "tools" / "vocabulary.json"
    if not vocab_p.exists():
        vocab_p = Path(r"D:\Dataset\msc_dapds_v1.1_handoff\vocabulary.json")
    V = json.loads(vocab_p.read_text(encoding="utf-8"))

    # Resolve @references in values
    for col, m in list(V["values"].items()):
        if isinstance(m, str) and m.startswith("@"):
            V["values"][col] = V[m[1:]]

    # Build EN and ES
    EN = {}
    ES = {}
    for sec in ("folders", "networks", "variants", "families", "files",
                "index_columns", "pilot_columns", "reference_columns",
                "output_columns_known", "waveform_columns",
                "relay_verdicts", "phase_methods", "gate_states",
                "global_states", "data_status_values", "settings_values", "cli_keywords"):
        for k, v in V.get(sec, {}).items():
            if k.startswith("_about") or k.startswith("_note") or k == v:
                continue
            EN[k] = v
            ES.setdefault(v, k)

    for col, m in V["values"].items():
        if isinstance(m, dict):
            for k, v in m.items():
                if k.startswith("@") or k.startswith("_about") or k.startswith("_note") or k == v:
                    continue
                EN[k] = v
                ES.setdefault(v, k)

    # Columns map: old -> new
    COLUMNS = {}
    for sec in ("index_columns", "pilot_columns", "reference_columns", "output_columns_known", "waveform_columns"):
        for k, v in V.get(sec, {}).items():
            if not k.startswith("_about") and not k.startswith("_note"):
                COLUMNS[k] = v

    # Values map by English column name: {col_en: {val_es: val_en}}
    VALUES = {}
    for col_es, m in V["values"].items():
        if isinstance(m, dict):
            col_en = COLUMNS.get(col_es, col_es)
            val_map = {}
            for k, v in m.items():
                if not k.startswith("@") and not k.startswith("_") and k != v:
                    val_map[k] = v
            if val_map:
                VALUES[col_en] = val_map

    # Also add verdicts, methods, states to values map
    scalar_values = {}
    for sec in ("relay_verdicts", "phase_methods", "gate_states", "global_states", "data_status_values"):
        for k, v in V.get(sec, {}).items():
            if not k.startswith("_") and k != v:
                scalar_values[k] = v

    code = f'''"""Data label standardization and alias resolution for dapds v1.1.

Generated automatically by tools/build_labels.py from vocabulary.json.
Compatible with Python >= 3.9 without heavy third-party dependencies.
"""
from pathlib import Path

VERSION = "1.0"

EN = {json.dumps(EN, indent=1, ensure_ascii=False)}

ES = {json.dumps(ES, indent=1, ensure_ascii=False)}

COLUMNS = {json.dumps(COLUMNS, indent=1, ensure_ascii=False)}

VALUES = {json.dumps(VALUES, indent=1, ensure_ascii=False)}

SCALAR_VALUES = {json.dumps(scalar_values, indent=1, ensure_ascii=False)}


def translate_component(name):
    """Translates a single folder, network, variant, family, or file name to English."""
    return EN.get(name, name)


def translate_path(p, target="en"):
    """Translates path tokens in a path string to English or Spanish."""
    if not isinstance(p, str):
        return p
    mapping = ES if str(target).lower() in ("es", "spanish") else EN
    parts = str(p).replace("\\\\", "/").split("/")
    out = [mapping.get(c, c) for c in parts]
    return "/".join(out) if "/" in str(p) or "\\\\" not in str(p) else "\\\\".join(out)


def find(folder, *names):
    """Returns the first existing Path in folder, testing English name then Spanish alias."""
    f = Path(folder)
    for name in names:
        en_name = EN.get(name, name)
        p_en = f / en_name
        if p_en.exists():
            return p_en
        es_name = ES.get(name, name)
        p_es = f / es_name
        if p_es.exists():
            return p_es
        p_orig = f / name
        if p_orig.exists():
            return p_orig
    first = names[0] if names else ""
    return f / EN.get(first, first)


def normalize(df, kind=None):
    """Normalizes a DataFrame from legacy Spanish column names/values to v1.1 English."""
    if df is None:
        return None
    if getattr(df, "empty", False):
        return df.copy()
    out = df.copy()
    # 1. Rename columns
    renames = {{}}
    drop_cols = []
    for c in out.columns:
        if c in COLUMNS:
            target = COLUMNS[c]
            if target == c:
                continue
            if target in out.columns:
                drop_cols.append(c)
            else:
                renames[c] = target
    if drop_cols:
        out = out.drop(columns=drop_cols)
    if renames:
        out = out.rename(columns=renames)

    # 2. Translate categorical values
    for c in out.columns:
        s = out[c]
        if getattr(s, "dtype", None) != object and str(getattr(s, "dtype", "")) not in ("str", "string"):
            continue
        val_map = VALUES.get(c)
        if val_map:
            out[c] = s.map(lambda x, m=val_map: m.get(x, x) if isinstance(x, str) else x)
        elif c == "contingency":
            def _map_ctg(x):
                if isinstance(x, str):
                    if x.startswith("gen "):
                        return "generator " + x[4:]
                    if x.startswith("lin "):
                        return "line " + x[4:]
                return x
            out[c] = s.map(_map_ctg)
        elif c in ("state", "data_state", "verdict", "phase_method", "result"):
            out[c] = s.map(lambda x, m=SCALAR_VALUES: m.get(x, x) if isinstance(x, str) else x)
        elif c in ("file", "reference_file", "original_path", "path", "evidence"):
            out[c] = s.map(lambda x: translate_path(x) if isinstance(x, str) else x)

    return out


def read_index(folder):
    """Reads case_index.csv or indice_matriz.csv from folder and returns clean English columns/values."""
    import pandas as pd
    p = find(folder, "case_index.csv", "indice_matriz.csv")
    df = pd.read_csv(p, low_memory=False)
    return normalize(df, kind="index")


def waveform_time_column(df):
    """Returns the time column name: 't_cycles' if present, or 't_ciclos' (alias)."""
    if "t_cycles" in df.columns:
        return "t_cycles"
    if "t_ciclos" in df.columns:
        return "t_ciclos"
    raise KeyError("Neither 't_cycles' nor 't_ciclos' found in dataframe columns")
'''
    target = root / "pipeline" / "labels.py"
    target.write_text(code, encoding="utf-8")
    print(f"Generated {target} ({len(code)} bytes, {len(EN)} EN terms, {len(COLUMNS)} columns)")


if __name__ == "__main__":
    main()

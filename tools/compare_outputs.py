"""Equivalence check between a v1.0 output table (Spanish labels) and the v1.1 table (English labels).

The old table is translated with the vocabulary (column names, categorical values, path-like columns, verdicts,
states), then both are sorted by the key columns and compared cell by cell: numbers with an absolute+relative
tolerance (NaN == NaN), text exactly.

    py -3.14 compare_outputs.py OLD.csv[.gz] NEW.csv[.gz] --vocab vocabulary.json --keys network_variant,file,relay
           [--rtol 1e-9] [--atol 1e-12] [--map-columns extra_map.json]
    py -3.14 compare_outputs.py --dir OLD_FOLDER NEW_FOLDER --vocab vocabulary.json --keys ...   (pairs files by the
           vocabulary file map; files without a pair are reported)

Exit code 0 only if every compared table is identical within tolerance.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def load_vocab(p, extra=None):
    V = json.loads(Path(p).read_text(encoding="utf-8"))
    for col, m in list(V["values"].items()):
        if isinstance(m, str) and m.startswith("@"):
            V["values"][col] = V[m[1:]]
    cols = {}
    for sec in ("index_columns", "pilot_columns", "reference_columns", "output_columns_known", "waveform_columns"):
        cols.update({k: v for k, v in V.get(sec, {}).items() if not k.startswith("_")})
    if extra:
        cols.update(json.loads(Path(extra).read_text(encoding="utf-8")))
    scalar = {}
    for sec in ("relay_verdicts", "phase_methods", "gate_states", "global_states", "data_status_values",
                "networks", "variants", "families"):
        scalar.update(V.get(sec, {}))
    return V, cols, scalar


def translate_path(x, V):
    parts = str(x).replace("\\", "/").split("/")
    out = []
    for c in parts:
        for sec in ("folders", "networks", "variants", "families", "files"):
            if c in V[sec]:
                c = V[sec][c]
                break
        out.append(c)
    return "/".join(out)


def translate_old(df, V, cols, scalar):
    out = df.copy()
    for c in out.columns:
        s = out[c]
        if s.dtype != object and str(s.dtype) not in ("str", "string"):
            continue
        m = V["values"].get(c)
        def f(x, m=m):
            if not isinstance(x, str):
                return x
            if m and "@prefix" in m:
                for a, b in m["@prefix"].items():
                    if x.startswith(a):
                        return b + x[len(a):]
            if m and x in m:
                return m[x]
            if x in scalar:
                return scalar[x]
            if "/" in x or "\\" in x or x.endswith((".csv", ".gz", ".json")):
                return translate_path(x, V)
            return x
        out[c] = s.map(f)
    return out.rename(columns=cols)


def read(p):
    return pd.read_csv(p, low_memory=False)


def compare(old, new, V, cols, scalar, keys, rtol, atol):
    o = translate_old(read(old), V, cols, scalar)
    n = read(new)
    rep = dict(old=str(old), new=str(new), rows_old=len(o), rows_new=len(n))
    miss_cols = sorted(set(o.columns) ^ set(n.columns))
    if miss_cols:
        rep["columns_only_in_one"] = miss_cols
    common = [c for c in o.columns if c in n.columns]
    keys = [k for k in keys if k in common] or common
    o = o[common].sort_values(keys, kind="mergesort").reset_index(drop=True)
    n = n[common].sort_values(keys, kind="mergesort").reset_index(drop=True)
    if len(o) != len(n):
        rep["status"] = "DIFFERENT ROW COUNT"
        return rep
    diffs = {}
    for c in common:
        a, b = o[c], n[c]
        an, bn = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
        if an.notna().sum() == a.notna().sum() and bn.notna().sum() == b.notna().sum() and a.notna().any():
            bad = ~(np.isclose(an, bn, rtol=rtol, atol=atol, equal_nan=True))
        else:
            sa, sb = a.astype(str), b.astype(str)
            if c in ("file", "reference_file", "original_path", "path", "archivo") or (sa.str.contains(r"[\\/]").any() and sb.str.contains(r"[\\/]").any()):
                sa = sa.str.replace("\\", "/", regex=False)
                sb = sb.str.replace("\\", "/", regex=False)
            bad = ~((sa == sb) | (a.isna() & b.isna()))
        if int(bad.sum()):
            i = int(np.flatnonzero(bad.to_numpy())[0])
            diffs[c] = dict(n=int(bad.sum()), example=[str(a.iloc[i]), str(b.iloc[i])])
    rep["status"] = "IDENTICAL" if not diffs and not miss_cols else "DIFFERENT"
    if diffs:
        rep["differences"] = diffs
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--vocab", type=Path, required=True)
    ap.add_argument("--keys", default="")
    ap.add_argument("--rtol", type=float, default=1e-9)
    ap.add_argument("--atol", type=float, default=1e-12)
    ap.add_argument("--map-columns", type=Path, default=None, help="JSON {old_column: new_column} not in the vocabulary")
    ap.add_argument("--dir", action="store_true", help="compare all CSV files of two folders")
    a = ap.parse_args()
    V, cols, scalar = load_vocab(a.vocab, a.map_columns)
    keys = [k for k in a.keys.split(",") if k]
    pairs = []
    if a.dir:
        for p in sorted(a.old.rglob("*.csv*")):
            rel = p.relative_to(a.old)
            q = a.new / translate_path(rel, V)
            pairs.append((p, q))
    else:
        pairs = [(a.old, a.new)]
    bad = 0
    for p, q in pairs:
        if not q.exists():
            print(json.dumps(dict(old=str(p), status="NO PAIR", expected=str(q))))
            bad += 1
            continue
        r = compare(p, q, V, cols, scalar, keys, a.rtol, a.atol)
        bad += r["status"] != "IDENTICAL"
        print(json.dumps(r, ensure_ascii=False))
    print(f"{len(pairs)} tables, {bad} not identical")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

"""Inventory of the column names and small categorical values of every CSV/CSV.GZ output under one or more folders,
to complete vocabulary.json. Reads at most --rows rows per file and one waveform per folder.

    py -3.14 dump_headers.py "<PF Python 3.9 folder>" "D:\\Dataset\\auditoria_z3_2026-10-14\\reprocesado_integral_v1"
           "D:\\Dataset\\certificacion\\<last run>" --out headers.json
"""
import argparse
import json
from pathlib import Path

import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=Path("headers.json"))
    ap.add_argument("--rows", type=int, default=20000)
    ap.add_argument("--max-values", type=int, default=40)
    a = ap.parse_args()
    out, seen_dirs = {}, set()
    for root in a.folders:
        for p in sorted(list(root.rglob("*.csv")) + list(root.rglob("*.csv.gz"))):
            if p.name.endswith(".csv.gz") and p.parent in seen_dirs and "indice" not in p.name:
                continue                                  # one waveform per folder is enough
            seen_dirs.add(p.parent)
            try:
                df = pd.read_csv(p, nrows=a.rows, low_memory=False)
            except Exception as e:
                out[str(p)] = {"error": repr(e)}
                continue
            cols = {}
            for c in df.columns:
                s = df[c].dropna()
                if s.dtype == object or str(s.dtype) in ("str", "string"):
                    u = s.astype(str).unique()
                    cols[c] = sorted(u)[: a.max_values] if len(u) <= a.max_values else f"<{len(u)} distinct text values>"
                else:
                    cols[c] = str(s.dtype)
            out[str(p)] = cols
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(len(out), "files ->", a.out)


if __name__ == "__main__":
    main()

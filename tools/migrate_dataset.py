"""Migrates the published records to the English layout of v1.1 WITHOUT modifying the original files.

Waveform and signal files are hard-linked (same volume, no extra space) or copied to their new path; their content is
not touched, so their SHA-256 stays equal to the manifest of 14 October 2026. Indices are rewritten with English column
names and values. A migration map (old path, new path, size, SHA-256) is written for traceability.

    py -3.14 migrate_dataset.py --src "<PowerFactory Python 3.9 folder>" --dst "D:\\Dataset\\dataset_v1.1_en"
           --vocab vocabulary.json [--reference "D:\\Dataset\\bera_consolidado"] [--mode link|copy] [--hash] [--dry-run]

Exit code 0 only if every file listed in the indices was found and migrated.
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pandas as pd


def load_vocab(p):
    V = json.loads(Path(p).read_text(encoding="utf-8"))
    for col, m in list(V["values"].items()):
        if isinstance(m, str) and m.startswith("@"):
            V["values"][col] = V[m[1:]]
    return V


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def translate_component(c, V):
    for sec in ("folders", "networks", "variants", "families", "files"):
        if c in V[sec]:
            return V[sec][c]
    return c


def translate_path(rel, V):
    parts = str(rel).replace("\\", "/").split("/")
    return "/".join(translate_component(c, V) for c in parts)


def translate_value(col, v, V):
    m = V["values"].get(col)
    if not isinstance(v, str) or not m:
        return v
    if "@prefix" in m:
        for a, b in m["@prefix"].items():
            if v.startswith(a):
                return b + v[len(a):]
        return v
    return m.get(v, v)


def translate_index(df, columns, V, path_cols=()):
    out = df.copy()
    for col in out.columns:
        if col in path_cols:
            out[col] = out[col].map(lambda x: translate_path(x, V) if isinstance(x, str) else x)
        elif col in V["values"]:
            out[col] = out[col].map(lambda x, c=col: translate_value(c, x, V))
    unknown = [c for c in out.columns if c not in columns]
    return out.rename(columns=columns), unknown


def place(src, dst, mode, dry):
    if dry:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if os.path.samefile(src, dst) or (dst.stat().st_size == src.stat().st_size and mode == "copy"):
            return
        raise FileExistsError(dst)
    if mode == "link":
        os.link(src, dst)
    else:
        shutil.copy2(src, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True, help="folder holding matriz_z3_ninebus, matriz_z3_ninebus_red, piloto_ninebus")
    ap.add_argument("--dst", type=Path, required=True, help="new root (must be on the same volume for --mode link)")
    ap.add_argument("--vocab", type=Path, required=True)
    ap.add_argument("--reference", type=Path, default=None, help="bera_consolidado folder (optional)")
    ap.add_argument("--mode", choices=("link", "copy"), default="link")
    ap.add_argument("--hash", action="store_true", help="SHA-256 of every migrated file (slow, recommended once)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    V = load_vocab(a.vocab)
    rows, problems = [], []

    jobs = [("BASE", a.src / "matriz_z3_ninebus")]
    for net in ("RED_DEBIL", "DESPLAZA"):
        jobs.append((net, a.src / "matriz_z3_ninebus_red" / net))
    for net, root in jobs:
        idx = root / "indice_matriz.csv"
        if not idx.exists():
            problems.append(f"missing index {idx}")
            continue
        new_root = a.dst / translate_path(root.relative_to(a.src), V)
        df = pd.read_csv(idx, low_memory=False)
        en, unknown = translate_index(df, V["index_columns"], V, path_cols=("archivo",))
        if unknown:
            problems.append(f"{net}: index columns without translation {unknown}")
        for old_rel in df["archivo"].dropna().unique():
            src = root / str(old_rel).replace("\\", "/")
            dst = new_root / translate_path(old_rel, V)
            if not src.exists():
                problems.append(f"{net}: missing file {src}")
                continue
            place(src, dst, a.mode, a.dry_run)
            rows.append(dict(network=net, old=str(src.relative_to(a.src)), new=str(dst.relative_to(a.dst)),
                             bytes=src.stat().st_size, sha256=sha256(src) if a.hash else ""))
        if not a.dry_run:
            new_root.mkdir(parents=True, exist_ok=True)
            en.to_csv(new_root / V["files"]["indice_matriz.csv"], index=False)
        rows.append(dict(network=net, old=str(idx.relative_to(a.src)),
                         new=str((new_root / V["files"]["indice_matriz.csv"]).relative_to(a.dst)),
                         bytes=idx.stat().st_size, sha256=sha256(idx)))
        print(f"{net:10s} {len(df):5d} index rows, {df['archivo'].nunique():5d} files -> {new_root}")

    pil = a.src / "piloto_ninebus"
    if (pil / "indice_piloto.csv").exists():
        new_root = a.dst / V["folders"]["piloto_ninebus"]
        df = pd.read_csv(pil / "indice_piloto.csv")
        en, unknown = translate_index(df, V["pilot_columns"], V)
        if unknown:
            problems.append(f"pilot: columns without translation {unknown}")
        for f in df["csv"].dropna().unique():
            src = pil / f
            if not src.exists():
                problems.append(f"pilot: missing file {src}")
                continue
            place(src, new_root / f, a.mode, a.dry_run)
            rows.append(dict(network="PILOT", old=str(src.relative_to(a.src)), new=str((new_root / f).relative_to(a.dst)),
                             bytes=src.stat().st_size, sha256=sha256(src) if a.hash else ""))
        if not a.dry_run:
            new_root.mkdir(parents=True, exist_ok=True)
            en.to_csv(new_root / V["files"]["indice_piloto.csv"], index=False)
        print(f"PILOT      {len(df):5d} cases -> {new_root}")

    if a.reference:
        new_root = a.dst / V["folders"]["bera_consolidado"]
        df = pd.read_csv(a.reference / "etiquetas.csv", low_memory=False)
        en, unknown = translate_index(df, V["reference_columns"], V)
        if unknown:
            problems.append(f"reference: columns without translation {unknown}")
        for f in ("senales_limpio.npy", "senales_ruido20.npy", "senales_ruido30.npy"):
            src = a.reference / f
            if src.exists():
                place(src, new_root / V["files"][f], a.mode, a.dry_run)
                rows.append(dict(network="REFERENCE", old=str(src), new=str(new_root / V["files"][f]),
                                 bytes=src.stat().st_size, sha256=sha256(src) if a.hash else ""))
            else:
                problems.append(f"reference: missing {src}")
        if not a.dry_run:
            new_root.mkdir(parents=True, exist_ok=True)
            en.to_csv(new_root / V["files"]["etiquetas.csv"], index=False)
        print(f"REFERENCE  {len(df):5d} rows -> {new_root}")

    if not a.dry_run:
        a.dst.mkdir(parents=True, exist_ok=True)
        with open(a.dst / "migration_map.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["network", "old", "new", "bytes", "sha256"])
            w.writeheader()
            w.writerows(rows)
        (a.dst / "vocabulary.json").write_text(a.vocab.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"{len(rows)} files mapped ; {len(problems)} problems")
    for p in problems[:50]:
        print("  !!", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()

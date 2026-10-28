"""Checks that the English files of this repository are translations of the original (Spanish) files that produced the
paper results: same syntax tree once string constants are blanked, apart from the module renames in import lines and
the deliberate changes listed in provenance/translation_map.json.

    python tools/check_translation.py --original <checkout of branch archive/es-2026-10> [--repo .]

For every entry of provenance/translation_map.json it reports the SHA-256 of both files against the map (line endings
normalised to LF) and the number of structural differences (expected 0, or the number declared for files with
deliberate changes).
"""
import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path


def sha256_lf(p: Path) -> str:
    """SHA-256 with CRLF normalised to LF (git may change line endings on checkout)."""
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def code_of(p: Path) -> str:
    if p.suffix == ".ipynb":
        nb = json.loads(p.read_text(encoding="utf-8"))
        cells = ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]
        return "\n\n".join(cells)
    return p.read_text(encoding="utf-8")


def walk(a, b, path, diffs, renames):
    if type(a) is not type(b):
        diffs.append((path, type(a).__name__, type(b).__name__))
        return
    if isinstance(a, ast.AST):
        for f in a._fields:
            walk(getattr(a, f, None), getattr(b, f, None), path + "." + f, diffs, renames)
    elif isinstance(a, list):
        if len(a) != len(b):
            diffs.append((path, len(a), len(b)))
            return
        for i, (x, y) in enumerate(zip(a, b)):
            walk(x, y, "%s[%d]" % (path, i), diffs, renames)
    elif a != b:
        if isinstance(a, str) and isinstance(b, str):
            if path.endswith(".value") or renames.get(a) == b:
                return          # string constant (comment-free text) or renamed module
        diffs.append((path, a, b))


def structural_diffs(orig: str, english: str, renames: dict) -> list:
    d = []
    walk(ast.parse(orig), ast.parse(english), "module", d, renames)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--original", type=Path, required=True, help="checkout of the original (Spanish) files")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    a = ap.parse_args()
    m = json.loads((a.repo / "provenance" / "translation_map.json").read_text(encoding="utf-8"))
    renames = m.get("module_renames", {})
    bad = 0
    for e in m["files"]:
        po, pe = a.original / e["original_path"], a.repo / e["english_path"]
        status = []
        if not po.exists() or not pe.exists():
            print("MISSING  %-55s %s" % (e["english_path"], "original" if not po.exists() else "english"))
            bad += 1
            continue
        if sha256_lf(po) != e["original_sha256_lf"]:
            status.append("original sha differs from the map")
        if sha256_lf(pe) != e["english_sha256"]:
            status.append("english sha differs from the map")
        n = len(structural_diffs(code_of(po), code_of(pe), renames))
        expected = e.get("structural_diffs_expected", 0)
        if n != expected:
            status.append("structural differences %d (expected %d)" % (n, expected))
        ok = not status
        bad += not ok
        print("%s  %-55s %s" % ("OK      " if ok else "PROBLEM ", e["english_path"],
                                "; ".join(status) or ("%d declared code change(s)" % expected if expected else "")))
    print("\n%d files, %d with problems" % (len(m["files"]), bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

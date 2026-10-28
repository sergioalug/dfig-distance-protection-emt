"""Inventory and (reviewed) application of the v1.1 vocabulary to the code: Spanish data labels -> English.

Only three kinds of edits are made, each listed in the report and applied on request:
  path   - tokens of folder/file/network/variant/family names inside any string literal (outside f-string {...} fields);
  exact  - string literals whose whole value is a column name, categorical value, verdict, state or keyword;
  attr   - attribute names and keyword-argument names equal to a column name (pandas access such as T.familia,
           r.archivo, dict(archivo=...)), which change the syntax tree and therefore need review.
Docstrings are string literals and receive the path edits; comments are not touched (update them by hand).

    python relabel_code.py --repo <repo> --vocab vocabulary.json --report relabel_report.csv
    python relabel_code.py --repo <repo> --vocab vocabulary.json --apply path,exact [--include-review] [--files a.py,b.py]
    python relabel_code.py --repo <repo> --vocab vocabulary.json --apply attr --files <file>   (one file at a time)

Needs Python >= 3.12 (f-string tokens). Every applied file is re-parsed; the run stops if a file no longer parses.
Keys listed in REVIEW are skipped unless --include-review is given: they are short or generic and must be checked by
hand in the report first.
"""
import argparse
import ast
import csv
import io
import json
import re
import sys
import tokenize
from pathlib import Path

REVIEW = {"id", "k", "csv", "red", "tipo", "estado", "fila", "grupo", "indice", "region", "evento", "clase", "falla",
          "nada", "activo", "todo", "prueba", "completo", "debil", "fuerte", "carga", "tension", "post", "osc", "estres",
          "falta", "motivo", "zona", "lazo", "ventana", "archivo", "rele", "pasos", "cargas", "conexion", "tierra",
          "linea", "barra", "viento", "caso", "bytes", "error", "ok", "elemento", "ventanas", "ruta", "detalle",
          "secuencia", "etiqueta", "resultado", "titulo", "puerta",
          "BASE", "DFIG", "SYNC_EQ", "ERROR", "OK", "load", "cap"}


def load(vocab):
    V = json.loads(Path(vocab).read_text(encoding="utf-8"))
    path = {}
    for sec in ("folders", "networks", "variants", "families", "files"):
        path.update({k: v for k, v in V[sec].items() if k != v})
    exact = {}
    for sec in ("index_columns", "pilot_columns", "reference_columns", "output_columns_known", "waveform_columns",
                "relay_verdicts", "phase_methods", "gate_states", "global_states", "data_status_values",
                "settings_values", "cli_keywords"):
        for k, v in V.get(sec, {}).items():
            if k.startswith("_") or k == v:
                continue
            if k in exact and exact[k] != v:
                exact[k] = ("CONFLICT", exact[k], v) if not isinstance(exact[k], tuple) else exact[k] + (v,)
            else:
                exact[k] = v
    for col, m in V["values"].items():
        if isinstance(m, dict):
            for k, v in m.items():
                if k.startswith("@") or k.startswith("_") or k == v:
                    continue
                if k in exact and exact[k] != v:
                    exact[k] = ("CONFLICT", exact[k], v) if not isinstance(exact[k], tuple) else exact[k] + (v,)
                else:
                    exact[k] = v
    attrs = {}
    for sec in ("index_columns", "pilot_columns", "reference_columns", "output_columns_known"):
        for k, v in V.get(sec, {}).items():
            if k != v and k.isidentifier():
                attrs.setdefault(k, v)
    return path, exact, attrs


def path_regex(path):
    keys = sorted(path, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(k) for k in keys) + r")(?![A-Za-z0-9_])")


def edits_for(src, path, exact, attrs, rx):
    """list of (start, end, old, new, kind, line, review) on the source text"""
    lines = src.splitlines(keepends=True)
    off = [0]
    for l in lines:
        off.append(off[-1] + len(l))
    pos = lambda rc: off[rc[0] - 1] + rc[1]
    out = []
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    for t in toks:
        body_tokens = []
        if t.type == tokenize.STRING:
            try:
                val = ast.literal_eval(t.string)
            except Exception:
                val = None
            if isinstance(val, str) and val in exact:
                new = exact[val]
                a, b = pos(t.start), pos(t.end)
                q = t.string
                i = q.find(val)
                if i >= 0 and q.count(val) == 1:
                    out.append((a + i, a + i + len(val), val, new, "exact", t.start[0], val in REVIEW or isinstance(new, tuple)))
                continue
            body_tokens.append(t)
        elif getattr(tokenize, "FSTRING_MIDDLE", None) is not None and t.type == tokenize.FSTRING_MIDDLE:
            body_tokens.append(t)
        for bt in body_tokens:
            a = pos(bt.start)
            for m in rx.finditer(bt.string):
                k = m.group(1)
                out.append((a + m.start(1), a + m.end(1), k, path[k], "path", bt.start[0], k in REVIEW))
    tree = ast.parse(src)
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and n.attr in attrs and n.end_lineno == n.lineno:
            e = pos((n.end_lineno, n.end_col_offset))
            out.append((e - len(n.attr), e, n.attr, attrs[n.attr], "attr", n.lineno, True))
        elif isinstance(n, ast.keyword) and n.arg in attrs:
            s = pos((n.lineno, n.col_offset))
            if src[s:s + len(n.arg)] == n.arg:
                out.append((s, s + len(n.arg), n.arg, attrs[n.arg], "attr", n.lineno, True))
    return sorted(set(out))


def sources(repo, only):
    for p in sorted(repo.rglob("*.py")):
        if "tools" in p.parts or "__pycache__" in p.parts or p.name in ("labels.py", "test_labels.py"):
            continue
        if only and p.name not in only:
            continue
        yield p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", type=Path, required=True)
    ap.add_argument("--vocab", type=Path, required=True)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--apply", default="")
    ap.add_argument("--include-review", action="store_true")
    ap.add_argument("--files", default="")
    a = ap.parse_args()
    path, exact, attrs = load(a.vocab)
    conflicts = {k: v for k, v in exact.items() if isinstance(v, tuple)}
    if conflicts:
        print("vocabulary conflicts (same Spanish key, different English targets):", conflicts)
    rx = path_regex(path)
    kinds = {k for k in a.apply.split(",") if k}
    only = {f for f in a.files.split(",") if f}
    rows, changed = [], 0
    for p in sources(a.repo, only):
        src = p.read_text(encoding="utf-8")
        E = edits_for(src, path, exact, attrs, rx)
        for s, e, old, new, kind, line, rev in E:
            rows.append(dict(file=str(p.relative_to(a.repo)), line=line, kind=kind, old=old, new=new, review=int(rev)))
        sel = [x for x in E if x[4] in kinds and (a.include_review or not x[6]) and not isinstance(x[3], tuple)]
        if sel:
            new_src = src
            for s, e, old, new, *_ in sorted(sel, reverse=True):
                assert new_src[s:e] == old
                new_src = new_src[:s] + new + new_src[e:]
            ast.parse(new_src)
            p.write_text(new_src, encoding="utf-8", newline="")
            changed += 1
            print(f"{p.relative_to(a.repo)}: {len(sel)} edits applied")
    if a.report:
        with open(a.report, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["file", "line", "kind", "old", "new", "review"])
            w.writeheader()
            w.writerows(rows)
    from collections import Counter
    c = Counter((r["kind"], r["review"]) for r in rows)
    print(f"{len(rows)} candidate edits ({dict(c)}); {changed} files changed")


if __name__ == "__main__":
    main()

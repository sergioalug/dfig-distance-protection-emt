"""Freezes the verification package: writes PACKAGE_MANIFEST.json with the version and the SHA-256 of each file.
Run it after changing any file and before running the notebook or the batches:  py -3.14 package_manifest.py
The notebook compares the manifest with the files and records it in the report."""
import hashlib
import json
import re
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ARCHIVOS = ["checks.py", "validation_utils.py", "test_checks.py", "criterios_certificacion.json",
            "build_notebook.py", "Verification_Dataset_NineBus.ipynb", "generate_validation_runs.py",
            "package_manifest.py", "analyze_fine_convergence.py", "README.md"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def versiones():
    crit = json.loads((AQUI / "criterios_certificacion.json").read_text(encoding="utf-8"))["version"]
    v = {}
    for f in ("checks.py",):
        m = re.search(r'^VERSION = "([0-9.]+)"', (AQUI / f).read_text(encoding="utf-8"), re.M)
        v[f] = m.group(1) if m else None
    v["criterios_certificacion.json"] = crit
    return v


def comprobar():
    """(ok, differences) between the manifest and the current files"""
    f = AQUI / "PACKAGE_MANIFEST.json"
    if not f.exists():
        return False, ["there is no PACKAGE_MANIFEST.json"]
    m = json.loads(f.read_text(encoding="utf-8"))
    dif = [k for k, h in m["archivos"].items() if not (AQUI / k).exists() or sha(AQUI / k) != h]
    return not dif, dif


if __name__ == "__main__":
    v = versiones()
    if len(set(v.values())) != 1:
        raise SystemExit("different versions: %s" % v)
    g = re.search(r'^VERSION = "([0-9.]+)"', (AQUI / "generate_validation_runs.py").read_text(encoding="utf-8"), re.M)
    m = {"version": next(iter(v.values())), "version_generador_validacion": g.group(1) if g else None,
         "fecha": time.strftime("%Y-%m-%d %H:%M"),
         "archivos": {k: sha(AQUI / k) for k in ARCHIVOS if (AQUI / k).exists()}}
    (AQUI / "PACKAGE_MANIFEST.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print("package v%s frozen: %d files" % (m["version"], len(m["archivos"])))

# -*- coding: utf-8 -*-
"""
inventory_ninebus_emt.py        (py -3.9; READ ONLY: does not create, modify or activate projects)

Step 0 of building the IEEE 9-bus system with a DFIG farm in EMT (reproducing Ber23).
Looks for what already exists so as not to build from scratch:

  1. User projects (names) -> in case a 9-bus system already exists.
  2. 9-bus examples shipped with PowerFactory: in the database (example
     projects in the global library) and on disk (.pfd / .dz files under the
     installation folder). Patterns: nine, 9 bus, 9bus, 9-bus, wscc, anderson.
  3. DFIG wind-turbine templates in the global library (the one used in Mod(7)
     was "DIgSILENT DFIG WTG 2.0MW 50Hz"): the 60 Hz version is also searched, because
     the 9-bus system of Ber23 is 60 Hz. For each template: machine (ElmAsm), type
     (frequency, power, speed), control composite and how many blocks it has.

HOW TO RUN
  Close PowerFactory.   py -3.9 inventory_ninebus_emt.py
  See the log inventory_ninebus_emt.txt
"""
import sys, os, io, re

PF_DIR = r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2"
PF_PY = os.path.join(PF_DIR, "Python", "3.9")
for _d in (PF_PY, PF_DIR):
    if os.path.isdir(_d):
        if _d not in sys.path:
            sys.path.insert(0, _d)
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(_d)
            except Exception:
                pass
os.environ["PATH"] = PF_DIR + os.pathsep + PF_PY + os.pathsep + os.environ.get("PATH", "")

SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inventory_ninebus_emt.txt")
RE_9 = re.compile(r"nine|9[\s_\-]*bus|9[\s_\-]*barras|wscc|anderson", re.IGNORECASE)
RE_WT = re.compile(r"dfig|wtg|wind|type\s*3|doubly", re.IGNORECASE)
PROF_MAX = 7
_f = io.open(SALIDA, "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


try:
    import powerfactory
    app = powerfactory.GetApplication()
    if app is None:
        raise RuntimeError("GetApplication() returned None")
except Exception as exc:
    P("ABORTED: could not load PowerFactory: %s" % exc)
    _f.close()
    sys.exit(1)


def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def nombre(o):
    return "(None)" if o is None else str(leer(o, "loc_name", str(o)))


def clase(o):
    try:
        return o.GetClassName()
    except Exception:
        return "?"


def contenidos(o, filtro="*"):
    try:
        return list(o.GetContents(filtro) or [])
    except Exception:
        return []


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


CONTENEDORES = ("IntFolder", "IntLibrary", "IntPrjfolder", "IntTemplate", "IntUser", "IntPrj")


def recorrer(o, visitar, prof=0):
    if o is None or prof > PROF_MAX:
        return
    for h in contenidos(o):
        visitar(h, prof)
        if clase(h) in CONTENEDORES and clase(h) != "IntPrj":
            recorrer(h, visitar, prof + 1)


# ----------------------------------------------------------------------------- 1
P("=" * 90)
P("1) USER PROJECTS")
usuario = app.GetCurrentUser()
prjs = []
recorrer(usuario, lambda h, p: prjs.append(h) if clase(h) == "IntPrj" else None)
P("  %d projects" % len(prjs))
for pj in sorted(prjs, key=nombre):
    marca = "   <-- possible 9-bus system" if RE_9.search(nombre(pj)) else ""
    P("   %s%s" % (nombre(pj), marca))

# ----------------------------------------------------------------------------- 2
P("")
P("=" * 90)
P("2) 9-BUS EXAMPLES")
glib = app.GetGlobalLibrary()
P("  global library: %s" % ruta(glib))
ej = []
recorrer(glib, lambda h, p: ej.append(h) if RE_9.search(nombre(h)) else None)
raiz_db = None
try:
    raiz_db = glib.GetParent()
except Exception:
    pass
if raiz_db is not None:
    recorrer(raiz_db, lambda h, p: ej.append(h) if (RE_9.search(nombre(h)) and clase(h) == "IntPrj") else None)
vistos = set()
for h in ej:
    r = ruta(h)
    if r in vistos:
        continue
    vistos.add(r)
    P("   [%s] %s" % (clase(h), r))
if not vistos:
    P("   (nothing in the database with those names)")
P("  on disk (under %s):" % PF_DIR)
n_disco = 0
for base, dirs, archivos in os.walk(PF_DIR):
    for a in archivos:
        if a.lower().endswith((".pfd", ".dz", ".pfdz")) and (RE_9.search(a) or "example" in base.lower()):
            P("   %s  (%.1f MB)" % (os.path.join(base, a), os.path.getsize(os.path.join(base, a)) / 1e6))
            n_disco += 1
            if n_disco > 80:
                break
    if n_disco > 80:
        P("   ... (cut at 80)")
        break
if n_disco == 0:
    P("   (no example .pfd/.dz found)")

# ----------------------------------------------------------------------------- 3
P("")
P("=" * 90)
P("3) WIND-TURBINE TEMPLATES IN THE GLOBAL LIBRARY")
tpls = []
recorrer(glib, lambda h, p: tpls.append(h) if (clase(h) == "IntTemplate" and RE_WT.search(nombre(h))) else None)
if not tpls:
    P("   (no IntTemplate with DFIG/WTG/wind in the name)")
for t in sorted(tpls, key=nombre):
    P("  * %s" % nombre(t))
    P("      path: %s" % ruta(t))
    hijos = contenidos(t)
    P("      contains: %s" % ", ".join("%s(%s)" % (nombre(h), clase(h)) for h in hijos[:12]))
    for h in hijos:
        if clase(h) in ("ElmAsm", "ElmGenstat", "ElmSym"):
            ty = leer(h, "typ_id")
            P("      machine %s [%s]: type %s | frequ %s Hz | sgn %s | ugn %s | anend %s rpm | ngnum %s | pgini %s"
              % (nombre(h), clase(h), nombre(ty), leer(ty, "frequ"), leer(ty, "sgn"), leer(ty, "ugn"),
                 leer(ty, "anend"), leer(h, "ngnum"), leer(h, "pgini")))
        if clase(h) == "ElmComp":
            pelm = list(leer(h, "pelm") or [])
            P("      composite %s: %d blocks -> %s" % (nombre(h), len(pelm),
                                                       ", ".join(nombre(x) for x in pelm[:17] if x is not None)))

P("")
P("END. Nothing was modified.")
_f.close()

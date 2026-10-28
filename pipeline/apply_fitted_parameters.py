# -*- coding: utf-8 -*-
"""
apply_fitted_parameters.py      (py -3.9; PowerFactory CLOSED)

Makes PERMANENT in the "Nine-bus System" the fit against the Bera dataset
(1-Oct, fault-comparison runs v3-v9):
  - T WF: Dyn11 type with uk = uk0 = 3 %  -> new copy of the current type
    "TypTr2 T 250MVA 230/33 Dyn11", named "TypTr2 T WF Dyn11 uk3 cal".
    x1pu is written (the type is in x1/r1 p.u. mode; writing uktr corrupts
    it) together with uk0tr; the copy is checked before it is assigned.
  - T2: type with uk0 = 156.1 % (equivalent of the zero-sequence network of
    Bera behind Bus 9) -> copy "T2 uk0 156 cal" of the current T2 type.
  - MOV of capacitor C: already set by hand (138.5 kV at 10 kA); here
    xcap is only reported.
  - The crowbar per wind speed (20 ms at 8 m/s, 70 ms at 9-22 m/s) is NOT set here:
    each simulation script sets it according to the wind speed.
The original types are NOT modified or deleted (deleting is the user's
decision): only the type that T WF and T2 point to is changed.

MODES
-----
  DRY_RUN = True   -> only reports what it would do.
  DRY_RUN = False  -> creates the copies (if they do not exist), checks them, assigns them,
                      saves calibration_backup.json and runs a load flow.
  RESTAURAR = True -> assigns back to T WF and T2 the types stored in the backup.

HOW TO RUN
----------
  Close PowerFactory.  py -3.9 apply_fitted_parameters.py
  See the log apply_fitted_parameters.txt.
"""
import sys, os, io, json, math

DRY_RUN = False
RESTAURAR = False

PROYECTO = "Nine-bus System"
UK_T = 3.0
UK0_T2 = 156.1
NOM_T = "TypTr2 T WF Dyn11 uk3 cal"
NOM_T2 = "T2 uk0 156 cal"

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

DIR = os.path.dirname(os.path.abspath(__file__))
RESPALDO = os.path.join(DIR, "calibration_backup.json")
_f = io.open(os.path.join(DIR, "apply_fitted_parameters.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")
    _f.flush()


def abortar(msg):
    P("")
    P("ABORTED: " + msg)
    _f.close()
    sys.exit(1)


try:
    import powerfactory
    app = powerfactory.GetApplication()
    if app is None:
        raise RuntimeError("GetApplication() devolvio None")
except Exception as exc:
    abortar("Could not load PowerFactory: %s" % exc)


def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def nombre(o):
    return "(None)" if o is None else str(leer(o, "loc_name", str(o)))


def ruta(o):
    try:
        return o.GetFullName()
    except Exception:
        return nombre(o)


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


def iguales(a, b, tol=1e-3):
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


def desc(ty):
    return "'%s' %s%s%s uk %s %% uk0 %s %% (x1pu %s r1pu %s)" % (
        nombre(ty), leer(ty, "tr2cn_h"), str(leer(ty, "tr2cn_l")).lower(), fmt_n(leer(ty, "nt2ag")),
        fmt_n(leer(ty, "uktr")), fmt_n(leer(ty, "uk0tr")), fmt_n(leer(ty, "x1pu")), fmt_n(leer(ty, "r1pu")))


P("=" * 78)
P("PERMANENT FIT OF THE NINE-BUS (Bera)   DRY_RUN = %s   RESTAURAR = %s" % (DRY_RUN, RESTAURAR))
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("could not activate '%s'" % PROYECTO)
prj = app.GetActiveProject()
equip = app.GetProjectFolder("equip")
ldf = app.GetFromStudyCase("ComLdf")
trafos = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
tw, t2 = trafos.get("T WF"), trafos.get("T2")
if tw is None or t2 is None:
    abortar("T WF or T2 not found (there are %s)" % sorted(trafos))
todos = list(equip.GetContents("*.TypTr2", 1) or [])


def buscar_tipo(nom):
    c = [x for x in todos if nombre(x) == nom]
    return c[0] if len(c) == 1 else (None if not c else "varios")


def flujo():
    rc = ldf.Execute()
    P("  load flow: %s" % ("OK" if rc == 0 else "DOES NOT CONVERGE (%s)" % rc))
    if rc != 0:
        return
    for n in ("Bus 2 prime", "Bus 9", "Bus 9C", "Bus T33"):
        b = next((x for x in (app.GetCalcRelevantObjects("*.ElmTerm") or []) if nombre(x) == n), None)
        if b is not None:
            P("    %-12s U = %.4f pu" % (n, float(leer(b, "m:u", 0) or 0)))
    asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
    if asm is not None:
        P("    farm: P = %.2f MW ; Q = %.2f Mvar" % (float(leer(asm, "m:Psum:bus1", 0) or 0),
                                                   float(leer(asm, "m:Qsum:bus1", 0) or 0)))


P("  T WF: current type %s" % desc(leer(tw, "typ_id")))
P("  T2  : current type %s ; ntnum %s" % (desc(leer(t2, "typ_id")), leer(t2, "ntnum")))
cap = next((c for c in (app.GetCalcRelevantObjects("*.ElmScap") or [])), None)
P("  capacitor: %s xcap %s ohm (MOV set by hand; not checked by the script)"
  % (nombre(cap), fmt_n(leer(cap, "xcap"))))

# ---------------------------------------------------------------- RESTORE
if RESTAURAR:
    if not os.path.isfile(RESPALDO):
        abortar("there is no %s" % RESPALDO)
    with io.open(RESPALDO, encoding="utf-8") as fh:
        rsp = json.load(fh)
    for el, clave in ((tw, "T WF"), (t2, "T2")):
        ruta_t = rsp.get(clave)
        ty = next((x for x in todos if ruta(x) == ruta_t), None)
        if ty is None:
            P("  !! original type of %s not found: %s" % (clave, ruta_t))
            continue
        P("  %s -> %s" % (clave, desc(ty)))
        if not DRY_RUN:
            el.SetAttribute("typ_id", ty)
    if not DRY_RUN:
        flujo()
    P("END OF RESTORE%s." % (" (DRY_RUN: nothing was changed)" if DRY_RUN else ""))
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- apply
plan = []
ty_tw, ty_t2 = leer(tw, "typ_id"), leer(t2, "typ_id")
ya_T = nombre(ty_tw) == NOM_T and iguales(leer(ty_tw, "uktr"), UK_T, 0.01)
ya_T2 = nombre(ty_t2) == NOM_T2 and iguales(leer(ty_t2, "uk0tr"), UK0_T2, 0.01)
if ya_T:
    P("  T WF already has the fitted type.")
else:
    if str(leer(ty_tw, "tr2cn_h")) != "D" or str(leer(ty_tw, "tr2cn_l")) != "YN":
        abortar("the current T WF type is not Dyn: expected to start from 'TypTr2 T 250MVA 230/33 Dyn11'")
    if buscar_tipo(NOM_T) is not None:
        abortar("a type '%s' already exists but T WF does not use it: check it by hand" % NOM_T)
    plan.append("T WF: copy %s as '%s' with uk = uk0 = %g %% and assign it" % (desc(ty_tw), NOM_T, UK_T))
if ya_T2:
    P("  T2 already has the fitted type.")
else:
    if str(leer(ty_t2, "tr2cn_h")) != "YN":
        abortar("the current T2 type has no YN on the HV side")
    if buscar_tipo(NOM_T2) is not None:
        abortar("a type '%s' already exists but T2 does not use it: check it by hand" % NOM_T2)
    plan.append("T2: copy %s as '%s' with uk0 = %g %% and assign it" % (desc(ty_t2), NOM_T2, UK0_T2))
P("")
P("PLAN:" if plan else "Nothing to do: the fit is already applied.")
for x in plan:
    P("  - " + x)
P("")
P("Load flow BEFORE:")
flujo()
if DRY_RUN or not plan:
    P("")
    P("END (nothing was written).%s" % (" If it looks right: DRY_RUN = False." if plan else ""))
    _f.close()
    sys.exit(0)

with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    json.dump({"T WF": ruta(ty_tw), "T2": ruta(ty_t2)}, fh, indent=1)
P("  backup: %s" % RESPALDO)


def copiar(tipo, nom):
    nuevo = equip.AddCopy(tipo, nom)
    if nuevo is None:
        abortar("AddCopy returned None for '%s'" % nombre(tipo))
    if nombre(nuevo) != nom:
        nuevo.SetAttribute("loc_name", nom)
    return nuevo


def verificar(tipo, nuevo, esperado):
    difs = []
    for a in ("strn", "utrn_h", "utrn_l", "frnom", "tr2cn_h", "tr2cn_l", "nt2ag"):
        if not iguales(leer(tipo, a), leer(nuevo, a)):
            difs.append("%s = %s (original %s)" % (a, leer(nuevo, a), leer(tipo, a)))
    for a, v in esperado.items():
        if not iguales(leer(nuevo, a), v, 0.01):
            difs.append("%s = %s (requested %s)" % (a, leer(nuevo, a), v))
    return difs


if not ya_T:
    nt = copiar(ty_tw, NOM_T)
    r1 = leer(nt, "r1pu")
    if leer(nt, "x1pu") is not None and r1 is not None:
        nt.SetAttribute("x1pu", math.sqrt(max((UK_T / 100.0) ** 2 - float(r1) ** 2, 1e-6)))
    else:
        nt.SetAttribute("uktr", UK_T)
    nt.SetAttribute("uk0tr", UK_T)
    d = verificar(ty_tw, nt, {"uktr": UK_T, "uk0tr": UK_T})
    if d:
        abortar("the copy '%s' is wrong (NOT assigned; you may delete it): %s" % (NOM_T, "; ".join(d)))
    tw.SetAttribute("typ_id", nt)
    P("  T WF -> %s" % desc(nt))
if not ya_T2:
    n2 = copiar(ty_t2, NOM_T2)
    n2.SetAttribute("uk0tr", UK0_T2)
    d = verificar(ty_t2, n2, {"uk0tr": UK0_T2, "uktr": leer(ty_t2, "uktr")})
    if d:
        abortar("the copy '%s' is wrong (NOT assigned; you may delete it): %s" % (NOM_T2, "; ".join(d)))
    t2.SetAttribute("typ_id", n2)
    P("  T2   -> %s" % desc(n2))
P("")
P("Load flow AFTER:")
flujo()
P("")
P("END. The changes stay in the project database (visible when PowerFactory is opened).")
_f.close()

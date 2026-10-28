# -*- coding: utf-8 -*-
"""
set_line_lengths_z0.py      (py -3.9; PowerFactory CLOSED)

Second adjustment of the "Nine-bus System" (already at 50 Hz and with Bera's names):
real lengths and zero sequence of the 6 lines, taking Bera (Ber23)
as a guide. Run from D:\\Dataset (the backup stays next to the script).

DRY_RUN = True by default: it only reads, computes and shows the plan.

CRITERION (everything comes from Ber23)
---------------------------------------
1. LENGTHS. Bera states that its line 4-5 is 100 km long (Sec. VI.K.1). The
   ohms of that line set the reactance per km,
        x1 = X1(Line 4-5) / 100 km = 0.4497 ohm/km,
   and each line takes the length L = X1_total / x1. The TOTAL positive-sequence
   ohms and microsiemens do not change (the load flow must stay
   identical). Expected result: 4-5 100 km, 4-9 189 km, 5-6 108 km,
   6-7 200 km, 7-8 119 km, 8-9 85 km; B1 ends up between 2.8 and 3.4 uS/km, which is
   typical of 230 kV (physical consistency of the criterion).
2. ZERO SEQUENCE. From Bera's line 2'-9 (Table I, 100 km):
        Z1 = 0.96 + j31.18 ohm,  Z0 = 33.6 + j112.9 ohm
   the ground-return contribution per km is
        (Z0 - Z1)/100 = 0.3264 + j0.8172 ohm/km,
   and it is applied equally to each line:  z0 = z1 + (0.3264 + j0.8172) ohm/km.
   This gives X0/X1 = 2.82 in all of them (typical range 2.5-3.5).
   B0: Bera does not give it. B0 = 0.6 * B1 is used (typical value). Constant B0_B1.
3. Report only (not touched): zero-sequence data of T1-T3 and three-phase and
   single-phase short-circuit power at the 230 kV buses (reference:
   Bera has SCR 12.9 at its bus 9 -> Scc ~ 2580 MVA with the 200 MW farm).

VERIFICATION: load flow before and after identical; total Z1 of each line
equal; total Z0 = the computed one.
BACKUP: ninebus_z0_backup.json next to the script; RESTAURAR = True
(with DRY_RUN = False) undoes it.
"""
import sys, os, io, json

# =============================================================================
DRY_RUN = False
RESTAURAR = False
# =============================================================================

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

PROYECTO = "Nine-bus System"
LINEA_REF = "Line 4-5"            # Bera: 100 km
LONG_REF_KM = 100.0
Z1_BERA = complex(0.96, 31.18)    # line 2'-9, 100 km (Table I of Ber23)
Z0_BERA = complex(33.6, 112.9)
LONG_BERA_KM = 100.0
DZ0 = (Z0_BERA - Z1_BERA) / LONG_BERA_KM     # ohm/km
B0_B1 = 0.6
LINEAS = {"Line 4-5": (4, 5), "Line 4-9": (4, 9), "Line 5-6": (5, 6),
          "Line 6-7": (6, 7), "Line 7-8": (7, 8), "Line 8-9": (8, 9)}
ATR = ["rline", "xline", "bline", "rline0", "xline0", "bline0"]

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "set_line_lengths_z0.txt")
RESPALDO = os.path.join(DIR, "ninebus_z0_backup.json")
_f = io.open(SALIDA, "w", encoding="utf-8")


def P(s=""):
    print(s)
    try:
        _f.write(s + "\n")
        _f.flush()
    except Exception:
        pass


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


def fmt(v):
    if isinstance(v, float):
        return "%.6g" % v
    return str(v)


def terminal_de(cub):
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def igual(a, b, rel=1e-6):
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-9, rel * max(abs(a), abs(b)))
    except Exception:
        return a == b


def escribir(o, a, v):
    o.SetAttribute(a, v)
    if not igual(leer(o, a), v):
        abortar("%s.%s was not set to %s (it is %s)" % (nombre(o), a, fmt(v), fmt(leer(o, a))))


P("=" * 78)
P("NINE-BUS: LENGTHS AND ZERO SEQUENCE (Ber23 guide)  |  DRY_RUN = %s  |  RESTAURAR = %s"
  % (DRY_RUN, RESTAURAR))
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("could not activate '%s'" % PROYECTO)
prj = app.GetActiveProject()
P("  project  : %s" % ruta(prj))
P("  case     : %s" % nombre(app.GetActiveStudyCase()))
try:
    if app.GetActiveNetworkVariations():
        abortar("there are active network variations; deactivate them first")
except Exception:
    pass
redes = [n for n in (prj.GetContents("*.ElmNet", 1) or []) if nombre(n) == PROYECTO]
P("  grid frequency: %s Hz" % ", ".join(fmt(leer(n, "frnom")) for n in redes))
if not redes or not all(igual(leer(n, "frnom"), 50.0) for n in redes):
    abortar("the grid is not at 50 Hz: run adapt_ninebus_50hz.py first")

# ---------------------------------------------------------------- restore
if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requires DRY_RUN = False")
    if not os.path.isfile(RESPALDO):
        abortar("%s does not exist" % RESPALDO)
    R = json.load(io.open(RESPALDO, encoding="utf-8"))
    for r in R:
        objs = [o for o in (prj.GetContents("*." + r["clase"], 1) or []) if nombre(o) == r["nombre"]]
        if len(objs) != 1:
            P("  !! did not find a single %s '%s'" % (r["clase"], r["nombre"]))
            continue
        objs[0].SetAttribute(r["attr"], r["antes"])
        P("  %s.%s -> %s" % (r["nombre"], r["attr"], fmt(leer(objs[0], r["attr"]))))
    P("END OF RESTORE.")
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- lines
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
P("")
P("1. CURRENT LINES (totals = per km x length)")
datos = {}
uso = {}
for l in lineas.values():
    ty = leer(l, "typ_id")
    if ty is not None:
        uso[ruta(ty)] = uso.get(ruta(ty), 0) + 1
for nl, (a, b) in LINEAS.items():
    l = lineas.get(nl)
    if l is None:
        abortar("line '%s' not found (was the first script run?)" % nl)
    ex = sorted(nombre(terminal_de(leer(l, x))) for x in ("bus1", "bus2"))
    if ex != sorted(["Bus %d" % a, "Bus %d" % b]):
        abortar("%s connects %s, expected Bus %d and Bus %d" % (nl, ex, a, b))
    ty = leer(l, "typ_id")
    if ty is None or uso.get(ruta(ty), 0) != 1:
        abortar("the type of %s does not exist or is shared by several lines" % nl)
    if not ruta(ty).startswith(ruta(prj)):
        abortar("the type of %s is outside the project" % nl)
    dl = float(leer(l, "dline"))
    nl_par = int(leer(l, "nlnum", 1) or 1)
    if nl_par != 1:
        abortar("%s has %d parallel circuits; the script assumes 1" % (nl, nl_par))
    v = {x: float(leer(ty, x, 0.0) or 0.0) for x in ATR}
    datos[nl] = dict(linea=l, tipo=ty, L0=dl, R1=v["rline"] * dl, X1=v["xline"] * dl,
                     B1=v["bline"] * dl, R0=v["rline0"] * dl, X0=v["xline0"] * dl,
                     B0=v["bline0"] * dl, v=v)
    P("  %-9s %-18s L = %6.1f km  Z1 = %7.3f + j%7.3f ohm  B1 = %7.2f uS  Z0 = %.3f + j%.3f  B0 = %.2f"
      % (nl, nombre(ty), dl, datos[nl]["R1"], datos[nl]["X1"], datos[nl]["B1"],
         datos[nl]["R0"], datos[nl]["X0"], datos[nl]["B0"]))

if igual(datos[LINEA_REF]["L0"], LONG_REF_KM, 1e-3) and datos[LINEA_REF]["X0"] > 0:
    abortar("%s is already %.0f km long and has X0 > 0: the adjustment was already applied (RESTAURAR to undo)"
            % (LINEA_REF, LONG_REF_KM))

x1_km = datos[LINEA_REF]["X1"] / LONG_REF_KM
P("")
P("2. PLAN")
P("  x1 = X1(%s) / %.0f km = %.4f ohm/km" % (LINEA_REF, LONG_REF_KM, x1_km))
P("  Bera ground return: (Z0-Z1)/km = %.4f + j%.4f ohm/km ; B0 = %.1f B1" % (DZ0.real, DZ0.imag, B0_B1))
plan = {}
P("  %-9s %7s %9s %9s %9s %9s %9s %9s %7s %6s" % ("linea", "L km", "r1/km", "x1/km", "b1 uS/km",
                                                  "r0/km", "x0/km", "b0 uS/km", "X0/X1", "R0 tot"))
for nl, d in datos.items():
    L = d["X1"] / x1_km
    n = dict(L=L, rline=d["R1"] / L, xline=d["X1"] / L, bline=d["B1"] / L)
    n["rline0"] = n["rline"] + DZ0.real
    n["xline0"] = n["xline"] + DZ0.imag
    n["bline0"] = B0_B1 * n["bline"]
    plan[nl] = n
    P("  %-9s %7.1f %9.5f %9.5f %9.4f %9.5f %9.5f %9.4f %7.3f %6.1f"
      % (nl, L, n["rline"], n["xline"], n["bline"], n["rline0"], n["xline0"], n["bline0"],
         n["xline0"] / n["xline"], n["rline0"] * L))

# ---------------------------------------------------------------- transformers (info)
P("")
P("3. TRANSFORMERS (report only: zero sequence)")
for t in sorted(app.GetCalcRelevantObjects("*.ElmTr2") or [], key=nombre):
    ty = leer(t, "typ_id")
    P("  %-4s %-6s group %-6s HV %s / LV %s  uk %s %%  uk0 %s %%  ur0 %s %%  Sn %s MVA"
      % (nombre(t), nombre(ty), leer(ty, "vecgrp"), leer(ty, "tr2cn_h"), leer(ty, "tr2cn_l"),
         fmt(leer(ty, "uktr")), fmt(leer(ty, "uk0tr")), fmt(leer(ty, "ur0tr")), fmt(leer(ty, "strn"))))

# ---------------------------------------------------------------- load flow before
ldf = app.GetFromStudyCase("ComLdf")
terms = sorted([t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])], key=nombre)
lins = [d["linea"] for d in datos.values()]


def foto():
    rc = ldf.Execute()
    vals = []
    for t in terms:
        vals += [(t, "m:u", leer(t, "m:u")), (t, "m:phiu", leer(t, "m:phiu"))]
    for l in lins:
        vals += [(l, "m:P:bus1", leer(l, "m:P:bus1")), (l, "m:Q:bus1", leer(l, "m:Q:bus1"))]
    return rc, vals


def cortocircuitos(titulo):
    P("")
    P(titulo)
    shc = app.GetFromStudyCase("ComShc")
    if shc is None:
        P("  (no ComShc)")
        return
    guard = {a: leer(shc, a) for a in ("iopt_shc", "iopt_allbus", "shcobj")}
    try:
        for tipo, etq in (("3psc", "3F"), ("spgf", "1F-T")):
            shc.SetAttribute("iopt_shc", tipo)
            shc.SetAttribute("iopt_allbus", 1)   # all buses
            rc = shc.Execute()
            for t in terms:
                if float(leer(t, "uknom", 0) or 0) < 100:
                    continue
                P("  %-5s %-6s Ik'' = %s kA  (phase A: %s kA)   Sk'' = %s MVA   (rc %s)"
                  % (etq, nombre(t), fmt(leer(t, "m:Ikss")), fmt(leer(t, "m:Ikss:A")),
                     fmt(leer(t, "m:Skss")), rc))
    except Exception as exc:
        P("  (could not run the short circuit: %s)" % exc)
    finally:
        for a, v in guard.items():
            try:
                if v is not None:
                    shc.SetAttribute(a, v)
            except Exception:
                pass


P("")
P("4. LOAD FLOW BEFORE")
rc0, F0 = foto()
P("  ComLdf -> %s" % rc0)
cortocircuitos("5. SHORT CIRCUIT BEFORE (with Z0 = 0 in the lines, the 1F-G is not physical)")

if DRY_RUN:
    P("")
    P("END OF PLAN (nothing was written). If it looks right: DRY_RUN = False.")
    _f.close()
    sys.exit(0)

# ---------------------------------------------------------------- backup
R = []
for nl, d in datos.items():
    R.append({"clase": "ElmLne", "nombre": nl, "attr": "dline", "antes": d["L0"]})
    for a in ATR:
        R.append({"clase": "TypLne", "nombre": nombre(d["tipo"]), "attr": a, "antes": d["v"][a]})
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))
P("")
P("6. BACKUP: %s (%d values)" % (RESPALDO, len(R)))

# ---------------------------------------------------------------- writing
P("")
P("7. WRITING")
for nl, d in datos.items():
    n = plan[nl]
    for a in ATR:
        escribir(d["tipo"], a, n[a])
    escribir(d["linea"], "dline", n["L"])
    ty, L = d["tipo"], float(leer(d["linea"], "dline"))
    R1, X1, B1 = leer(ty, "rline") * L, leer(ty, "xline") * L, leer(ty, "bline") * L
    R0, X0, B0 = leer(ty, "rline0") * L, leer(ty, "xline0") * L, leer(ty, "bline0") * L
    ok = igual(R1, d["R1"]) and igual(X1, d["X1"]) and igual(B1, d["B1"])
    P("  %-9s L = %6.1f km  Z1 = %.3f + j%.3f  B1 = %.2f uS  %s   Z0 = %.2f + j%.2f  B0 = %.2f uS"
      % (nl, L, R1, X1, B1, "(total Z1 equal)" if ok else "<<< Z1 CHANGED", R0, X0, B0))
    if not ok:
        abortar("the total Z1 of %s changed" % nl)

P("")
P("8. LOAD FLOW AFTER (must be identical)")
rc1, F1 = foto()
P("  ComLdf -> %s" % rc1)
peor = 0.0
for (o, a, v0), (_, _, v1) in zip(F0, F1):
    if v0 is not None and v1 is not None:
        dif = abs(float(v1) - float(v0))
        peor = max(peor, dif)
        if dif > 1e-4:
            P("  !! %-10s %-9s before %s  after %s" % (nombre(o), a, fmt(v0), fmt(v1)))
P("  maximum difference: %.2e -> %s" % (peor, "IDENTICAL" if peor <= 1e-4 else "CHECK"))
cortocircuitos("9. SHORT CIRCUIT AFTER (3F unchanged; 1F-G now with line Z0)")

P("")
P("END. You can open PowerFactory now: the changes are saved.")
P("See the log set_line_lengths_z0.txt.")
_f.close()

# -*- coding: utf-8 -*-
"""
adapt_ninebus_50hz.py      (py -3.9; PowerFactory CLOSED)

Prepares the PowerFactory example project "Nine-bus System" so that the system of
Bera et al. (Ber23) can be built on top of it: converts it to 50 Hz and renames buses,
lines and loads with the numbering of Fig. 1 of Bera. After this, the
missing elements (bus 2', line 2'-9, DFIG farm, series capacitor) are
added by hand.

DRY_RUN = True by default: it only READS, validates the topology, runs a load
flow and shows the plan. It writes nothing.

WHAT IT DOES (with DRY_RUN = False)
-----------------------------------
1. FREQUENCY 60 -> 50 Hz, with the "same ohms" criterion:
   - rated frequency of the grid(s) (ElmNet.frnom);
   - rated frequency of the line types (TypLne.frnom). After changing it,
     R, X and B (positive and zero sequence) are written again with the
     previous values, in case PowerFactory recalculates them. So the lines
     keep the same ohms and microsiemens per km;
   - rated frequency of the transformer types (TypTr2.frnom); their data are
     in % and do not change;
   - any other project type with frnom = 60 is reported (not touched).
   - DSL blocks with parameters close to 60 are reported (not touched).
2. BERA NOMENCLATURE (Fig. 1 of the dataset README):
     buses   PF -> Bera : 1->1, 2->2, 3->3, 4->5, 5->4, 6->6, 7->9, 8->8, 9->7
     lines   PF -> Bera : Line 4-5 -> Line 4-5   (now between Bera 5 and 4)
                          Line 4-6 -> Line 5-6
                          Line 5-7 -> Line 4-9   (the one with the series capacitor)
                          Line 6-9 -> Line 6-7
                          Line 7-8 -> Line 8-9   (the one of loc 8)
                          Line 8-9 -> Line 7-8
     loads               Load A -> Load 4, Load B -> Load 6, Load C -> Load 8
     G1, G2, G3, T1, T2, T3: unchanged (they already match Bera).
   The new name of each line is COMPUTED from the buses it is connected
   to (not from the old name). Line types used by a single line are
   renamed "TypLne <new line>". Renaming is done in two
   steps (temporary name and then final) because several names cross over.
   Bera's bus 9 (PF Bus 7) is where the farm line 2'-9 arrives.
3. VERIFICATION: load flow before and after; voltages, angles and flows
   must stay identical (same ohms). Any difference is flagged.

BACKUP AND ROLLBACK
-------------------
Before writing, every old value is saved in ninebus_50hz_backup.json
(next to the script). With RESTAURAR = True (and DRY_RUN = False) the script undoes
everything from that file: values and names.
Also recommended: export the project to .pfd from PowerFactory beforehand.

IF THERE ARE ACTIVE NETWORK VARIATIONS the script stops: the changes would be
recorded in the variation and not in the base network.

HOW TO RUN
----------
  1. Close PowerFactory.
  2. py -3.9 adapt_ninebus_50hz.py        (DRY_RUN = True)
  3. Read the log adapt_ninebus_50hz.txt. If the plan is right,
     DRY_RUN = False and run again.
"""
import sys, os, io, re, json, math

# =============================================================================
DRY_RUN = False
RESTAURAR = False          # True + DRY_RUN = False: undoes from the backup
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
F_VIEJA = 60.0
F_NUEVA = 50.0

# PowerFactory numbering -> Bera numbering (Fig. 1 of the README)
BUS_PF_A_BERA = {1: 1, 2: 2, 3: 3, 4: 5, 5: 4, 6: 6, 7: 9, 8: 8, 9: 7}
# expected topology of the example (PF numbering); if it does not match, abort
LINEAS_PF = {(4, 5), (4, 6), (5, 7), (6, 9), (7, 8), (8, 9)}
TRAFOS_PF = {(1, 4), (2, 7), (3, 9)}
GENS_PF = {"G1": 1, "G2": 2, "G3": 3}
CARGAS_PF = {5, 6, 8}

ATR_LINEA = ["rline", "xline", "bline", "gline", "rline0", "xline0", "bline0", "gline0"]
ATR_LINEA_INFO = ["cline", "cline0"]

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "adapt_ninebus_50hz.txt")
RESPALDO = os.path.join(DIR, "ninebus_50hz_backup.json")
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


def clase(o):
    try:
        return o.GetClassName()
    except Exception:
        return "?"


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


def num_bus(term):
    """'Bus 7' -> 7 ; anything else -> None"""
    m = re.match(r"^\s*Bus\s*0*(\d+)\s*$", nombre(term), re.IGNORECASE)
    return int(m.group(1)) if m else None


def igual(a, b):
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-9, 1e-6 * max(abs(a), abs(b)))
    except Exception:
        return a == b


def del_proyecto(o, prj):
    return ruta(o).startswith(ruta(prj))


# =============================================================================
P("=" * 78)
P("NINE-BUS ADAPTATION -> 50 Hz + BERA NOMENCLATURE  |  DRY_RUN = %s  |  RESTAURAR = %s"
  % (DRY_RUN, RESTAURAR))
P("=" * 78)

if app.ActivateProject(PROYECTO) != 0:
    abortar("could not activate project '%s'" % PROYECTO)
prj = app.GetActiveProject()
P("  project  : %s" % ruta(prj))
caso = app.GetActiveStudyCase()
P("  case     : %s" % nombre(caso))
if caso is None:
    abortar("the project has no active study case")

try:
    vars_act = app.GetActiveNetworkVariations() or []
except Exception:
    vars_act = []
if vars_act:
    abortar("there are active network variations (%s): deactivate them first"
            % ", ".join(nombre(v) for v in vars_act))

redes = [n for n in (prj.GetContents("*.ElmNet", 1) or [])]
P("  grids    : %s" % ", ".join("%s (%s Hz)" % (nombre(n), fmt(leer(n, "frnom"))) for n in redes))


# =============================================================================
# RESTORE MODE
# =============================================================================
def buscar_obj(cls, nom):
    return [o for o in (prj.GetContents("*." + cls, 1) or []) if nombre(o) == nom]


if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requires DRY_RUN = False")
    if not os.path.isfile(RESPALDO):
        abortar("%s does not exist" % RESPALDO)
    R = json.load(io.open(RESPALDO, encoding="utf-8"))
    P("")
    P("RESTORING from %s" % RESPALDO)
    for r in R["atributos"]:      # original order: first frnom, then R/X/B
        objs = buscar_obj(r["clase"], r["nombre_final"])
        if len(objs) != 1:
            P("   !! did not find a single %s '%s' (%d)" % (r["clase"], r["nombre_final"], len(objs)))
            continue
        objs[0].SetAttribute(r["attr"], r["antes"])
        P("   %s.%s -> %s" % (r["nombre_final"], r["attr"], fmt(leer(objs[0], r["attr"]))))
    ren = []
    for r in R["renombres"]:
        objs = buscar_obj(r["clase"], r["despues"])
        if len(objs) == 1:
            ren.append((objs[0], r["antes"]))
        else:
            P("   !! did not find a single %s '%s'" % (r["clase"], r["despues"]))
    for i, (o, _) in enumerate(ren):
        o.SetAttribute("loc_name", "__rest_%03d" % i)
    for o, antes in ren:
        o.SetAttribute("loc_name", antes)
        P("   name -> %s" % nombre(o))
    P("")
    P("END OF RESTORE. Run again with RESTAURAR = False and DRY_RUN = True to see the state.")
    _f.close()
    sys.exit(0)

# =============================================================================
# 0. STATE AND TOPOLOGY
# =============================================================================
if all(igual(leer(n, "frnom"), F_NUEVA) for n in redes) and os.path.isfile(RESPALDO):
    abortar("the grid is already at 50 Hz and the backup exists: the adaptation was already applied. "
            "To undo: RESTAURAR = True.")

terms = app.GetCalcRelevantObjects("*.ElmTerm") or []
lineas = app.GetCalcRelevantObjects("*.ElmLne") or []
trafos = app.GetCalcRelevantObjects("*.ElmTr2") or []
gens = app.GetCalcRelevantObjects("*.ElmSym") or []
cargas = app.GetCalcRelevantObjects("*.ElmLod") or []

P("")
P("0. TOPOLOGY OF THE EXAMPLE (PowerFactory numbering)")
bus = {}
for t in terms:
    n = num_bus(t)
    if n is not None:
        if n in bus:
            abortar("there are two buses named 'Bus %d'" % n)
        bus[n] = t
P("  buses: %s   (others: %s)" % (sorted(bus), [nombre(t) for t in terms if num_bus(t) is None]))
if set(bus) != set(range(1, 10)):
    abortar("did not find exactly Bus 1 ... Bus 9 (the names already changed or it is not the example)")


def extremos(o, a, b):
    return tuple(sorted(x for x in (num_bus(terminal_de(leer(o, a))), num_bus(terminal_de(leer(o, b))))
                        if x is not None))


top_l = {}
for l in lineas:
    e = extremos(l, "bus1", "bus2")
    P("  %-12s  Bus %s  length %.1f km  type %s" % (nombre(l), " - Bus ".join(map(str, e)),
                                                 float(leer(l, "dline", 0) or 0), nombre(leer(l, "typ_id"))))
    top_l[e] = l
top_t = {}
for t in trafos:
    e = extremos(t, "bushv", "buslv")
    P("  %-12s  Bus %s  type %s" % (nombre(t), " - Bus ".join(map(str, e)), nombre(leer(t, "typ_id"))))
    top_t[e] = t
bus_gen = {nombre(g): num_bus(terminal_de(leer(g, "bus1"))) for g in gens}
bus_car = {nombre(c): num_bus(terminal_de(leer(c, "bus1"))) for c in cargas}
P("  generators: %s" % bus_gen)
P("  loads      : %s" % bus_car)

errores = []
if set(top_l) != LINEAS_PF or len(top_l) != len(lineas):
    errores.append("lines: %s (expected %s)" % (sorted(top_l), sorted(LINEAS_PF)))
if set(top_t) != TRAFOS_PF or len(top_t) != len(trafos):
    errores.append("transformers: %s (expected %s)" % (sorted(top_t), sorted(TRAFOS_PF)))
if bus_gen != GENS_PF:
    errores.append("generators: %s (expected %s)" % (bus_gen, GENS_PF))
if set(bus_car.values()) != CARGAS_PF or len(bus_car) != 3:
    errores.append("loads at buses %s (expected %s)" % (sorted(bus_car.values()), sorted(CARGAS_PF)))
if errores:
    for e in errores:
        P("  !! " + e)
    abortar("the topology is not the expected example; nothing is touched")
P("  topology OK: it is the Anderson/WSCC 9-bus system")

# =============================================================================
# 1. RENAMING PLAN (computed from the topology)
# =============================================================================
P("")
P("1. RENAMING TO BERA NUMBERING")
renombres = []           # (object, new_name)
for n, t in sorted(bus.items()):
    renombres.append((t, "Bus %d" % BUS_PF_A_BERA[n]))
for e, l in sorted(top_l.items()):
    a, b = sorted(BUS_PF_A_BERA[x] for x in e)
    renombres.append((l, "Line %d-%d" % (a, b)))
for c in cargas:
    renombres.append((c, "Load %d" % BUS_PF_A_BERA[bus_car[nombre(c)]]))

# line types: rename only if used by a single line and stored in the project
uso_tipo = {}
for l in lineas:
    ty = leer(l, "typ_id")
    if ty is not None:
        uso_tipo.setdefault(ruta(ty), []).append(l)
nuevo_de = {ruta(o): nn for o, nn in renombres}
for rt, ls in uso_tipo.items():
    ty = leer(ls[0], "typ_id")
    if len(ls) == 1 and del_proyecto(ty, prj):
        renombres.append((ty, "TypLne %s" % nuevo_de[ruta(ls[0])]))
    else:
        P("  type %s: used by %d lines or outside the project -> not renamed" % (nombre(ty), len(ls)))

P("  %-22s %-10s  ->  %s" % ("objeto", "clase", "new name"))
for o, nn in renombres:
    marca = "" if nombre(o) != nn else "   (unchanged)"
    P("  %-22s %-10s  ->  %s%s" % (nombre(o), clase(o), nn, marca))
nuevos = [(clase(o), nn) for o, nn in renombres]
if len(set(nuevos)) != len(nuevos):
    abortar("the plan produces duplicate names")
# clash with objects that are not renamed
ids_ren = {ruta(o) for o, _ in renombres}
for cls in ("ElmTerm", "ElmLne", "ElmLod", "TypLne"):
    for o in (prj.GetContents("*." + cls, 1) or []):
        if ruta(o) not in ids_ren and (cls, nombre(o)) in nuevos:
            abortar("another %s named '%s' already exists" % (cls, nombre(o)))

# =============================================================================
# 2. FREQUENCY PLAN
# =============================================================================
P("")
P("2. FREQUENCY %.0f -> %.0f Hz (same ohms)" % (F_VIEJA, F_NUEVA))
tipos_lin = []
for l in lineas:
    ty = leer(l, "typ_id")
    if ty is not None and all(ty is not x and ruta(ty) != ruta(x) for x in tipos_lin):
        tipos_lin.append(ty)
tipos_tr = []
for t in trafos:
    ty = leer(t, "typ_id")
    if ty is not None and all(ruta(ty) != ruta(x) for x in tipos_tr):
        tipos_tr.append(ty)

cambios_f = []           # (object, old frnom)
for n in redes:
    P("  red   %-22s frnom %s" % (nombre(n), fmt(leer(n, "frnom"))))
    cambios_f.append(n)
for ty in tipos_lin + tipos_tr:
    fuera = not del_proyecto(ty, prj)
    P("  type  %-22s %-7s frnom %s%s" % (nombre(ty), clase(ty), fmt(leer(ty, "frnom")),
                                         "   <<< OUTSIDE THE PROJECT" if fuera else ""))
    if fuera:
        abortar("type %s is in an external library; copy it into the project first" % nombre(ty))
    cambios_f.append(ty)
for ty in tipos_lin:
    P("        %s: %s" % (nombre(ty), ", ".join("%s=%s" % (a, fmt(leer(ty, a))) for a in ATR_LINEA + ATR_LINEA_INFO)))

ids_f = {ruta(o) for o in cambios_f}
otros = [o for o in (prj.GetContents("*.Typ*", 1) or [])
         if ruta(o) not in ids_f and igual(leer(o, "frnom", -1), F_VIEJA)]
if otros:
    P("  other types with frnom = 60 (NOT touched, check): %s"
      % ", ".join("%s (%s)" % (nombre(o), clase(o)) for o in otros))
dsl = app.GetCalcRelevantObjects("*.ElmDsl") or []
comps = app.GetCalcRelevantObjects("*.ElmComp") or []
P("  controllers: %d ElmComp, %d ElmDsl" % (len(comps), len(dsl)))
for d in dsl:
    par = leer(d, "params") or []
    sosp = [(i, v) for i, v in enumerate(par) if isinstance(v, (int, float)) and
            any(abs(v - x) < 0.5 for x in (60.0, 59.5, 60.5, 3600.0, 376.99, 377.0))]
    ty = leer(d, "typ_id")
    P("     %-22s %-26s params=%d%s" % (nombre(d), nombre(ty), len(par),
                                        ("   suspicious (index, value): %s" % sosp) if sosp else ""))

# =============================================================================
# 3. LOAD FLOW BEFORE
# =============================================================================
ldf = app.GetFromStudyCase("ComLdf")


def foto():
    rc = ldf.Execute()
    d = {"rc": rc, "val": []}
    for t in bus.values():
        d["val"].append((t, "m:u", leer(t, "m:u")))
        d["val"].append((t, "m:phiu", leer(t, "m:phiu")))
    for o in lineas + trafos:
        d["val"].append((o, "m:P:bus1", leer(o, "m:P:bus1")))
        d["val"].append((o, "m:Q:bus1", leer(o, "m:Q:bus1")))
    for g in gens:
        d["val"].append((g, "m:P:bus1", leer(g, "m:P:bus1")))
        d["val"].append((g, "m:Q:bus1", leer(g, "m:Q:bus1")))
    return d


P("")
P("3. LOAD FLOW BEFORE")
F0 = foto()
P("  ComLdf -> %s (0 = convergio)" % F0["rc"])
for t in [bus[k] for k in sorted(bus)]:
    P("  %-8s -> Bera %-6s U = %s pu  ang = %s deg" % (
        nombre(t), "Bus %d" % BUS_PF_A_BERA[num_bus(t)], fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))

if DRY_RUN:
    P("")
    P("END OF PLAN (nothing was written). If it looks right: DRY_RUN = False and run again.")
    _f.close()
    sys.exit(0)

# =============================================================================
# 4. BACKUP
# =============================================================================
reg_attr = []            # completed with the final name at the end
for o in cambios_f:
    reg_attr.append([o, "frnom", leer(o, "frnom")])
for ty in tipos_lin:
    for a in ATR_LINEA:
        v = leer(ty, a)
        if v is not None:
            reg_attr.append([ty, a, v])
reg_ren = [(o, nombre(o), nn) for o, nn in renombres if nombre(o) != nn]
nombre_final = {ruta(o): nn for o, nn in renombres}      # path BEFORE renaming


def guardar_respaldo():
    R = {"proyecto": ruta(prj),
         "atributos": [{"clase": clase(o), "nombre_final": nombre_final.get(ruta(o), nombre(o)),
                        "attr": a, "antes": v} for o, a, v in reg_attr],
         "renombres": [{"clase": clase(o), "antes": an, "despues": de} for o, an, de in reg_ren]}
    with io.open(RESPALDO, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(R, indent=1, ensure_ascii=False))


guardar_respaldo()
P("")
P("4. BACKUP written: %s (%d values, %d names)" % (RESPALDO, len(reg_attr), len(reg_ren)))

# =============================================================================
# 5. WRITING
# =============================================================================
P("")
P("5. FREQUENCY")
viejos_lin = {ruta(ty): {a: leer(ty, a) for a in ATR_LINEA} for ty in tipos_lin}
for o in cambios_f:
    antes = leer(o, "frnom")
    o.SetAttribute("frnom", F_NUEVA)
    P("   %-22s frnom %s -> %s" % (nombre(o), fmt(antes), fmt(leer(o, "frnom"))))
    if not igual(leer(o, "frnom"), F_NUEVA):
        abortar("frnom = %.0f was not kept in %s" % (F_NUEVA, nombre(o)))
for ty in tipos_lin:
    for a, v in viejos_lin[ruta(ty)].items():
        if v is None:
            continue
        ahora = leer(ty, a)
        if not igual(ahora, v):
            ty.SetAttribute(a, v)
            P("   %-22s %s recalculated by PF (%s) -> restored %s" % (nombre(ty), a, fmt(ahora), fmt(leer(ty, a))))
        if not igual(leer(ty, a), v):
            abortar("%s.%s did not stay the same (%s versus %s)" % (nombre(ty), a, fmt(leer(ty, a)), fmt(v)))
    P("   %-22s R/X/B equal to before; C now %s / %s uF/km" % (
        nombre(ty), fmt(leer(ty, "cline")), fmt(leer(ty, "cline0"))))

P("")
P("6. NAMES")
for i, (o, an, de) in enumerate(reg_ren):
    o.SetAttribute("loc_name", "__tmp_%03d" % i)
for o, an, de in reg_ren:
    o.SetAttribute("loc_name", de)
    ok = nombre(o) == de
    P("   %-22s -> %-22s %s" % (an, nombre(o), "OK" if ok else "<<< DOES NOT MATCH"))
    if not ok:
        abortar("PowerFactory did not accept the name '%s' (the backup is already saved)" % de)

# =============================================================================
# 7. VERIFICATION
# =============================================================================
P("")
P("7. LOAD FLOW AFTER (must be identical)")
F1 = foto()
P("  ComLdf -> %s" % F1["rc"])
peor = 0.0
for (o, a, v0), (_, _, v1) in zip(F0["val"], F1["val"]):
    if v0 is None or v1 is None:
        continue
    dif = abs(float(v1) - float(v0))
    peor = max(peor, dif)
    if dif > 1e-4:
        P("  !! %-14s %-9s before %s  after %s" % (nombre(o), a, fmt(v0), fmt(v1)))
P("  maximum difference (pu, degrees, MW, Mvar): %.2e  -> %s" % (peor, "IDENTICAL" if peor <= 1e-4 else "CHECK"))
for t in [bus[k] for k in sorted(bus, key=lambda k: BUS_PF_A_BERA[k])]:
    P("  %-8s U = %s pu  ang = %s deg" % (nombre(t), fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))
for l in sorted(lineas, key=nombre):
    P("  %-10s P = %s MW  Q = %s Mvar (from bus1)" % (nombre(l), fmt(leer(l, "m:P:bus1")), fmt(leer(l, "m:Q:bus1"))))

P("")
P("END. The changes stay in the PowerFactory database (visible when the project is opened).")
P("See the log adapt_ninebus_50hz.txt.")
_f.close()

# -*- coding: utf-8 -*-
"""
validate_wind_farm.py      (py -3.9; PowerFactory CLOSED; run from D:\\Dataset)

Validates what was built by hand in the "Nine-bus System" (DFIG farm + series
capacitor) against Bera's specification (Ber23) and corrects whatever is needed.

DRY_RUN = True by default: it only READS and reports OK / !! per item, with the list
of corrections it would make. It writes nothing.
DRY_RUN = False: applies those corrections (first saves the old values in
wind_farm_backup.json; RESTAURAR = True restores them).

WHAT IT CHECKS (elements are found by TOPOLOGY, starting from the DFIG, not
by name)
------------------------------------------------------------------------------
 A. Farm chain:
    DFIG (ElmAsm) -> LV 0.69 kV -> turbine transformer -> Bus 1' 33 kV -> cable
    -> Bus T33 33 kV -> T -> Bus 2' 230 kV -> line 2'-9 -> Bus 9
    For each element: that it exists, is in service, connects the
    right buses and that the rated voltages match.
 B. Data against the specification (corrected if they differ):
    DFIG ....... 100 machines in parallel, 1.8 MW per machine, type at 50 Hz
    Turbine trf  type 2.5 MVA 33/0.69 kV, uk 6 %, YNyn0, 50 Hz; 100 in parallel
    Cable ...... 33 kV cable type, 4 kA, 1 km; R1/X1 0.19/0.24; R0/X0 0.24/0.16 ohm/km; B = 0
    T .......... 250 MVA 230/33 kV, uk 12 %, Pcu 1000 kW (ur 0.4 %), uk0 12 %, ur0 0.4 %, YNd1
    Line 2'-9 .. 100 km, 230 kV; r1 0.0096, x1 0.3118, r0 0.336, x0 1.129 ohm/km;
                 b1 3.3 uS/km, b0 = 0.6 b1 (B assumed: Bera does not give it)
    If a type is used by another element or is outside the project, it is NOT modified:
    a copy is created in the project library and the copy is assigned.
 C. DFIG control (composite): slots filled; PLL and "V grid side" at the
    LV bus; PQ_tot and "V generator side" at the DFIG cubicle. They are corrected
    if they point elsewhere.
 D. Series capacitor (ElmScap) between Bus 9 and the intermediate bus (Bus 9C, 230 kV,
    in service, no other elements); Line 4-9 from Bus 9C to Bus 4; a single
    bypass (ElmCoup) in parallel, OPEN (opened if closed). The
    reactance is MEASURED in the load flow (|dV|/I) against 42.58 ohm +-5 %.
 C2. DFIG against the original template of the global library: machine type
    (22 parameters), element (qgini, control mode...), c_pmod link,
    parameters of EACH DSL block, measurements and PLL. The parameters of the
    DSL blocks are ONLY reported (with their name): they are not corrected automatically. The PQ_tot measurement must have Snom = 100 x 2 MVA (in Mod(7) that
    error prevented the turbine from initialising).
 G. Base network: grid and type frequencies, lengths/Z1/Z0/B of the 6 lines
    (scripts 1 and 2), dispatch of G1-G3 and loads of the example (report only).
 E. Names: renames to "Cable 1'-T33", "T WF" and "Line 2'-9" (if they do not clash).
 F. Load flow (three-phase powers m:Psum), capacitor reactance
    measured in the load flow (|dV|/I), 3F / 1F-G short circuit at Bus 9 and Bus 2'
    (SCR) and simulation initial conditions (ComInc without 'err' lines).
"""
import sys, os, io, json, math

# =============================================================================
DRY_RUN = True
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
F_RED = 50.0
N_MAQ = 100
PGINI = 1.8

ESPEC_TRF = dict(strn=2.5, utrn_h=33.0, utrn_l=0.69, uktr=6.0, tr2cn_h="YN", tr2cn_l="YN",
                 nt2ag=0.0, frnom=F_RED)
ESPEC_T = dict(strn=250.0, utrn_h=230.0, utrn_l=33.0, uktr=12.0, pcutr=1000.0, uk0tr=12.0,
               ur0tr=0.4, tr2cn_h="YN", tr2cn_l="D", nt2ag=1.0, frnom=F_RED)
ESPEC_CABLE = dict(cohl_=0, uline=33.0, sline=4.0, frnom=F_RED, rline=0.19, xline=0.24,
                   rline0=0.24, xline0=0.16, bline=0.0, bline0=0.0)
LONG_CABLE = 1.0
ESPEC_LIN = dict(cohl_=1, uline=230.0, frnom=F_RED, rline=0.0096, xline=0.3118,
                 rline0=0.336, xline0=1.129, bline=3.3, bline0=1.98)
LONG_LIN = 100.0
NOMBRES = {"cable": "Cable 1'-T33", "T": "T WF", "lin": "Line 2'-9"}
SOLO_A_MANO = ("uktr", "pcutr")      # in TypTr2, via Python they end up as 0 or 4e9 (seen on 30-Sep)
# initial conditions for unbalanced EMT (the load flow of the case is unbalanced)
INC_EMT = {"iopt_sim": "ins", "iopt_net": "rst", "dtemt": 1.0 / 6400 / 2}   # 78,125 us
XC_OBJ = 42.58          # ohm (50 % of X1 of Line 4-9)

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "validate_wind_farm.txt")
RESPALDO_BASE = os.path.join(DIR, "wind_farm_backup")


def respaldos_existentes():
    """wind_farm_backup.json, _2.json, _3.json ... in order of creation"""
    out, k = [], 1
    while True:
        f = RESPALDO_BASE + (".json" if k == 1 else "_%d.json" % k)
        if not os.path.isfile(f):
            return out
        out.append(f)
        k += 1


# each run with writing leaves its own backup (does not overwrite the previous ones)
RESPALDO = RESPALDO_BASE + (".json" if not respaldos_existentes() else "_%d.json" % (len(respaldos_existentes()) + 1))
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
    return "(none)" if o is None else str(leer(o, "loc_name", str(o)))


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


def mismo(a, b):
    return a is not None and b is not None and ruta(a) == ruta(b)


def fmt(v):
    if isinstance(v, (list, tuple)):
        return "[%d values]" % len(v)
    if isinstance(v, float):
        return "%.6g" % v
    if hasattr(v, "GetClassName"):
        return "%s (%s)" % (nombre(v), clase(v))
    return str(v)


def terminal_de(cub):
    if cub is None:
        return None
    if clase(cub) == "ElmTerm":
        return cub
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def igual(a, b, rel=1e-4):
    if isinstance(a, (list, tuple)) or isinstance(b, (list, tuple)):
        a, b = list(a or []), list(b or [])
        return len(a) == len(b) and all(igual(x, y, rel) for x, y in zip(a, b))
    if isinstance(b, str) or isinstance(a, str):
        return str(a).strip().upper() == str(b).strip().upper()
    try:
        a, b = float(a), float(b)
        return abs(a - b) <= max(1e-6, rel * max(abs(a), abs(b)))
    except Exception:
        return a == b


def unom(t):
    return float(leer(t, "uknom", 0) or 0)


N_OK = [0]
N_MAL = [0]


def ok(txt):
    N_OK[0] += 1
    P("  OK  " + txt)


def mal(txt):
    N_MAL[0] += 1
    P("  !!  " + txt)


# ------------------------------------------------------------ corrections
CAMBIOS = []            # (object, attr, new_value, description)
COPIAS_TIPO = []        # (element, old_type, copy_name, spec)


def plan(o, a, v, desc=""):
    CAMBIOS.append((o, a, v, desc))


# =============================================================================
P("=" * 78)
P("VALIDATION OF THE FARM AND CAPACITOR IN NINE-BUS  |  DRY_RUN = %s  |  RESTAURAR = %s"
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


def buscar_ruta(r):
    raices = [prj]
    try:
        raices.append(app.GetGlobalLibrary())
    except Exception:
        pass
    for raiz in raices:
        if raiz is None:
            continue
        for o in (raiz.GetContents("*", 1) or []):
            if ruta(o) == r:
                return o
    return None


if RESTAURAR:
    if DRY_RUN:
        abortar("RESTAURAR = True requires DRY_RUN = False")
    archivos = respaldos_existentes()
    if not archivos:
        abortar("there are no wind_farm_backup*.json backups next to the script")
    P("  backups (undone from newest to oldest): %s" % [os.path.basename(x) for x in archivos])
    R = []
    for fa in archivos:                    # chronological order; traversed in reverse below
        R += json.load(io.open(fa, encoding="utf-8"))
    objs = [buscar_ruta(r["ruta"]) for r in R]      # resolved BEFORE renaming anything
    for r, o in reversed(list(zip(R, objs))):
        if o is None:
            P("  !! %s not found" % r["ruta"])
            continue
        v = r["antes"]
        if isinstance(v, dict) and "ruta_obj" in v:
            v = buscar_ruta(v["ruta_obj"])
            if v is None:
                P("  !! original object %s not found: %s.%s is left as it is"
                  % (r["antes"]["ruta_obj"], nombre(o), r["attr"]))
                continue
        o.SetAttribute(r["attr"], v)
        P("  %s.%s -> %s" % (nombre(o), r["attr"], fmt(leer(o, r["attr"]))))
    for fa in archivos:
        os.replace(fa, fa + ".used")
    P("END OF RESTORE (the type copies created stay in the library, unused;")
    P("the backups used were renamed to *.json.used).")
    _f.close()
    sys.exit(0)

terms = app.GetCalcRelevantObjects("*.ElmTerm") or []
lineas = app.GetCalcRelevantObjects("*.ElmLne") or []
trafos = app.GetCalcRelevantObjects("*.ElmTr2") or []
asms = app.GetCalcRelevantObjects("*.ElmAsm") or []
comps = app.GetCalcRelevantObjects("*.ElmComp") or []
scaps = app.GetCalcRelevantObjects("*.ElmScap") or []
coups = app.GetCalcRelevantObjects("*.ElmCoup") or []
shnts = app.GetCalcRelevantObjects("*.ElmShnt") or []
por_nombre = {}
for t in terms:
    por_nombre.setdefault(nombre(t), []).append(t)


def barra(n):
    l = por_nombre.get(n, [])
    return l[0] if len(l) == 1 else None


def extremos(o):
    if clase(o) == "ElmTr2":
        return terminal_de(leer(o, "bushv")), terminal_de(leer(o, "buslv"))
    return terminal_de(leer(o, "bus1")), terminal_de(leer(o, "bus2"))


def ramas_en(t, excluir=()):
    out = []
    for o in list(lineas) + list(trafos) + list(scaps) + list(coups):
        a, b = extremos(o)
        if (mismo(a, t) or mismo(b, t)) and not any(mismo(o, x) for x in excluir):
            out.append(o)
    return out


def otro_extremo(o, t):
    a, b = extremos(o)
    return b if mismo(a, t) else a


def en_servicio(o, etq):
    if int(leer(o, "outserv", 0) or 0):
        mal("%s (%s) is OUT OF SERVICE" % (etq, nombre(o)))
        plan(o, "outserv", 0, "put in service")
    else:
        ok("%s in service: %s" % (etq, nombre(o)))


def revisar_tension(t, u, etq):
    if t is None:
        mal("%s: not found" % etq)
        return
    if igual(unom(t), u, 1e-3):
        ok("%s = %s, %.2f kV" % (etq, nombre(t), unom(t)))
    else:
        mal("%s = %s has %.3f kV (expected %.2f kV)" % (etq, nombre(t), unom(t), u))
        plan(t, "uknom", u, "rated voltage of %s" % nombre(t))


def usuarios_tipo(ty):
    n = 0
    for o in list(lineas) + list(trafos) + list(asms):
        if mismo(leer(o, "typ_id"), ty):
            n += 1
    return n


def revisar_tipo(elem, espec, etq, nombre_copia):
    ty = leer(elem, "typ_id")
    if ty is None:
        mal("%s (%s) has no type: type '%s' will be created with the specification"
            % (etq, nombre(elem), nombre_copia))
        COPIAS_TIPO.append((elem, None, nombre_copia, espec))
        return
    faltan = [a for a in espec if leer(ty, a) is None]
    if faltan:
        P("      (attributes that this PowerFactory does not expose in the type are not checked: %s)" % faltan)
    difs = [(a, leer(ty, a), v) for a, v in espec.items()
            if a not in faltan and not igual(leer(ty, a), v)]
    P("      type %s: %s" % (nombre(ty), ", ".join("%s=%s" % (a, fmt(leer(ty, a))) for a in espec)))
    if not difs:
        ok("type of %s matches the specification" % etq)
        return
    for a, v0, v in difs:
        mal("type of %s: %s = %s (expected %s)" % (etq, a, fmt(v0), fmt(v)))
    propio = ruta(ty).startswith(ruta(prj)) and usuarios_tipo(ty) == 1
    if propio:
        for a, v0, v in difs:
            if clase(ty) == "TypTr2" and a in SOLO_A_MANO:
                P("      -> %s: set it BY HAND in the type dialog (writing it by script leaves it "
                  "inconsistent in PowerFactory)" % a)
                continue
            plan(ty, a, v, "type %s" % nombre(ty))
    else:
        P("      -> the type %s: the copy '%s' will be created in the project library"
          % ("is outside the project (global or template library)" if not ruta(ty).startswith(ruta(prj))
             else "used by %d elements" % usuarios_tipo(ty), nombre_copia))
        COPIAS_TIPO.append((elem, ty, nombre_copia, espec))


# =============================================================================
# A. FARM CHAIN
# =============================================================================
P("")
P("A. FARM CHAIN (by topology)")
if len(asms) != 1:
    abortar("found %d ElmAsm machines (expected 1: DFIG_2MW)" % len(asms))
asm = asms[0]
en_servicio(asm, "DFIG")
cub_asm = leer(asm, "bus1")
lv = terminal_de(cub_asm)
revisar_tension(lv, 0.69, "DFIG LV bus")

trf = None
for o in ramas_en(lv):
    if clase(o) == "ElmTr2":
        trf = o
if trf is None:
    abortar("no transformer connected to the DFIG LV bus")
en_servicio(trf, "Turbine transformer")
b1p = otro_extremo(trf, lv)
revisar_tension(b1p, 33.0, "Bus 1' (HV side of the Trf)")
if b1p is not None and mismo(terminal_de(leer(trf, "bushv")), b1p):
    ok("Trf: HV at %s, LV at %s" % (nombre(b1p), nombre(lv)))
else:
    mal("Trf: the HV side (bushv) is not at the 33 kV bus (HV=%s, LV=%s)"
        % (nombre(terminal_de(leer(trf, 'bushv'))), nombre(terminal_de(leer(trf, 'buslv')))))

cables = [o for o in ramas_en(b1p, (trf,)) if clase(o) == "ElmLne"] if b1p else []
if len(cables) != 1:
    abortar("at %s there are %d lines/cables (expected 1: the cable)" % (nombre(b1p), len(cables)))
cable = cables[0]
en_servicio(cable, "Cable")
bt33 = otro_extremo(cable, b1p)
revisar_tension(bt33, 33.0, "Bus T33 (other end of the cable)")

tws = [o for o in ramas_en(bt33, (cable,)) if clase(o) == "ElmTr2"] if bt33 else []
if len(tws) != 1:
    abortar("at %s there are %d transformers (expected 1: T)" % (nombre(bt33), len(tws)))
tw = tws[0]
en_servicio(tw, "T")
b2p = otro_extremo(tw, bt33)
revisar_tension(b2p, 230.0, "Bus 2' (HV side of T)")
if mismo(terminal_de(leer(tw, "bushv")), b2p):
    ok("T: HV at %s, LV at %s" % (nombre(b2p), nombre(bt33)))
else:
    mal("T: the HV side (bushv) is not at the 230 kV bus")

lins = [o for o in ramas_en(b2p, (tw,)) if clase(o) == "ElmLne"] if b2p else []
if len(lins) != 1:
    abortar("at %s there are %d lines (expected 1: the 2'-9)" % (nombre(b2p), len(lins)))
lin = lins[0]
en_servicio(lin, "Line 2'-9")
b9 = otro_extremo(lin, b2p)
if nombre(b9) == "Bus 9":
    ok("Line 2'-9 reaches Bus 9")
else:
    mal("the line leaving %s reaches %s (expected Bus 9)" % (nombre(b2p), nombre(b9)))
otras = [o for o in ramas_en(b2p, (tw, lin))] + [o for o in ramas_en(b1p, (trf, cable))] + \
        [o for o in ramas_en(bt33, (cable, tw))]
for o in otras:
    mal("extra element connected to the chain: %s (%s) - check whether it is superfluous" % (nombre(o), clase(o)))
for t in (lv, b1p, bt33, b2p):
    en_servicio(t, "bus %s" % nombre(t))

# =============================================================================
# B. DATA
# =============================================================================
P("")
P("B. DATA AGAINST THE SPECIFICATION")
P("  DFIG %s: type %s, frequ %s Hz, sgn %s kVA, ngnum %s, pgini %s MW/machine, qgini %s"
  % (nombre(asm), nombre(leer(asm, "typ_id")), fmt(leer(leer(asm, "typ_id"), "frequ")),
     fmt(leer(leer(asm, "typ_id"), "sgn")), fmt(leer(asm, "ngnum")), fmt(leer(asm, "pgini")),
     fmt(leer(asm, "qgini"))))
if igual(leer(leer(asm, "typ_id"), "frequ"), F_RED):
    ok("DFIG type at %.0f Hz" % F_RED)
else:
    mal("DFIG type is not %.0f Hz (not corrected: check by hand)" % F_RED)
for a, v in (("ngnum", N_MAQ), ("pgini", PGINI)):
    if igual(leer(asm, a), v):
        ok("DFIG %s = %s" % (a, fmt(v)))
    else:
        mal("DFIG %s = %s (expected %s)" % (a, fmt(leer(asm, a)), fmt(v)))
        plan(asm, a, v, "DFIG")
if igual(leer(trf, "ntnum", 1), N_MAQ):
    ok("Turbine transformer: %d in parallel" % N_MAQ)
else:
    mal("Turbine transformer: ntnum = %s (expected %d)" % (fmt(leer(trf, "ntnum")), N_MAQ))
    plan(trf, "ntnum", N_MAQ, "Trf")
revisar_tipo(trf, ESPEC_TRF, "Turbine transformer", "TypTr2 WT 2.5MVA 33/0.69 YNyn0")
_ty = leer(trf, "typ_id")
if _ty is not None and ruta(_ty).startswith(ruta(prj)) and usuarios_tipo(_ty) == 1 \
        and nombre(_ty) != "TypTr2 WT 2.5MVA 33/0.69 YNyn0" and not any(x[0] is trf for x in COPIAS_TIPO):
    P("  ->  the Trf type is named '%s' but is already 33/0.69 kV: it is renamed" % nombre(_ty))
    plan(_ty, "loc_name", "TypTr2 WT 2.5MVA 33/0.69 YNyn0", "type name")
revisar_tipo(tw, ESPEC_T, "T", "TypTr2 T 250MVA 230/33 YNd1")
for o, n in ((tw, "T"),):
    if int(leer(o, "ntnum", 1) or 1) != 1:
        mal("%s: ntnum = %s (expected 1)" % (n, leer(o, "ntnum")))
        plan(o, "ntnum", 1, n)
P("      earthing of T (report only): %s" % ", ".join(
    "%s=%s" % (a, fmt(leer(tw, a))) for a in ("cgnd_h", "cgnd_l", "re0tr_h", "xe0tr_h", "cpeter_h")
    if leer(tw, a) is not None))
revisar_tipo(cable, ESPEC_CABLE, "Cable", "TypLne Cable 33kV Bera")
revisar_tipo(lin, ESPEC_LIN, "Line 2'-9", "TypLne Line 2'-9 Bera")
for o, L, n in ((cable, LONG_CABLE, "Cable"), (lin, LONG_LIN, "Line 2'-9")):
    if igual(leer(o, "dline"), L):
        ok("%s: length %.1f km" % (n, L))
    else:
        mal("%s: length %s km (expected %.1f)" % (n, fmt(leer(o, "dline")), L))
        plan(o, "dline", L, n)
    if int(leer(o, "nlnum", 1) or 1) != 1:
        mal("%s: %s parallel circuits (expected 1)" % (n, leer(o, "nlnum")))
        plan(o, "nlnum", 1, n)
P("      EMT model of the cable (report only): %s" % ", ".join(
    "%s=%s" % (a, fmt(leer(cable, a))) for a in ("i_dist", "i_model", "imodel") if leer(cable, a) is not None))

# =============================================================================
# C. DFIG CONTROL
# =============================================================================
P("")
P("C. DFIG CONTROL (composite)")
TPL_NOMBRE = "DIgSILENT DFIG WTG 2.0MW 50Hz"
_tpl = [None]


def estado_en_template(nb):
    if _tpl[0] is None:
        try:
            for o in (app.GetGlobalLibrary().GetContents("*.IntTemplate", 1) or []):
                if nombre(o) == TPL_NOMBRE:
                    _tpl[0] = o
                    break
        except Exception:
            pass
    if _tpl[0] is None or nb == "__cargar__":
        return None
    for c in (_tpl[0].GetContents("*.ElmComp", 1) or []):
        for o in (leer(c, "pelm") or []):
            if o is not None and clase(o) == "ElmDsl" and nombre(o) == nb:
                return int(leer(o, "outserv", 0) or 0)
    return None


comp = next((c for c in comps if any(mismo(e, asm) for e in (leer(c, "pelm") or []) if e is not None)), None)
if comp is None:
    mal("no composite (ElmComp) contains the DFIG in its slots: the control is NOT connected")
else:
    pelm = list(leer(comp, "pelm") or [])
    vacios = [i for i, e in enumerate(pelm) if e is None]
    P("  composite %s: %d slots, %d empty" % (nombre(comp), len(pelm), len(vacios)))
    if vacios:
        mal("empty slots in %s: %s" % (nombre(comp), vacios))
    else:
        ok("all slots filled")
    en_servicio(comp, "composite")
    for e in pelm:
        if e is None:
            continue
        c, n = clase(e), nombre(e)
        if c == "ElmDsl" and int(leer(e, "outserv", 0) or 0):
            en_tpl = estado_en_template(n)
            if en_tpl == 1:
                ok("block %s out of service, SAME as in the original template (it comes like that)" % n)
            else:
                mal("block %s out of service (in the original template: %s)"
                    % (n, {0: "IN service", None: "not found"}.get(en_tpl, en_tpl)))
        if c == "ElmPhi__pll" or (c == "StaVmea" and "grid" in n.lower()):
            ref = leer(e, "pbusbar")
            if mismo(terminal_de(ref), lv):
                ok("%s measures at %s" % (n, nombre(lv)))
            else:
                mal("%s points to %s (expected bus %s)" % (n, fmt(ref), nombre(lv)))
                plan(e, "pbusbar", lv, n)
        if c == "StaPqmea" or (c == "StaVmea" and "generator" in n.lower()):
            at = "pcubic" if c == "StaPqmea" else "pbusbar"
            ref = leer(e, at)
            if mismo(ref, cub_asm):
                ok("%s measures at the DFIG cubicle" % n)
            else:
                mal("%s.%s points to %s (expected the DFIG cubicle at %s)" % (n, at, fmt(ref), nombre(lv)))
                plan(e, at, cub_asm, n)

# =============================================================================
# C2. DFIG AGAINST THE ORIGINAL TEMPLATE (type, machine, blocks, measurements)
# =============================================================================
P("")
P("C2. DFIG AGAINST THE ORIGINAL TEMPLATE '%s'" % TPL_NOMBRE)
estado_en_template("__cargar__")
tpl = _tpl[0]
ATR_TIPO_ASM = ["sgn", "ugn", "cosn", "nppol", "i_mode", "i_cage", "rstr", "xstr", "xm", "xmrtr",
                "rrtrA", "xrtrA", "rrtrB", "xrtrB", "rtox", "anend", "aiazn", "amazn", "amkzn", "J",
                "pgn", "frequ"]
ATR_ASM = ["qgini", "av_mode", "usetp", "i_mot", "mode_inp", "pf_recap"]
if tpl is None:
    mal("template not found in the global library: cannot compare parameters")
else:
    t_asm = (tpl.GetContents("*.ElmAsm", 1) or [None])[0]
    t_ty = leer(t_asm, "typ_id")
    ty_asm = leer(asm, "typ_id")
    # machine type
    d_ty = [(a, leer(ty_asm, a), leer(t_ty, a)) for a in ATR_TIPO_ASM
            if leer(t_ty, a) is not None and not igual(leer(ty_asm, a), leer(t_ty, a))]
    if not d_ty:
        ok("machine type %s = template type (%d parameters)" % (nombre(ty_asm), len(ATR_TIPO_ASM)))
    for a, v, vt in d_ty:
        mal("machine type: %s = %s (template %s)" % (a, fmt(v), fmt(vt)))
        if ruta(ty_asm).startswith(ruta(prj)) and usuarios_tipo(ty_asm) == 1:
            plan(ty_asm, a, vt, "DFIG type = template")
    # machine element (except ngnum, pgini, connection)
    d_asm = [(a, leer(asm, a), leer(t_asm, a)) for a in ATR_ASM
             if leer(t_asm, a) is not None and not igual(leer(asm, a), leer(t_asm, a))]
    if not d_asm:
        ok("DFIG element = template in %s" % ", ".join(ATR_ASM))
    for a, v, vt in d_asm:
        mal("DFIG element: %s = %s (template %s)" % (a, fmt(v), fmt(vt)))
        plan(asm, a, vt, "DFIG = template")
    cpm = leer(asm, "c_pmod")
    if comp is not None:
        if mismo(cpm, comp):
            ok("the DFIG points to its composite (c_pmod = %s)" % nombre(comp))
        else:
            mal("c_pmod of the DFIG = %s (expected %s)" % (fmt(cpm), nombre(comp)))
            plan(asm, "c_pmod", comp, "link to the composite")
    # blocks and measurements: ONLY the elements of the template composite (its pelm), not
    # any object with the same name inside the template folder
    t_comps = [c for c in (tpl.GetContents("*.ElmComp", 1) or [])
               if any(e is not None and clase(e) == "ElmAsm" for e in (leer(c, "pelm") or []))]
    P("  template used: %s" % ruta(tpl))
    P("  template composites with a machine in their slots: %d %s"
      % (len(t_comps), [nombre(c) for c in t_comps]))
    t_elems = {}
    duplicados = set()
    if t_comps:
        for e in (leer(t_comps[0], "pelm") or []):
            if e is None:
                continue
            k = (clase(e), nombre(e))
            if k in t_elems:
                duplicados.add(k)
            t_elems[k] = e
    otros_tpl = [o for o in (app.GetGlobalLibrary().GetContents("*.IntTemplate", 1) or [])
                 if nombre(o) == TPL_NOMBRE]
    if len(otros_tpl) > 1:
        mal("there are %d templates named '%s' in the global library: %s"
            % (len(otros_tpl), TPL_NOMBRE, [ruta(o) for o in otros_tpl]))
    if len(t_comps) != 1 or duplicados:
        mal("the template reference is ambiguous (composites %d, repeated names %s): "
            "differences are reported but NOT corrected" % (len(t_comps), sorted(duplicados)))
    ambiguo = len(t_comps) != 1 or bool(duplicados) or len(otros_tpl) > 1
    ATR_MED = {"StaPqmea": ["i_mode", "i_orient"], "StaVmea": ["i_mode", "Unom"],
               "ElmPhi__pll": ["Kp", "Ki"]}

    def nombres_param(dsl):
        blk = leer(dsl, "typ_id")
        sp = leer(blk, "sParams") if blk is not None else None
        txt = sp if isinstance(sp, str) else ",".join(map(str, sp or []))
        return [s.strip() for s in txt.split(",") if s.strip()]

    for e in (list(leer(comp, "pelm") or []) if comp is not None else []):
        if e is None or clase(e) not in ("ElmDsl", "StaPqmea", "StaVmea", "ElmPhi__pll"):
            continue
        te = t_elems.get((clase(e), nombre(e)))
        if te is None:
            mal("%s (%s) does not exist in the template composite: not compared" % (nombre(e), clase(e)))
            continue
        if clase(e) == "ElmDsl":
            if nombre(leer(e, "typ_id")) != nombre(leer(te, "typ_id")):
                mal("block %s uses definition %s (template %s)"
                    % (nombre(e), nombre(leer(e, "typ_id")), nombre(leer(te, "typ_id"))))
            pv, pt = list(leer(e, "params") or []), list(leer(te, "params") or [])
            nom_p = nombres_param(e)
            if igual(pv, pt):
                ok("block %-24s %2d parameters = template" % (nombre(e), len(pt)))
            else:
                dif = [(i, a, b) for i, (a, b) in enumerate(zip(pv, pt)) if not igual(a, b)]
                mal("block %s differs from the template (NOT corrected; decide by hand):" % nombre(e))
                for i, a, b in dif:
                    P("          %-14s project = %-8s template = %s"
                      % (nom_p[i] if i < len(nom_p) else "param[%d]" % i, fmt(a), fmt(b)))
                if len(pv) != len(pt):
                    P("          length %d (project) vs %d (template)" % (len(pv), len(pt)))
        else:
            for a in ATR_MED[clase(e)]:
                if leer(te, a) is None:
                    continue
                if igual(leer(e, a), leer(te, a)):
                    ok("%s.%s = %s (template)" % (nombre(e), a, fmt(leer(e, a))))
                else:
                    mal("%s.%s = %s (template %s)" % (nombre(e), a, fmt(leer(e, a)), fmt(leer(te, a))))
                    if not ambiguo:
                        plan(e, a, leer(te, a), "%s = template" % nombre(e))
            if clase(e) == "StaPqmea" and leer(te, "Snom") is not None:
                esperado = N_MAQ * float(leer(te, "Snom"))
                if igual(leer(e, "Snom"), esperado):
                    ok("%s.Snom = %s MVA (= %d machines x %s MVA)" % (nombre(e), fmt(esperado), N_MAQ,
                                                                    fmt(leer(te, "Snom"))))
                else:
                    mal("%s.Snom = %s MVA; with %d machines it must be %s MVA (in Mod(7) this error "
                        "prevented the turbine from initialising)" % (nombre(e), fmt(leer(e, "Snom")), N_MAQ, fmt(esperado)))
                    plan(e, "Snom", esperado, "base of the PQ measurement of the aggregated farm")

# =============================================================================
# G. BASE NETWORK (9 buses): frequencies, lines, dispatch and loads (report only)
# =============================================================================
P("")
P("G. BASE NETWORK OF THE 9-BUS SYSTEM (report only)")
for n in (prj.GetContents("*.ElmNet", 1) or []):
    if nombre(n) == PROYECTO:
        (ok if igual(leer(n, "frnom"), F_RED) else mal)("red %s a %s Hz" % (nombre(n), fmt(leer(n, "frnom"))))
tipos_vistos = {}
for o in list(lineas) + list(trafos) + list(asms):
    ty = leer(o, "typ_id")
    if ty is not None:
        tipos_vistos[ruta(ty)] = ty
malf = [(nombre(t), fmt(leer(t, "frnom", leer(t, "frequ")))) for t in tipos_vistos.values()
        if not igual(leer(t, "frnom", leer(t, "frequ")), F_RED)]
if malf:
    mal("types not at %.0f Hz: %s" % (F_RED, malf))
else:
    ok("the %d types in use are at %.0f Hz" % (len(tipos_vistos), F_RED))
LIN9 = {"Line 4-5": (5.29, 44.965, 332.70, 100.0), "Line 4-9": (16.928, 85.169, 578.45, 189.4),
        "Line 5-6": (8.993, 48.668, 298.69, 108.2), "Line 6-7": (20.631, 89.93, 676.75, 200.0),
        "Line 7-8": (6.2951, 53.3232, 395.08, 118.6), "Line 8-9": (4.4965, 38.088, 281.66, 84.7)}
for nl, (R1, X1, B1, L) in LIN9.items():
    l = next((x for x in lineas if nombre(x) == nl), None)
    ty = leer(l, "typ_id") if l is not None else None
    if ty is None:
        mal("%s not found or without type" % nl)
        continue
    Lr = float(leer(l, "dline"))
    tot = {a: float(leer(ty, a, 0) or 0) * Lr for a in ("rline", "xline", "bline", "rline0", "xline0", "bline0")}
    bien = (igual(Lr, L, 2e-3) and igual(tot["rline"], R1, 1e-3) and igual(tot["xline"], X1, 1e-3)
            and igual(tot["bline"], B1, 1e-3) and igual(tot["xline0"] / X1, 2.817, 2e-3)
            and igual(tot["bline0"] / B1, 0.6, 1e-3))
    (ok if bien else mal)("%s: %.1f km, Z1 = %.3f + j%.3f, B1 = %.2f uS, X0/X1 = %.3f, B0/B1 = %.2f"
                          % (nl, Lr, tot["rline"], tot["xline"], tot["bline"], tot["xline0"] / X1,
                             tot["bline0"] / B1 if B1 else 0))
GENS = {"G1": None, "G2": 163.0, "G3": 85.0}
for g in (app.GetCalcRelevantObjects("*.ElmSym") or []):
    esperado = GENS.get(nombre(g))
    pg = float(leer(g, "pgini", 0) or 0) * float(leer(g, "ngnum", 1) or 1)
    txt = "%s: pgini x ngnum = %.1f MW, in service = %s" % (nombre(g), pg, not int(leer(g, "outserv", 0) or 0))
    if esperado is None:
        P("  ..  %s (slack)" % txt)
    else:
        (ok if igual(pg, esperado, 1e-3) else mal)(txt + " (example: %.1f)" % esperado)
CARGAS = {"Load 4": (125.0, 50.0), "Load 6": (90.0, 30.0), "Load 8": (100.0, 35.0)}
for c in (app.GetCalcRelevantObjects("*.ElmLod") or []):
    e = CARGAS.get(nombre(c))
    pq = (float(leer(c, "plini", 0) or 0), float(leer(c, "qlini", 0) or 0))
    if e is None:
        mal("unexpected load: %s = %.1f MW / %.1f Mvar" % (nombre(c), pq[0], pq[1]))
    else:
        (ok if igual(pq[0], e[0], 1e-3) and igual(pq[1], e[1], 1e-3) else mal)(
            "%s = %.1f MW / %.1f Mvar (example %.0f / %.0f)" % (nombre(c), pq[0], pq[1], e[0], e[1]))

# =============================================================================
# D. SERIES CAPACITOR
# =============================================================================
P("")
P("D. SERIES CAPACITOR IN LINE 4-9")
l49 = next((l for l in lineas if nombre(l) == "Line 4-9"), None)
c9 = None
if l49 is None:
    mal("Line 4-9 not found")
else:
    a, b = extremos(l49)
    P("  Line 4-9 connects %s - %s" % (nombre(a), nombre(b)))
    en_servicio(l49, "Line 4-9")
if not scaps:
    mal("there is no series capacitor (ElmScap)")
    for s in shnts:
        P("      (there is a shunt element %s at %s: a shunt capacitor does NOT work)"
          % (nombre(s), nombre(terminal_de(leer(s, "bus1")))))
elif len(scaps) > 1:
    mal("there are %d series capacitors: %s (expected 1)" % (len(scaps), [nombre(s) for s in scaps]))
for s in scaps:
    a, b = extremos(s)
    en_servicio(s, "series capacitor")
    P("      data read: %s" % ", ".join("%s=%s" % (x, fmt(leer(s, x))) for x in
          ("ucn", "Ucn", "curn", "Curn", "xcap", "xrea", "capa", "bcap", "tandc", "g0g1", "b0b1",
           "i_sym", "iopt_bal") if leer(s, x) is not None))
    c9 = b if nombre(a) == "Bus 9" else a if nombre(b) == "Bus 9" else None
    if c9 is None:
        mal("%s connects %s - %s: it is not connected to Bus 9" % (nombre(s), nombre(a), nombre(b)))
        continue
    ok("%s between Bus 9 and %s" % (nombre(s), nombre(c9)))
    revisar_tension(c9, 230.0, "intermediate bus of the capacitor")
    en_servicio(c9, "bus %s" % nombre(c9))
    # what is connected to the intermediate bus: only capacitor, bypass and Line 4-9
    en_c9 = ramas_en(c9)
    extras = [o for o in en_c9 if not (mismo(o, s) or mismo(o, l49) or
                                        (clase(o) == "ElmCoup" and
                                         set(nombre(x) for x in extremos(o)) == {"Bus 9", nombre(c9)}))]
    for o in extras:
        mal("extra element at %s: %s (%s)" % (nombre(c9), nombre(o), clase(o)))
    otros_c9 = [o for o in list(app.GetCalcRelevantObjects("*.ElmLod") or []) +
                list(app.GetCalcRelevantObjects("*.ElmSym") or []) + list(shnts)
                if mismo(terminal_de(leer(o, "bus1")), c9)]
    for o in otros_c9:
        mal("there is %s (%s) connected to %s" % (nombre(o), clase(o), nombre(c9)))
    if not extras and not otros_c9:
        ok("at %s there are only the capacitor, the bypass and Line 4-9" % nombre(c9))
    if l49 is not None:
        e49 = extremos(l49)
        if any(mismo(x, c9) for x in e49) and any(nombre(x) == "Bus 4" for x in e49):
            ok("Line 4-9 goes from %s to Bus 4 (in series with the capacitor)" % nombre(c9))
        else:
            mal("Line 4-9 does not go from %s to Bus 4: the capacitor is not in series with the line" % nombre(c9))
    byp = [o for o in coups if set(nombre(x) for x in extremos(o)) == {"Bus 9", nombre(c9)}]
    if not byp:
        mal("there is no bypass switch (ElmCoup) between Bus 9 and %s" % nombre(c9))
    elif len(byp) > 1:
        mal("there are %d switches between Bus 9 and %s" % (len(byp), nombre(c9)))
    for o in byp:
        P("      bypass %s: switch type %s, on_off = %s" % (nombre(o), leer(o, "aUsage"), leer(o, "on_off")))
        if int(leer(o, "on_off", 0) or 0) == 0:
            ok("bypass %s OPEN (capacitor in service)" % nombre(o))
        else:
            mal("bypass %s CLOSED: the capacitor is bypassed" % nombre(o))
            plan(o, "on_off", 0, "open the capacitor bypass")
    P("      target: Xc = %.2f ohm (50 %% of X1 of Line 4-9; at 50 Hz C = %.2f uF); measured in the load flow (F)"
      % (XC_OBJ, 1e6 / (2 * math.pi * F_RED * XC_OBJ)))
    P("      MOV (varistor) in parallel: pending, not checked yet")

# =============================================================================
# E. NAMES
# =============================================================================
P("")
P("E. NAMES")
todos = {(clase(o), nombre(o)) for o in list(lineas) + list(trafos)}
for o, clave in ((cable, "cable"), (tw, "T"), (lin, "lin")):
    nn = NOMBRES[clave]
    if nombre(o) == nn:
        ok("%s is already named %s" % (clase(o), nn))
    elif (clase(o), nn) in todos:
        mal("%s not renamed to '%s': another one with that name already exists" % (nombre(o), nn))
    else:
        P("  ->  %s -> %s" % (nombre(o), nn))
        plan(o, "loc_name", nn, "nombre")

# =============================================================================
# F. LOAD FLOW AND SHORT CIRCUIT
# =============================================================================
ldf = app.GetFromStudyCase("ComLdf")


def cmath_rect(mod, ang_deg):
    return complex(mod * math.cos(math.radians(ang_deg)), mod * math.sin(math.radians(ang_deg)))


def pot(o, pq, lado):
    """three-phase power: m:Psum if it exists (unbalanced load flow gives m:P per phase)"""
    v = leer(o, "m:%ssum:%s" % (pq, lado))
    return v if v is not None else leer(o, "m:%s:%s" % (pq, lado))


def inicializar(titulo):
    P("")
    P(titulo)
    inc = app.GetFromStudyCase("ComInc")
    if inc is None:
        P("  (no ComInc)")
        return
    w = app.GetOutputWindow()
    try:
        if w:
            w.Clear()
    except Exception:
        pass
    P("  ComInc: type %s, network %s, RMS step %s s, EMT step %s s" % (
        leer(inc, "iopt_sim"), leer(inc, "iopt_net"), fmt(leer(inc, "dtgrd")), fmt(leer(inc, "dtemt"))))
    rc = inc.Execute()
    errores = []
    try:
        errores = [str(m) for m in (w.GetContent() or []) if str(m).strip().lower().startswith("err")] if w else []
    except Exception:
        pass
    if rc == 0 and not errores:
        ok("initial conditions without errors (ComInc = 0 and no 'err' line)")
    else:
        mal("ComInc = %s with %d error lines" % (rc, len(errores)))
        for m in errores[:20]:
            P("        " + m)
    for a in ("s:speed", "s:psie", "c:slip"):
        if leer(asm, a) is not None:
            P("      DFIG %s = %s" % (a, fmt(leer(asm, a))))


def flujo(titulo):
    P("")
    P(titulo)
    rc = ldf.Execute()
    P("  ComLdf -> %s (0 = convergio)" % rc)
    if rc != 0:
        return
    P("  DFIG (%d machines): P = %s MW, Q = %s Mvar (three-phase)" % (
        int(leer(asm, "ngnum", 1) or 1), fmt(pot(asm, "P", "bus1")), fmt(pot(asm, "Q", "bus1"))))
    for t in (lv, b1p, bt33, b2p, b9):
        P("  %-12s U = %s pu  ang = %s deg" % (nombre(t), fmt(leer(t, "m:u")), fmt(leer(t, "m:phiu"))))
    for o in (trf, cable, tw, lin):
        P("  %-14s P = %s MW  Q = %s Mvar  loading = %s %%" % (
            nombre(o), fmt(pot(o, "P", "bus1" if clase(o) == "ElmLne" else "bushv")),
            fmt(pot(o, "Q", "bus1" if clase(o) == "ElmLne" else "bushv")),
            fmt(leer(o, "c:loading"))))
    for g in (app.GetCalcRelevantObjects("*.ElmSym") or []):
        P("  %-14s P = %s MW  Q = %s Mvar" % (nombre(g), fmt(pot(g, "P", "bus1")), fmt(pot(g, "Q", "bus1"))))
        pg = pot(g, "P", "bus1")
        if pg is not None and float(pg) < 0:
            mal("%s absorbs %.1f MW (works as a motor): dispatch with the farm still to be decided"
                % (nombre(g), -float(pg)))
    try:
        du = abs(float(leer(bt33, "m:u")) - float(leer(b2p, "m:u")))
        pt = abs(float(pot(tw, "P", "bushv") or 0))
        if pt > 10 and du < 1e-4:
            mal("T WF carries %.0f MW without voltage drop (%.1e pu): its impedance is zero" % (pt, du))
    except Exception:
        pass
    for s in scaps:
        a, b = extremos(s)
        try:
            def fasor(t):
                ul = leer(t, "m:Ul")
                if ul is None:
                    ul = float(leer(t, "m:u", leer(t, "m:u1"))) * unom(t)
                ang = leer(t, "m:phiu")
                if ang is None:
                    ang = leer(t, "m:phiu1")
                return cmath_rect(float(ul) / math.sqrt(3), float(ang))
            va, vb = fasor(a), fasor(b)
            i = leer(s, "m:I:bus1")
            if i is None:
                i = leer(s, "m:I1:bus1")
            i = float(i)
            P("  capacitor %s: I = %.3f kA, |dV| = %.2f kV phase, loading = %s %%"
              % (nombre(s), i, abs(va - vb), fmt(leer(s, "c:loading"))))
            if i < 1e-3:
                mal("no current flows through the capacitor (bypass closed or line open)")
                continue
            xc = abs(va - vb) / i
            (ok if igual(xc, XC_OBJ, 0.05) else mal)(
                "capacitor %s: |dV|/I = %.2f ohm measured in the load flow (target %.1f ohm, tolerance 5 %%)"
                % (nombre(s), xc, XC_OBJ))
        except Exception as exc:
            P("  (could not measure the capacitor reactance from the load flow: %s)" % exc)


def cortocircuito(titulo):
    P("")
    P(titulo)
    shc = app.GetFromStudyCase("ComShc")
    guard = {a: leer(shc, a) for a in ("iopt_shc", "iopt_allbus")}
    try:
        for tipo, etq in (("3psc", "3F"), ("spgf", "1F-T")):
            shc.SetAttribute("iopt_shc", tipo)
            shc.SetAttribute("iopt_allbus", 1)
            rc = shc.Execute()
            for t in (b9, b2p):
                sk = leer(t, "m:Skss")
                extra = ("   SCR (200 MW) = %.1f" % (float(sk) / 200.0)) if (etq == "3F" and sk) else ""
                P("  %-5s %-12s Ik'' = %s kA   Sk'' = %s MVA%s   (rc %s)"
                  % (etq, nombre(t), fmt(leer(t, "m:Ikss")), fmt(sk), extra, rc))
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
P("H. STUDY CASE: INITIAL CONDITIONS FOR EMT")
_inc = app.GetFromStudyCase("ComInc")
if _inc is not None:
    for a_, v_ in INC_EMT.items():
        if leer(_inc, a_) is None:
            P("  ..  ComInc.%s does not exist in this version (not touched)" % a_)
        elif igual(leer(_inc, a_), v_):
            ok("ComInc.%s = %s" % (a_, fmt(v_)))
        else:
            mal("ComInc.%s = %s (for unbalanced EMT: %s)" % (a_, fmt(leer(_inc, a_)), fmt(v_)))
            plan(_inc, a_, v_, "EMT initial conditions")

flujo("F. LOAD FLOW (current state)")
cortocircuito("   SHORT CIRCUIT (current state; Bera: SCR 12.9 strong grid, 2.4 weak grid)")
if ldf.Execute() == 0:
    inicializar("   SIMULATION INITIAL CONDITIONS (current state)")

# =============================================================================
# SUMMARY / APPLY
# =============================================================================
P("")
P("SUMMARY: %d OK, %d observations" % (N_OK[0], N_MAL[0]))
P("PLANNED CORRECTIONS: %d attribute changes, %d type copies" % (len(CAMBIOS), len(COPIAS_TIPO)))
for o, a, v, d in CAMBIOS:
    P("   %-28s %-8s %s -> %s   (%s)" % (nombre(o), a, fmt(leer(o, a)), fmt(v), d))
for e, ty, nc, esp in COPIAS_TIPO:
    P("   %s -> '%s' with the specification and assign it to %s"
      % ("create new type" if ty is None else "copy type %s" % nombre(ty), nc, nombre(e)))

if DRY_RUN or (not CAMBIOS and not COPIAS_TIPO):
    P("")
    P("END (nothing was written). %s" % ("If it looks right: DRY_RUN = False." if (CAMBIOS or COPIAS_TIPO)
                                         else "Nothing to correct."))
    _f.close()
    sys.exit(0)


def valor_json(v):
    if hasattr(v, "GetClassName"):
        return {"ruta_obj": ruta(v)}
    return v


FALLIDOS = []
RELACIONADOS = {"TypTr2": ["strn", "uktr", "uktrr", "pcutr", "uk0tr", "ur0tr", "uk0rtr", "zx0hl_n",
                           "rtox0_n", "itrdl", "i_uk", "tr2cn_h", "tr2cn_l", "nt2ag"]}


def escribir_seguro(o, a, v, d):
    """writes, reads back; if it does not stick, retries once and if it is still wrong it records it
    (with the related attributes) and continues with the rest instead of aborting"""
    antes = leer(o, a)
    err = None
    for intento in (1, 2):
        try:
            o.SetAttribute(a, v)
        except Exception as exc:
            err = exc
        despues = leer(o, a)
        bien = mismo(despues, v) if hasattr(v, "GetClassName") else igual(despues, v)
        if bien:
            break
    P("   %-28s %-8s %s -> %s  %s" % (nombre(o), a, fmt(antes), fmt(despues),
                                    "OK" if bien else "<<< DID NOT STICK (%s)" % (err or "PowerFactory changed it")))
    if not bien:
        FALLIDOS.append((o, a, v, despues))
        rel = RELACIONADOS.get(clase(o), [])
        if rel:
            P("        related attributes: %s" % ", ".join(
                "%s=%s" % (x, fmt(leer(o, x))) for x in rel if leer(o, x) is not None))
    return bien


R = []
for o, a, v, d in CAMBIOS:
    R.append({"ruta": ruta(o), "attr": a, "antes": valor_json(leer(o, a))})
for e, ty, nc, esp in COPIAS_TIPO:
    R.append({"ruta": ruta(e), "attr": "typ_id", "antes": valor_json(ty)})
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))
P("")
P("BACKUP: %s (%d values)" % (RESPALDO, len(R)))

P("")
P("APPLYING")
equip = app.GetProjectFolder("equip")
for e, ty, nc, esp in COPIAS_TIPO:
    previo = [x for x in (equip.GetContents("*", 1) or []) if nombre(x) == nc]
    if previo:
        nuevo = previo[0]
        P("   '%s' already exists in the library (from a previous run): reused" % nc)
    elif ty is None:
        cls_t = "TypLne" if clase(e) == "ElmLne" else "TypTr2"
        nuevo = equip.CreateObject(cls_t, nc)
    else:
        nuevo = equip.AddCopy(ty, nc)
    if nuevo is None:
        abortar("could not copy type %s" % nombre(ty))
    for a, v in esp.items():
        if leer(nuevo, a) is None:
            continue
        escribir_seguro(nuevo, a, v, "type %s" % nc)
    e.SetAttribute("typ_id", nuevo)
    P("   %s: new type %s" % (nombre(e), ruta(nuevo)))
for o, a, v, d in CAMBIOS:
    escribir_seguro(o, a, v, d)

if FALLIDOS:
    P("")
    P("%d VALUES COULD NOT BE WRITTEN (the rest did stick):" % len(FALLIDOS))
    for o, a, v, quedo in FALLIDOS:
        P("   %s.%s: requested %s, got %s" % (nombre(o), a, fmt(v), fmt(quedo)))
    P("   -> set them by hand in the PowerFactory dialog and run again in DRY_RUN.")

# final backup with the FINAL paths (names may have changed)
for r, (o, a, v, d) in zip(R, CAMBIOS):
    r["ruta"] = ruta(o)
for r, (e, ty, nc, esp) in zip(R[len(CAMBIOS):], COPIAS_TIPO):
    r["ruta"] = ruta(e)
with io.open(RESPALDO, "w", encoding="utf-8") as fh:
    fh.write(json.dumps(R, indent=1, ensure_ascii=False))

flujo("LOAD FLOW AFTER CORRECTING")
cortocircuito("   SHORT CIRCUIT AFTER CORRECTING")
if ldf.Execute() == 0:
    inicializar("   INITIAL CONDITIONS AFTER CORRECTING")
P("")
P("END. You can open PowerFactory now: the changes are saved.")
P("Run again with DRY_RUN = True to confirm that nothing is left to correct.")
_f.close()
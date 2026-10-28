"""
VALIDATION BATCHES OF THE NINE-BUS DATASET (v1.8, 24-Oct-2026). Run with the Python 3.9 of PowerFactory and with the
PowerFactory interface CLOSED, from any folder (next to validation_utils.py):

    py -3.9 generate_validation_runs.py EVENTOS prueba        (or: EVENTOS completo, CONVERGENCIA completo,
                                                               CONVERGENCIA_FINA completo ...)

LOTE = "CONVERGENCIA_FINA" (DFIG diagnostic): 3 F1 cases with DFIG (loc7 bc at 8 and 9 m/s, loc5 abcg at 11 m/s)
    with the production step, /2, /4, /8 and /16, as in CONVERGENCIA. Output in convergencia_fina/.

There is no need to edit this file: the batch and the mode are given as arguments (if it is edited, its fingerprint
changes and a half-finished run cannot be resumed).

It uses EXACTLY the campaign generator (it checks its SHA-256 before touching anything): it runs its
definitions section (connection, DFIG / SYNC_EQ / SIN_PARQUE variants, events, reading of results) and replaces only the
main loop. Nothing is written in the campaign folder.

LOTE = "CONVERGENCIA"  (G5, gate T14.6 of the master plan)
    11 campaign cases, each with the production EMT step, /2 and /4:
      - campaign equivalents of the 5 anchors: F1_loc5_abcg (DFIG 8 and 11 m/s), F1_loc7_abcg (11), F1_loc7_bc (8 and 9)
      - sentinels F2_L89_{10,50,90}_bc_R0p01, DFIG and SYNC_EQ at 11 m/s (includes the frequency drift of SYNC_EQ)
    Output: D:/Dataset/certificacion/convergencia_campana/paso_1|paso_2|paso_4/<id>__<variant>.csv
      - integracion.json: dtemt READ BACK from PowerFactory after changing it.
      - The ElmRes stores every solver step; the fault is moved to the closest production step
        (<= 39 us; the same instant in the three steps).
      - Production: each row is the NATIVE sample closest to the grid T/128 (F1) or T/64 (F2) (t_nativo_s).
        Those instants are stored in malla_referencia/<case>.json.
      - /2 and /4: PowerFactory takes two sub-steps proportional to its step at each event, so after the fault there
        are no common native instants. The values are linearly INTERPOLATED from the fine native solution to those
        same instants; cota_interpolacion.jsonl stores an EMPIRICAL ESTIMATOR of the interpolation error.
      - t_efectivo_s (all runs): real instant of each row; G5 requires it to coincide between runs.
      - nativo/<case>.csv.gz: the original native samples of the V/I channels (to repeat the analysis).
      - paridad_lectura.jsonl: fast reading (ComRes) versus GetValue; above PARIDAD_MAX the run aborts.
      - tiempo_nativo_resumen.jsonl: actual solver step and its sub-steps.

LOTE = "EVENTOS"  (loop review of 24-Oct)
    Re-simulates F1 campaign cases with the campaign procedure (same instant, same interpolation) and:
      - reads back each EvtShc (target, instant, i_shc, phases, R_f, X_f, location) and ABORTS if it does not match
      - records the fault current by KCL (line: I_S + I_R ; bus: sum of ALL connected elements,
        with completeness and pre-fault residual checks), incremental with respect to the pre-fault, and classifies the
        OBSERVED type without using the label or the loop selection
    Cases: loc1, loc2, loc3 (behind and on both sides of T WF), loc5 (internal to DR2'9), loc7 (Line 4-9), loc8
    (Line 8-9) x 10 types x R 0.01 ohm, DFIG and SYNC_EQ at 11 m/s; plus SIN_PARQUE at loc1-3 (ag, bc, abcg).
    Output: D:/Dataset/certificacion/validacion_eventos/<variant>/F1_FALLA/<id>.csv.gz + indice_eventos.csv

PRUEBA = True: a single case (and only paso_1 and paso_2 in CONVERGENCIA), in *_prueba folders (each test starts
clean; the previous one is renamed).

RESTORATION. Before its first own modification a persistent inventory is saved (estado_validacion.json):
dtemt, dtout, tstop, assigned ElmRes and crowbar parameters (the generator saves those of DFIG, T WF and
loads separately). At the end, or if the run fails, everything is restored and EACH value is READ BACK. If something does not match, the
state stays "activo", the script ends with an error and the next run restores from the inventory before
starting (and does not run if it cannot).

PROYECTO_VALIDACION: None = production project "Nine-bus System". If the name of a COPY of the project is given
(made in the Data Manager), everything runs on the copy; the name is recorded in every output.

The campaign generator is generate_event_matrix.py (English version of generar_matriz_z3_ninebus.py; both are accepted,
see SHA_GENERADOR and provenance/translation_map.json).
"""
import sys, os, io, csv, gzip, json, math, cmath, time

# =============================================================================
LOTE = "CONVERGENCIA"                    # "CONVERGENCIA" | "EVENTOS"
PRUEBA = True                            # first True; then False for the complete batch
PROYECTO_VALIDACION = None               # None = "Nine-bus System" ; or the name of an identified copy
GENERADOR = r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\generate_event_matrix.py"
SALIDA_BASE = r"D:\Dataset\certificacion"
SHA_GENERADOR = {"27bff7f1891bf9b06785920ab3de6ac3c6950e379190ace62fcba23e3ad32bc3",   # generar_matriz_z3_ninebus.py (campaign)
                 "9726d544adfe19b499fffc8907abae231f215de71a1688bba00e601afd7dc8a5"}   # generate_event_matrix.py (English translation)
DTEMT_PRODUCCION_US = 78.125
FACTORES = [1, 2, 4]
PARIDAD_MAX = 1e-5                       # |ComRes - GetValue| / max(1, |GetValue|) in the V/I channels
KCL_RESIDUO_MAX = 0.05                   # sum of the currents of a bus in the pre-fault interval / largest current
VERSION = "1.10"
# =============================================================================
# Batch and mode from the command line (so the file is not edited and its fingerprint does not change):
#     py -3.9 generate_validation_runs.py EVENTOS prueba
#     py -3.9 generate_validation_runs.py EVENTOS completo
#     py -3.9 generate_validation_runs.py CONVERGENCIA completo
for _a in sys.argv[1:]:
    _a = _a.strip().upper()
    if _a in ("CONVERGENCIA", "EVENTOS", "CONVERGENCIA_FINA"):
        LOTE = _a
    elif _a in ("PRUEBA", "COMPLETO"):
        PRUEBA = _a == "PRUEBA"
    else:
        raise SystemExit("Unknown argument '%s'. Usage: py -3.9 generate_validation_runs.py "
                         "CONVERGENCIA|CONVERGENCIA_FINA|EVENTOS prueba|completo" % _a)
# (only for the test with a simulated PowerFactory outside Windows; do not touch)
LOTE = os.environ.get("VALIDACION_LOTE", LOTE)
PRUEBA = os.environ.get("VALIDACION_PRUEBA", str(PRUEBA)) == "True"
GENERADOR = os.environ.get("VALIDACION_GENERADOR", GENERADOR)
SALIDA_BASE = os.environ.get("VALIDACION_SALIDA", SALIDA_BASE)
PROYECTO_VALIDACION = os.environ.get("VALIDACION_PROYECTO", PROYECTO_VALIDACION)
INDICE_CAMPANA = os.path.join(os.path.dirname(GENERADOR), "matriz_z3_ninebus", "indice_matriz.csv")
PROYECTO_PROD = "Nine-bus System"
PROYECTO_USO = PROYECTO_VALIDACION or PROYECTO_PROD

if sys.version_info[:2] != (3, 9) and not os.environ.get("VALIDACION_PF_SIMULADO"):
    raise SystemExit("This script needs the Python 3.9 of PowerFactory 2021 SP2 and is being run with Python %d.%d "
                     "(%s). Run it with:  py -3.9 generate_validation_runs.py" % (sys.version_info[0], sys.version_info[1],
                                                                                    sys.executable))

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import validation_utils as VU

sufijo = "_prueba" if PRUEBA else ""
if LOTE == "CONVERGENCIA":
    SALIDA = os.path.join(SALIDA_BASE, "convergencia_campana" + sufijo)
elif LOTE == "CONVERGENCIA_FINA":
    SALIDA = os.path.join(SALIDA_BASE, "convergencia_fina" + sufijo)
elif LOTE == "EVENTOS":
    SALIDA = os.path.join(SALIDA_BASE, "validacion_eventos" + sufijo)
else:
    raise SystemExit("LOTE must be CONVERGENCIA or EVENTOS")
if PRUEBA and os.path.isdir(SALIDA):            # each test starts clean; the previous one is kept apart
    os.replace(SALIDA, SALIDA + "_anterior_" + time.strftime("%Y%m%d_%H%M%S"))
os.makedirs(SALIDA, exist_ok=True)
DIR_GEN = os.path.join(SALIDA_BASE, "_generador_validacion")     # own log and state of the generator
os.makedirs(DIR_GEN, exist_ok=True)
ESTADO_VAL = os.path.join(SALIDA_BASE, "estado_validacion.json")
_log = io.open(os.path.join(SALIDA, "generar_validacion.txt"), "a", encoding="utf-8")


def Q(s=""):
    print(s)
    try:
        _log.write(s + "\n")
        _log.flush()
    except Exception:
        pass


Q("=" * 78)
Q("NINE-BUS VALIDATION v%s (%s) ; LOTE %s%s ; project %s" % (VERSION, time.strftime("%Y-%m-%d %H:%M"), LOTE,
                                                           " ; PRUEBA" if PRUEBA else "", PROYECTO_USO))
Q("=" * 78)

# --- 1. the generator must be the campaign one
if not os.path.isfile(GENERADOR):
    raise SystemExit("Generator not found: %s" % GENERADOR)
sha = VU.sha256(GENERADOR)
if sha not in SHA_GENERADOR:
    raise SystemExit("The generator changed (sha %s, expected %s): not run" % (sha, SHA_GENERADOR))
Q("  generator %s (sha %s... = campaign)" % (GENERADOR, sha[:16]))
src = io.open(GENERADOR, encoding="utf-8").read()
MARCA = "# ------------------------------------------------------------- principal"
if src.count(MARCA) != 1:
    raise SystemExit("The marker of the main section was not found exactly once in the generator")
src_def = src.split(MARCA)[0]
if PROYECTO_VALIDACION:
    linea = 'PROYECTO = "Nine-bus System"'
    if src_def.count(linea) != 1:
        raise SystemExit("The project line was not found in the generator")
    src_def = src_def.replace(linea, "PROYECTO = %r" % PROYECTO_VALIDACION)
    Q("  !! the COPY '%s' is used (only the name of the project activated by the generator changes)" % PROYECTO_VALIDACION)

HUELLA = {"version": VERSION, "envoltorio_sha256": VU.sha256(os.path.abspath(__file__)),
          "validacion_util_sha256": VU.sha256(os.path.join(AQUI, "validacion_util.py")),
          "generador_sha256": sha, "proyecto": PROYECTO_USO}

G = {"__file__": os.path.join(DIR_GEN, "generate_event_matrix.py"), "__name__": "generador_validacion"}
DETENIDO = False
LISTO_PF = False             # True when there are PowerFactory objects to restore
INVENTARIO = None
DTEMT_PROD = None


def leer_estado_previo():
    if not os.path.isfile(ESTADO_VAL):
        return {}
    try:
        return json.load(io.open(ESTADO_VAL, encoding="utf-8"))
    except Exception:
        return {"activo": True, "ilegible": True}


def escribir_estado(activo, inventario, extra=None):
    d = {"activo": activo, "lote": LOTE, "fecha": time.strftime("%Y-%m-%d %H:%M"), "inventario": inventario,
         "huella": HUELLA}
    d.update(extra or {})
    tmp = ESTADO_VAL + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, ESTADO_VAL)


def tomar_inventario():
    """PowerFactory values that this script modifies directly (those of DFIG/T WF/loads are saved by the
    generator in its own state)"""
    res = G["res_orig"]
    return {"proyecto": G["nombre"](G["prj"]), "dtemt": float(G["leer"](G["inc"], "dtemt")),
            "dtout": G["dtout_orig"], "tstop": G["tstop_orig"],
            "p_resvar": G["ruta"](res) if res is not None else None,
            "prot_params": [float(x) if isinstance(x, (int, float)) else x for x in G["params_prot_orig"]]}


def buscar_res(ruta_):
    if ruta_ is None:
        return None
    for o in G["caso"].GetContents("*.ElmRes") or []:
        if G["ruta"](o) == ruta_:
            return o
    return "NO_ENCONTRADO"


def aplicar_inventario(inv):
    """sets ComInc, ComSim, ElmRes and crowbar as in the inventory and READS BACK each value; returns the failures"""
    leer, iguales = G["leer"], G["iguales"]
    inc, sim, prot = G["inc"], G["sim"], G["prot"]
    fallos = []
    pasos = [("dtemt", lambda: inc.SetAttribute("dtemt", inv["dtemt"])),
             ("tstop", lambda: sim.SetAttribute("tstop", inv["tstop"])),
             ("crowbar", lambda: prot.SetAttribute("params", list(inv["prot_params"])))]
    if inv.get("dtout") is not None:
        pasos.append(("dtout", lambda: inc.SetAttribute("dtout", inv["dtout"])))
    r = buscar_res(inv.get("p_resvar"))
    if r == "NO_ENCONTRADO":
        fallos.append("p_resvar: %s does not exist" % inv.get("p_resvar"))
    else:
        pasos.append(("p_resvar", lambda: inc.SetAttribute("p_resvar", r)))
    for nom, f in pasos:
        try:
            f()
        except Exception as exc:
            fallos.append("%s: %s" % (nom, exc))
    # read-back
    if abs(float(leer(inc, "dtemt")) - inv["dtemt"]) > 1e-15:
        fallos.append("dtemt ended up as %r (should be %r)" % (leer(inc, "dtemt"), inv["dtemt"]))
    if not iguales(leer(sim, "tstop"), inv["tstop"]):
        fallos.append("tstop ended up as %r (should be %r)" % (leer(sim, "tstop"), inv["tstop"]))
    if inv.get("dtout") is not None and not iguales(leer(inc, "dtout"), inv["dtout"]):
        fallos.append("dtout ended up as %r (should be %r)" % (leer(inc, "dtout"), inv["dtout"]))
    pr = list(leer(prot, "params") or [])
    if len(pr) != len(inv["prot_params"]) or not all(iguales(a, b) for a, b in zip(pr, inv["prot_params"])):
        fallos.append("crowbar parameters ended up as %s" % pr)
    rv = leer(inc, "p_resvar")
    if (G["ruta"](rv) if rv is not None else None) != inv.get("p_resvar"):
        fallos.append("p_resvar ended up as %s" % (G["ruta"](rv) if rv is not None else None))
    return fallos


def restaurar_todo():
    """undoes everything of this run and checks it; returns the list of failures (empty = restored)"""
    fallos = []
    leer, nombre, ruta, iguales = G["leer"], G["nombre"], G["ruta"], G["iguales"]
    try:
        G["borrar_eventos"]()
    except Exception as exc:
        fallos.append("deleting events: %s" % exc)
    sync = G["SYNC"]["obj"]
    for (o, a, val) in reversed(G["cambios"]):
        if o is sync:
            continue
        try:
            o.SetAttribute(a, val)
        except Exception as exc:
            fallos.append("%s.%s: %s" % (nombre(o), a, exc))
    for o in reversed(G["creados"]):
        try:
            o.Delete()
        except Exception:
            pass                                   # it is checked below that none is left
    for o in list(G["caso"].GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_matriz_z3"):
            try:
                o.Delete()
            except Exception as exc:
                fallos.append("deleting %s: %s" % (nombre(o), exc))
    fallos += aplicar_inventario(INVENTARIO)
    # read-back of what the generator changed (DFIG, composite, T WF, loads)
    for (o, a, val) in G["cambios"]:
        if o is sync:
            continue
        try:
            actual = leer(o, a)
            ok = (ruta(actual) == ruta(val)) if hasattr(val, "GetFullName") else iguales(actual, val)
        except Exception as exc:
            ok, actual = False, exc
        if not ok:
            fallos.append("%s.%s ended up as %r (should be %r)" % (nombre(o), a, actual, val))
    restos = [nombre(o) for o in (G["prj"].GetContents("Z3MAT_*", 1) or [])]
    restos += [nombre(o) for o in (G["caso"].GetContents("*.ElmRes") or []) if nombre(o).startswith("Res_matriz_z3")]
    if restos:
        fallos.append("objects of the run are left: %s" % ", ".join(restos[:10]))
    return fallos


# =============================================================================
# 2. generator definitions and initial state (all inside the try: any failure ends with an error and restores)
FALLOS_RESTAURACION = []
t_ini_total = time.time()
try:
    exec(compile(src_def, GENERADOR, "exec"), G)
    LISTO_PF = True
    app, inc, sim, ldf, caso, prj = G["app"], G["inc"], G["sim"], G["ldf"], G["caso"], G["prj"]
    leer, nombre, ruta, clase, existe = G["leer"], G["nombre"], G["ruta"], G["clase"], G["existe"]
    T, W, T_REF = G["T"], G["W"], G["T_REF"]
    if nombre(prj) != PROYECTO_USO:
        raise SystemExit("The active project is '%s', not '%s'" % (nombre(prj), PROYECTO_USO))

    # 3. previous interrupted run: restore from its inventory BEFORE anything else
    previo = leer_estado_previo()
    if previo.get("activo"):
        inv_prev = previo.get("inventario")
        if not inv_prev or inv_prev.get("proyecto") != nombre(prj):
            raise SystemExit("estado_validacion.json says that a previous run did not finish and has no inventory "
                             "of this project: check the project by hand and delete that file")
        Q("  !! the previous validation run did not finish (%s): restoring from its inventory" % previo.get("fecha"))
        f_prev = aplicar_inventario(inv_prev)
        if f_prev:
            raise SystemExit("could not restore the previous run: %s" % "; ".join(f_prev))
        # the generator took its 'originals' before this restoration: they are updated
        G["tstop_orig"], G["dtout_orig"] = inv_prev["tstop"], inv_prev.get("dtout")
        G["params_prot_orig"] = list(inv_prev["prot_params"])
        G["res_orig"] = buscar_res(inv_prev.get("p_resvar"))
        Q("     restored and verified")
    INVENTARIO = tomar_inventario()
    DTEMT_PROD = INVENTARIO["dtemt"]
    if abs(DTEMT_PROD * 1e6 - DTEMT_PRODUCCION_US) > 1e-3:
        INVENTARIO = None                          # nothing was touched: nothing to restore
        raise SystemExit("dtemt = %r s is not the production one (%g us): check it before running"
                         % (G["leer"](inc, "dtemt"), DTEMT_PRODUCCION_US))
    escribir_estado(True, INVENTARIO)              # persistent inventory BEFORE the first own modification
    G["guardar_estado"](True)
    UNIDAD_DT = inc.GetAttributeUnit("dtemt") if hasattr(inc, "GetAttributeUnit") else "s"
    Q("  project %s ; production EMT step %r %s ; inventory saved" % (nombre(prj), DTEMT_PROD, UNIDAD_DT))
except SystemExit as exc:
    DETENIDO = True
    Q("")
    Q("STOPPED: %s" % exc)
except Exception as exc:
    import traceback
    DETENIDO = True
    Q("")
    Q("EXCEPTION while preparing: %s" % exc)
    Q(traceback.format_exc())


# =============================================================================
# 4. cases (descriptors taken from families() of the generator: same parameters as the campaign)
def ctx_de(var, v):
    return "%s%s" % (var, ("_v%02d" % v) if v else "")


def plan_del_lote():
    if LOTE == "CONVERGENCIA":
        plan = [("DFIG", 8, "F1_loc5_abcg_R0p01"), ("DFIG", 11, "F1_loc5_abcg_R0p01"),
                ("DFIG", 11, "F1_loc7_abcg_R0p01"), ("DFIG", 8, "F1_loc7_bc_R0p01"), ("DFIG", 9, "F1_loc7_bc_R0p01")]
        plan += [(var, 11, "F2_L89_%02d_bc_R0p01" % p) for var in ("DFIG", "SYNC_EQ") for p in (10, 50, 90)]
        if PRUEBA:
            plan = [("DFIG", 11, "F2_L89_50_bc_R0p01")]
        return plan, (FACTORES if not PRUEBA else [1, 2])
    if LOTE == "CONVERGENCIA_FINA":
        # DFIG diagnostic (24-Oct): does the error halve with each halving of the step (first order) and from which
        # step is the difference between neighbouring steps below the T14.6 thresholds? Only F1 (0.46 s simulated).
        plan = [("DFIG", 8, "F1_loc7_bc_R0p01"), ("DFIG", 9, "F1_loc7_bc_R0p01"), ("DFIG", 11, "F1_loc5_abcg_R0p01")]
        if PRUEBA:
            return plan[:1], [1, 8]
        return plan, [1, 2, 4, 8, 16]
    plan = [(var, 11, "F1_loc%d_%s_R0p01" % (k, tp)) for var in ("DFIG", "SYNC_EQ") for k in (1, 2, 3, 5, 7, 8)
            for tp in G["TODOS_TIPOS"]]
    plan += [("SIN_PARQUE", None, "F1_loc%d_%s_R0p01" % (k, tp)) for k in (1, 2, 3) for tp in ("ag", "bc", "abcg")]
    if PRUEBA:
        plan = [("DFIG", 11, "F1_loc5_bcg_R0p01")]
    return plan, [1]


def caso_(idc):
    if idc not in TODOS:
        raise SystemExit("Case %s does not exist in the campaign" % idc)
    return TODOS[idc]


def agrupar(plan):
    grupos = []
    for var, v, idc in plan:
        g = next((x for x in grupos if x[0] == var and x[1] == v), None)
        if g is None:
            g = (var, v, [])
            grupos.append(g)
        g[2].append(idc)
    return grupos


def verificar_manifiesto(plan, fact):
    """the output folder is only reused (resume) if it was produced by this same version with this same plan"""
    m = dict(HUELLA, lote=LOTE, plan=[list(x) for x in plan], factores=fact, dtemt_produccion=DTEMT_PROD)
    f = os.path.join(SALIDA, "manifiesto.json")
    if os.path.isfile(f):
        prev = json.load(io.open(f, encoding="utf-8"))
        dif = [k for k in m if k != "fecha" and prev.get(k) != m[k]]
        if dif:
            raise SystemExit("%s has results of another version or another plan (%s): move it before running"
                             % (SALIDA, ", ".join(dif)))
        return
    m["fecha"] = time.strftime("%Y-%m-%d %H:%M")
    with io.open(f, "w", encoding="utf-8") as fh:
        json.dump(m, fh, indent=1)


# --- 5. events: read-back
def atributos(o, nombres):
    return {a: (leer(o, a) if existe(o, a) else None) for a in nombres}


def leer_eventos(obj):
    sc = clr = None
    for e in G["creados"]:
        if clase(e) != "EvtShc":
            continue
        try:
            n = nombre(e)
        except Exception:
            continue
        a = atributos(e, ("time", "i_shc", "R_f", "X_f", "i_pspgf", "i_p2psc", "i_p2pgf", "shcLocation", "i_loc"))
        tgt = leer(e, "p_target")
        a["p_target"] = ruta(tgt) if tgt is not None else None
        if n.endswith("_SC"):
            sc = a
        elif n.endswith("_CLR"):
            clr = a
    if sc is not None and clase(obj) == "ElmLne":
        sc.update(atributos(obj, ("fshcloc", "ishclne")))
    return sc, clr


def verificar_eventos(fam, d, t0):
    u = d["ub"]
    obj = G["objeto_ubic"](u)
    pct = None
    if u[0] == "lin":
        pct = u[2] if nombre(G["terminal_de"](leer(obj, "bus1"))) == u[3] else 100.0 - u[2]
    esp = VU.esperado_evento(d["tipo"], d["rf"], t0, t0 + d["dur"], pct)
    sc, clr = leer_eventos(obj)
    mal = VU.comparar_evento(esp, sc, clr, ruta(obj))
    return mal, {"esperado": esp, "ruta_objeto": ruta(obj), "falla": sc, "despeje": clr}


# --- 6. fault current by KCL (EVENTOS)
LADOS = ("bus1", "bus2", "bushv", "buslv", "busmv")


def elementos_de_barra(term):
    """[(label, element, side)] of what is connected to the bus in service ; completo = False if some element in
    service has no recognisable side (the sum would be incomplete)"""
    out, info, completo = [], [], True
    for cub in term.GetContents("*.StaCubic") or []:
        el = leer(cub, "obj_id")
        if el is None:
            continue
        if int(leer(el, "outserv", 0) or 0):
            info.append("%s out of service" % nombre(el))
            continue
        lado = next((s for s in LADOS if existe(el, s) and leer(el, s) is not None and ruta(leer(el, s)) == ruta(cub)), None)
        if lado is None:
            info.append("%s WITHOUT A RECOGNISABLE SIDE" % nombre(el))
            completo = False
            continue
        out.append(("%s:%s" % (nombre(el), lado), el, lado))
        info.append("%s:%s" % (nombre(el), lado))
    return out, info, completo


def vars_kcl(fam, d):
    """variables for the fault current, recipe [(sign, 3-column prefix)], description, complete, is_bus"""
    u = d["ub"]
    if u[0] == "lin":
        ln = G["lineas"][u[1]]
        out, receta = [], []
        for lado in ("bus1", "bus2"):
            pref = "KCLL_%s" % lado
            out += [("%s_%s" % (pref, f.lower()), ln, "m:I:%s:%s" % (lado, f)) for f in "ABC"]
            receta.append((1.0, pref))
        return out, receta, ["%s:%s" % (u[1], l) for l in ("bus1", "bus2")], True, False
    term = G["terms"][u[1]]
    els, info, completo = elementos_de_barra(term)
    out, receta = [], []
    for k, (et, el, lado) in enumerate(els):
        pref = "KCLB%d" % k
        out += [("%s_%s" % (pref, f.lower()), el, "m:I:%s:%s" % (lado, f)) for f in "ABC"]
        receta.append((-1.0, pref))
    out += [("VF_%s" % f.lower(), term, "m:U:%s" % f) for f in "ABC"]
    return out, receta, info, completo and bool(receta), True


def corriente_falla(s, receta, n):
    I = {}
    for f in "abc":
        acc = [0.0] * n
        for sg, pref in receta:
            col = s.get("%s_%s" % (pref, f))
            if not col:
                return None
            for j in range(n):
                acc[j] += sg * col[j]
        I[f] = acc
    return I


# --- 7. reading with native time and parity
def tiempo_nativo(res):
    res.Load()
    n = res.GetNumberOfRows()
    return [res.GetValue(i, -1)[1] for i in range(n)]


def es_vi(c):
    return (c.startswith("V") or c.startswith("I")) and c != "Irot"


def paridad(res, s, lista, tn, t0):
    """ComRes versus GetValue: complete columns of V2p_a and Iw_a ; all V/I channels in the window [0, 6)
    cycles (up to 400 rows) and 100 rows spread over the record"""
    out = {}
    i0 = next((i for i, x in enumerate(tn) if x >= t0), 0)
    i1 = next((i for i, x in enumerate(tn) if x >= t0 + 6 * T), len(tn))
    filas = VU.filas_muestra(len(tn), i0, i1)
    for et, o, v in lista:
        if not s.get(et) or not (es_vi(et) or et.startswith("KCL_")) or o is None:
            continue
        col = res.FindColumn(o, v)
        if col < 0:
            continue
        rng = range(len(tn)) if et in ("V2p_a", "Iw_a") else filas
        err = 0.0
        for i in rng:
            ref = res.GetValue(i, col)[1]
            err = max(err, abs(s[et][i] - ref) / max(1.0, abs(ref)))
        out[et] = err
    return out


# --- 8. one case
def correr_nativo(tstop):
    """like correr() of the generator, but the ElmRes stores each solver step (dtout = dtemt)"""
    if existe(inc, "dtout"):
        inc.SetAttribute("dtout", float(leer(inc, "dtemt")))
    vent = G["ventana"]
    vent(limpiar=True)
    rc_l = ldf.Execute()
    m0 = vent()
    vent(limpiar=True)
    rc_i = inc.Execute()
    m1 = vent()
    sim.SetAttribute("tstop", tstop)
    vent(limpiar=True)
    rc_s = sim.Execute()
    m2 = vent()
    return rc_l, rc_i, rc_s, G["errores"](m0) + G["errores"](m1) + G["errores"](m2)


def exigir_corrida(rc, que):
    """load flow, initial conditions and simulation must return 0 and without error messages"""
    if rc[0] or rc[1] or rc[2] or rc[3]:
        raise RuntimeError("%s: ComLdf %s ComInc %s ComSim %s ; errors: %s"
                           % (que, rc[0], rc[1], rc[2], " | ".join(rc[3][:4]) or "-"))


def correr_caso(var, v, fam, d, res, lista, fase_ref, factor, t0_fijo, nativo):
    """nativo=False: campaign procedure (computed t0, output T/n, interpolation with the time of the
    reading). nativo=True: fixed t0 (on a production step), output at each step."""
    idc = G["id_caso"](fam, d)
    ctx = ctx_de(var, v)
    th = math.radians(d.get("theta", 0.0))
    tau = ((th - fase_ref) % (2 * math.pi)) / W
    t0_campana_calc = T_REF + tau
    largo = G["es_largo"](fam)
    n_out = 64 if largo else 128
    t0 = t0_fijo if nativo else t0_campana_calc
    G["borrar_eventos"]()
    t_last, _ = G["armar_eventos"](fam, d, t0, "e")
    mal, ev = verificar_eventos(fam, d, t0)
    if mal:
        raise SystemExit("ABORT: the event of %s %s was not set as requested: %s" % (ctx, idc, "; ".join(mal)))
    if largo:
        tstop = t_last + 0.3
        t_a, t_b = t0 - 0.1, tstop
    else:
        tstop = t0 + 7.8 * T + 0.002
        t_a, t_b = t0 - 6 * T, t0 + 7.8 * T
    t1 = time.time()
    rc = correr_nativo(tstop) if nativo else G["correr"](tstop, n_out)
    exigir_corrida(rc, "%s %s" % (ctx, idc))
    s = G["series"](res, lista)
    tn = tiempo_nativo(res)
    G["borrar_eventos"]()
    if not s["t"] or s["t"][-1] < t_b - 2e-3:
        raise RuntimeError("incomplete simulation (final t %s)" % (s["t"][-1] if s["t"] else "-"))
    largos = set(len(s[c]) for c, _, _ in lista if s.get(c))
    if largos != {len(tn)}:
        raise RuntimeError("columns with a length different from the native time: %s vs %d" % (sorted(largos), len(tn)))
    falt = [c for c, o, _ in lista if o is not None and es_vi(c) and not s.get(c)]
    if falt:
        raise RuntimeError("V/I channels without data: %s" % ", ".join(falt[:8]))
    par = paridad(res, s, lista, tn, t0)
    pmax = max(par.values()) if par else float("inf")
    if not pmax <= PARIDAD_MAX:
        raise SystemExit("ABORT: fast reading and GetValue differ (%s) in %s %s" % (
            "%.3g" % pmax, ctx, idc))
    dt_out = T / n_out
    n_filas = int(round((t_b - t_a) / dt_out))
    if nativo:
        m = int(round(dt_out / DTEMT_PROD))           # 2 (F1) or 4 (F2) production steps
        n_pre = int(round((t0 - t_a) / dt_out))
        if abs(m * DTEMT_PROD - dt_out) > 1e-3 * DTEMT_PROD:
            raise SystemExit("the grid T/%d is not a multiple of the production step" % n_out)
        grid = [t0 + (j - n_pre) * m * DTEMT_PROD for j in range(n_filas)]
    else:
        grid = [t_a + j * dt_out for j in range(n_filas)]
    cols = [x[0] for x in lista]
    on = [a for a, b in zip(s["t"], s.get("bypass") or []) if b is not None and b > 0.5]
    fila = {"id": idc, "variante": var, "viento_ms": v or "", "ctx": ctx, "familia": fam, "factor_paso": factor,
            "t_evento_s": "%.9f" % t0, "t0_campana_calculado_s": "%.9f" % t0_campana_calc,
            "t0_indice_campana_s": T0_CAMPANA.get(os.path.join(ctx, fam, idc + ".csv.gz"), ""),
            "tstop_s": "%.6f" % tstop, "n_ciclo": n_out, "filas_nativas_ElmRes": len(tn),
            "crowbar_ms": "" if not on else "%.1f-%.1f" % (1000 * (on[0] - t0), 1000 * (on[-1] - t0)),
            "errores_emt": len(rc[3]), "seg_simulacion": "%.1f" % (time.time() - t1),
            "paridad_max_rel": "%.3g" % pmax, "proyecto": nombre(prj), "version_envoltorio": VERSION,
            "eventos_leidos": json.dumps(ev, default=str)}
    fila.update(G["etiquetas"](fam, d))
    with io.open(os.path.join(DIR_P_ACTUAL[0], "paridad_lectura.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"caso": "%s__%s" % (idc, ctx), "metodo": "ComRes versus GetValue (V2p_a, Iw_a "
                             "complete; other V/I during the fault and 100 rows)", "error_max_rel": par, "filas": len(tn)}) + "\n")
    return idc, ctx, s, tn, grid, cols, t0, fila


DIR_P_ACTUAL = [SALIDA]


def escribir_csv(ruta_, encabezado, filas_, comprimir):
    os.makedirs(os.path.dirname(ruta_), exist_ok=True)
    abrir = (lambda p: gzip.open(p, "wt", encoding="utf-8", newline="")) if comprimir else \
        (lambda p: io.open(p, "w", encoding="utf-8", newline=""))
    tmp = ruta_ + ".tmp"
    with abrir(tmp) as fh:
        w = csv.writer(fh)
        w.writerow(encabezado)
        for f_ in filas_:
            w.writerow(f_)
    os.replace(tmp, ruta_)


def anexar_indice(ruta_, fila):
    nuevo = not os.path.isfile(ruta_)
    campos = list(fila)
    if not nuevo:
        with io.open(ruta_, encoding="utf-8") as fh:
            campos = next(csv.reader(fh))
    with io.open(ruta_, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        if nuevo:
            w.writeheader()
        w.writerow(fila)


def hechos_de(ruta_, carpeta):
    """cases already done: in the index AND with their file present and not empty"""
    if not os.path.isfile(ruta_):
        return set()
    out = set()
    with io.open(ruta_, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            p = os.path.join(carpeta, r.get("archivo", ""))
            if r.get("archivo") and os.path.isfile(p) and os.path.getsize(p) > 0:
                out.add((r["id"], r["ctx"]))
    return out


# --- 9. variant (same as the campaign loop)
REF_DFIG = {}


def poner(var, v):
    if var == "SYNC_EQ" and v not in REF_DFIG:
        G["poner_variante"]("DFIG", v, REF_DFIG)
        ldf.Execute()
        REF_DFIG[v] = (float(leer(G["asm"], "m:Psum:bus1", 0)), float(leer(G["asm"], "m:Qsum:bus1", 0)))
    txt = G["poner_variante"](var, v, REF_DFIG)
    G["guardar_estado"](True)
    return txt


def preparar_variante(var, v, fn_extra=None):
    """variant + ElmRes + pre-fault of T_REF (as in the campaign). fn_extra() gives additional variables and is called with
    the variant already set (the SYNC_EQ buses only exist then)."""
    txt = poner(var, v)
    extra_ev = fn_extra() if fn_extra else []
    extra = G["VARS_DFIG"] if var == "DFIG" else (
        [("SYNC_P", G["SYNC"]["obj"], "m:Psum:bus1"), ("SYNC_speed", G["SYNC"]["obj"], "s:speed")] if var == "SYNC_EQ" else [])
    lista = G["VARS"] + extra + extra_ev
    res = G["nuevo_res"](extra + extra_ev)
    if var == "DFIG":
        G["poner_crowbar"](*G["CROWBAR_SUPER"])
    rc = G["correr"](T_REF, 64)
    exigir_corrida(rc, "pre-fault of %s" % ctx_de(var, v))
    s = G["series"](res, lista)
    if not s["t"]:
        raise RuntimeError("the pre-fault of %s left no results" % ctx_de(var, v))
    t_inicio = tiempo_nativo(res)[0]
    if var == "DFIG":
        vel = s["DFIG_speed"][-1] if s.get("DFIG_speed") else 1.1
        G["poner_crowbar"](*(G["CROWBAR_SUPER"] if vel > 1.0 else G["CROWBAR_SUB"]))
        ldf.Execute()
        REF_DFIG[v] = (float(leer(G["asm"], "m:Psum:bus1", 0)), float(leer(G["asm"], "m:Qsum:bus1", 0)))
        txt += " ; speed %.3f pu -> crowbar %s" % (vel, "70 ms" if vel > 1.0 else "bloqueado")
    tt, va = s["t"], s["V9_a"]
    sre = sum(G["interp_lista"](tt, va, [T_REF - T + k * T / 128 for k in range(128)])[k] * cmath.exp(-2j * math.pi * k / 128)
              for k in range(128))
    Q("  VARIANT %s: %s" % (ctx_de(var, v), txt))
    return res, lista, cmath.phase(sre), t_inicio


# --- 10. batches
def lote_convergencia(plan, fact):
    t0s_ruta = os.path.join(SALIDA, "t0_casos.json")
    T0S = json.load(io.open(t0s_ruta, encoding="utf-8")) if os.path.isfile(t0s_ruta) else {}
    n_err = 0
    for factor in fact:
        dir_p = os.path.join(SALIDA, "paso_%d" % factor)
        DIR_P_ACTUAL[0] = dir_p
        os.makedirs(dir_p, exist_ok=True)
        inc.SetAttribute("dtemt", DTEMT_PROD / factor)
        dt_usado = float(leer(inc, "dtemt"))
        if abs(dt_usado * factor / DTEMT_PROD - 1.0) > 1e-6:
            raise SystemExit("dtemt was not set to %r (read %r)" % (DTEMT_PROD / factor, dt_usado))
        meta = dict(HUELLA, dtemt_previo=DTEMT_PROD, dtemt_usado=dt_usado, factor=factor, unidad=UNIDAD_DT,
                    fecha=time.strftime("%Y-%m-%d %H:%M"), salida_ElmRes="each solver step",
                    nota="dtemt read back from ComInc after setting it")
        f_meta = os.path.join(dir_p, "integracion.json")
        if os.path.isfile(f_meta):
            prev = json.load(io.open(f_meta, encoding="utf-8"))
            if abs(float(prev["dtemt_usado"]) - dt_usado) > 1e-15:
                raise SystemExit("%s already has cases with another dtemt (%r)" % (dir_p, prev["dtemt_usado"]))
        with io.open(f_meta, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)
        Q("")
        Q("#" * 78)
        Q("STEP /%d: dtemt %r s" % (factor, dt_usado))
        idx_p = os.path.join(dir_p, "indice_convergencia.csv")
        hechos = hechos_de(idx_p, dir_p)
        for var, v, ids in agrupar(plan):
            ctx = ctx_de(var, v)
            pend = [i for i in ids if (i, ctx) not in hechos]
            if not pend:
                continue
            res, lista, fase_ref, t_ini = preparar_variante(var, v)
            for idc in pend:
                fam, d = caso_(idc)
                clave = "%s__%s" % (idc, ctx)
                t_c = time.time()
                try:
                    if clave not in T0S:
                        if factor != 1:
                            raise SystemExit("the instant of %s of the production step is missing (run paso_1 first)" % clave)
                        th = math.radians(d.get("theta", 0.0))
                        t0c = T_REF + ((th - fase_ref) % (2 * math.pi)) / W
                        T0S[clave] = {"t0_s": VU.cuantizar(t0c, t_ini, DTEMT_PROD), "t0_campana_s": t0c,
                                      "t_inicio_sim_s": t_ini, "dtemt_produccion_s": DTEMT_PROD}
                        with io.open(t0s_ruta, "w", encoding="utf-8") as fh:
                            json.dump(T0S, fh, indent=1)
                    _i, _c, s, tn, grid, cols, t0, fila = correr_caso(var, v, fam, d, res, lista, fase_ref, factor,
                                                                    T0S[clave]["t0_s"], True)
                    with io.open(os.path.join(dir_p, "tiempo_nativo_resumen.jsonl"), "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(dict({"caso": clave, "t0_s": t0}, **VU.resumen_nativo(tn))) + "\n")
                    ref_ruta = os.path.join(SALIDA, "malla_referencia", clave + ".json")
                    if factor == 1:
                        # reference instants = the production NATIVE rows closest to the ideal grid
                        idx, dist = VU.filas_mas_cercanas(tn, grid)
                        ref = [tn[i] for i in idx]
                        if max(dist) > 0.5 * DTEMT_PROD * 1.001:
                            raise RuntimeError("the production grid has no native sample close to each row")
                        os.makedirs(os.path.dirname(ref_ruta), exist_ok=True)
                        with io.open(ref_ruta, "w", encoding="utf-8") as fh:
                            json.dump({"t_ref_s": ref, "dist_max_a_malla_ideal_s": max(dist), "t0_s": t0}, fh)
                    else:
                        if not os.path.isfile(ref_ruta):
                            raise SystemExit("the reference grid of %s is missing (run paso_1 first)" % clave)
                        ref = json.load(io.open(ref_ruta, encoding="utf-8"))["t_ref_s"]
                        if len(ref) != len(grid):
                            raise SystemExit("the reference grid of %s does not have the expected length" % clave)
                    vel = "DFIG_speed" if var == "DFIG" else ("SYNC_speed" if var == "SYNC_EQ" else None)
                    extra_c = [vel] if vel else []
                    enc = ["t_ciclos", "t_s"] + cols + (["speed"] if vel else []) + ["t_efectivo_s"] + \
                          (["t_nativo_s"] if factor == 1 else [])
                    filas_ = []
                    if factor == 1:                      # exact native samples
                        for g, i in zip(grid, idx):
                            f_ = ["%.5f" % ((g - t0) / T), "%.6g" % tn[i]] + \
                                 ["%.6g" % s[c][i] if s.get(c) else "nan" for c in cols + extra_c]
                            filas_ += [f_ + ["%.12f" % tn[i], "%.12f" % tn[i]]]
                    else:                                # linear interpolation from the fine native solution
                        datos = {c: G["interp_lista"](tn, s[c], ref) for c in cols + extra_c if s.get(c)}
                        for j, (g, gi) in enumerate(zip(grid, ref)):
                            f_ = ["%.5f" % ((g - t0) / T), "%.6g" % gi] + \
                                 ["%.6g" % datos[c][j] if c in datos else "nan" for c in cols + extra_c]
                            filas_ += [f_ + ["%.12f" % gi]]
                    escribir_csv(os.path.join(dir_p, clave + ".csv"), enc, filas_, False)
                    # original native samples (V/I channels and speed), to repeat the analysis
                    c_nat = [c for c in cols if es_vi(c)] + extra_c
                    i0 = next((i for i, x in enumerate(tn) if x >= t0 - 0.1), 0)
                    escribir_csv(os.path.join(dir_p, "nativo", clave + ".csv.gz"), ["t_nativo_s"] + c_nat,
                                 (["%.12f" % tn[i]] + ["%.10g" % s[c][i] if s.get(c) else "nan" for c in c_nat]
                                  for i in range(i0, len(tn))), True)
                    # empirical estimator of the interpolation error in the G5 window [2, 5) cycles
                    est = {}
                    for c in cols:
                        if es_vi(c) and s.get(c):
                            pre = [abs(y) for x, y in zip(tn, s[c]) if t0 - 3 * T <= x < t0 - T]
                            esc = max(pre) if pre and max(pre) > 0 else None
                            if esc:
                                est[c] = VU.cota_interpolacion(tn, s[c], t0 + 2 * T, t0 + 5 * T) / esc
                    with io.open(os.path.join(dir_p, "cota_interpolacion.jsonl"), "a", encoding="utf-8") as fh:
                        fh.write(json.dumps({"caso": clave, "ventana_ciclos": [2, 5],
                                             "tipo": "empirical estimator (2nd-difference residual / 4), not a mathematical "
                                                     "bound; assumes a signal that is smooth at the scale of the fine step",
                                             "relativa_a": "pre-fault peak of the channel", "cota_por_canal": est}) + "\n")
                    c_max = max(est, key=est.get) if est else ""
                    fila.update({"archivo": clave + ".csv", "filas_malla": len(grid),
                                 "muestras": "nativas" if factor == 1 else "interpolated to the production ones",
                                 "estim_interp_rel_max": "%.3g" % est[c_max] if c_max else "",
                                 "estim_interp_canal": c_max, "seg_total": "%.1f" % (time.time() - t_c)})
                    anexar_indice(idx_p, fila)
                    Q("  /%d %-12s %-20s t0 %.6f (campaign %.6f) ; %d rows %s ; interp. %s (%s) ; parity %s ; "
                      "crowbar %s ; %s s" % (factor, ctx, idc, t0, T0S[clave]["t0_campana_s"], len(grid), fila["muestras"],
                                            fila["estim_interp_rel_max"], c_max, fila["paridad_max_rel"],
                                            fila["crowbar_ms"] or "no", fila["seg_total"]))
                except RuntimeError as exc:
                    n_err += 1
                    G["borrar_eventos"]()
                    Q("  /%d %-12s %-20s !! failed: %s" % (factor, ctx, idc, exc))
    inc.SetAttribute("dtemt", DTEMT_PROD)
    return n_err


def lote_eventos(plan):
    idx_e = os.path.join(SALIDA, "indice_eventos.csv")
    hechos = hechos_de(idx_e, SALIDA)
    inc.SetAttribute("dtemt", DTEMT_PROD)
    n_err = 0
    for var, v, ids in agrupar(plan):
        ctx = ctx_de(var, v)
        pend = [i for i in ids if (i, ctx) not in hechos]
        if not pend:
            continue
        recetas = {}                                  # location -> (prefix, recipe, description, complete, bus)

        def extra_kcl():
            out, vistos = [], set()
            for idc in pend:
                fam, d = caso_(idc)
                clave_u = G["ubic_id"](d["ub"])
                if clave_u in recetas:
                    continue
                vk, receta, info, completo, barra = vars_kcl(fam, d)
                pref = "KCL_%s_" % clave_u
                recetas[clave_u] = (pref, [(sg, pref + p) for sg, p in receta], info, completo, barra)
                for e, o, a in vk:
                    if pref + e not in vistos:
                        out.append((pref + e, o, a))
                        vistos.add(pref + e)
            return out

        res, lista, fase_ref, t_ini = preparar_variante(var, v, extra_kcl)
        for idc in pend:
            fam, d = caso_(idc)
            t_c = time.time()
            try:
                _i, _c, s, tn, grid, cols, t0, fila = correr_caso(var, v, fam, d, res, lista, fase_ref, 1, None, False)
                pref, receta, info, completo, barra = recetas[G["ubic_id"](d["ub"])]
                cols_out = [c for c in cols if not c.startswith("KCL_") or c.startswith(pref)]
                # same procedure as the campaign: interpolation with the time of the fast reading
                datos = {c: G["interp_lista"](s["t"], s[c], grid) if s.get(c) else [float("nan")] * len(grid)
                         for c in cols_out}
                enc = ["t_ciclos", "t_s"] + cols_out
                filas_ = [["%.5f" % ((g - t0) / T), "%.6g" % g] + ["%.6g" % datos[c][j] for c in cols_out]
                          for j, g in enumerate(grid)]
                rel = os.path.join(ctx, fam, idc + ".csv.gz")
                escribir_csv(os.path.join(SALIDA, rel), enc, filas_, True)
                t_rel = [(g - t0) / T for g in grid]
                # KCL residual in the pre-fault interval (bus only: on a line the sum is the capacitive current)
                residuo = ""
                if barra and completo:
                    fas = []
                    for _, p in receta:
                        fas.append({f: VU.fasor_ventana(t_rel, datos.get("%s_%s" % (p, f)) or [0.0] * len(grid), -3.0, 128)
                                    for f in "abc"})
                    residuo = VU.residuo_kcl(fas)
                I = corriente_falla(datos, receta, len(grid)) if completo else None
                fz = {}
                for f in "abc":
                    a2 = VU.fasor_ventana(t_rel, I[f], 2.0, 128) if I else None
                    a0 = VU.fasor_ventana(t_rel, I[f], -3.0, 128) if I else None
                    fz[f] = None if a2 is None or a0 is None else a2 - a0
                if not completo:
                    obs = "kcl_incompleto"
                elif residuo != "" and not residuo <= KCL_RESIDUO_MAX:
                    obs = "kcl_inconsistente"
                else:
                    obs = VU.clasificar_falla(fz["a"], fz["b"], fz["c"])
                et = d["tipo"]
                ok_fz = None not in fz.values()
                fila.update({"archivo": rel, "tipo_etiqueta": et, "tipo_observado": obs,
                             "coincide": int(VU.tipo_comparable(obs) == VU.tipo_comparable(et)),
                             "IFa_kA": "%.4f" % abs(fz["a"]) if ok_fz else "",
                             "IFb_kA": "%.4f" % abs(fz["b"]) if ok_fz else "",
                             "IFc_kA": "%.4f" % abs(fz["c"]) if ok_fz else "",
                             "I0x3_kA": "%.4f" % abs(fz["a"] + fz["b"] + fz["c"]) if ok_fz else "",
                             "kcl_completo": int(completo), "kcl_residuo_prefalla": "%.3g" % residuo if residuo != "" else "",
                             "kcl_elementos": "; ".join(info), "kcl_prefijo": pref,
                             "seg_total": "%.1f" % (time.time() - t_c)})
                anexar_indice(idx_e, fila)
                Q("  %-12s %-20s label %-4s observed %-17s |IF| %s/%s/%s kA ; KCL residual %s ; crowbar %s ; %s s"
                  % (ctx, idc, et, obs, fila["IFa_kA"], fila["IFb_kA"], fila["IFc_kA"], fila["kcl_residuo_prefalla"] or "-",
                     fila["crowbar_ms"] or "no", fila["seg_total"]))
            except RuntimeError as exc:
                n_err += 1
                G["borrar_eventos"]()
                Q("  %-12s %-20s !! failed: %s" % (ctx, idc, exc))
    return n_err


# =============================================================================
# 11. main
N_ERR = 0
if not DETENIDO:
    try:
        TODOS = {G["id_caso"](f, d): (f, d) for f, d in G["familias"]("COMPLETO")}
        PLAN, FACT = plan_del_lote()
        for _v, _w, _i in PLAN:
            caso_(_i)
        Q("  %d cases x %d steps (%s)" % (len(PLAN), len(FACT), ", ".join("/%d" % f for f in FACT)))
        T0_CAMPANA = {}
        if os.path.isfile(INDICE_CAMPANA):
            with io.open(INDICE_CAMPANA, encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    if r.get("perfil") != "PRUEBA":
                        T0_CAMPANA[r["archivo"].replace("/", "\\")] = r.get("t_evento_s")
        verificar_manifiesto(PLAN, FACT)
        N_ERR = lote_eventos(PLAN) if LOTE == "EVENTOS" else lote_convergencia(PLAN, FACT)
    except SystemExit as exc:
        DETENIDO = True
        Q("")
        Q("STOPPED: %s" % exc)
    except Exception as exc:
        import traceback
        DETENIDO = True
        Q("")
        Q("EXCEPTION: %s" % exc)
        Q(traceback.format_exc())

# guaranteed and verified restoration
if LISTO_PF and INVENTARIO is not None:
    try:
        FALLOS_RESTAURACION = restaurar_todo()
    except Exception as exc:
        FALLOS_RESTAURACION = ["restoration interrupted: %s" % exc]
    try:
        G["guardar_estado"](bool(FALLOS_RESTAURACION))
    except Exception as exc:
        FALLOS_RESTAURACION.append("generator state: %s" % exc)
    if FALLOS_RESTAURACION:
        escribir_estado(True, INVENTARIO, {"fallos_restauracion": FALLOS_RESTAURACION})
    else:
        escribir_estado(False, INVENTARIO)
Q("")
if FALLOS_RESTAURACION:
    Q("INCOMPLETE RESTORATION (the state stays active; the next run restores before starting):")
    for f_ in FALLOS_RESTAURACION:
        Q("   - " + f_)
elif LISTO_PF and INVENTARIO is not None:
    Q("Restored and verified: dtemt %r, tstop, dtout, ElmRes, crowbar, DFIG/T WF/loads ; no Z3MAT_ objects"
      % DTEMT_PROD)
Q("END %s: %.0f s ; cases with failure %d ; %s" % (LOTE, time.time() - t_ini_total, N_ERR,
                                                  "DETENIDO" if DETENIDO else "completo"))
Q("See the log %s" % os.path.join(SALIDA, "generar_validacion.txt"))
_log.close()
if DETENIDO or FALLOS_RESTAURACION or N_ERR:
    sys.exit(1)

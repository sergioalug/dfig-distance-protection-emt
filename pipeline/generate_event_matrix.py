# -*- coding: utf-8 -*-
r"""
generate_event_matrix.py      (py -3.9; PowerFactory CLOSED)

CASE MATRIX FOR THE THESIS (1-Oct): focus on POWER SWINGS and ZONE 3, without leaving
Z1/Z2 aside. Model: Nine-bus EMT 50 Hz fitted to Ber23 (T WF Dyn11 uk 3 %, T2 uk0 156 %,
MOV on C, slip-dependent crowbar). Design: claude/DISENO_matriz_Z3_oscilaciones_2026-10-01.md
(each family backed by the literature of the Undermind workspace).

FAMILIES (class fault / non-fault)
  F1_FAULT          Z1/Z2/region faults (Ber23: 10 types, Rf 0.01/1/10, 8 locations; boundaries 70/90 %)
  F2_SUSTAINED_ZONE3_FAULT   sustained backup fault of 1.2 s (Z3 timer 0.8-1.2 s: Puj25, Ven21b);
                    Rf up to 50 ohm (Sah22, Sah21); includes faults outside Z3
  F3_SWING     3F on Line 4-5 (Ber23) at 20/50/80 % (Bah23) and on Line 6-7; clearing 3-18 cycles
                    (Ber23 3; Sah21 SPS 4-9 / UPS 12-20; Ven21 7.5/17.5), removing the fault (Ber23) or
                    opening the line (Had19c, Jal23, Muk24); 3 s after clearing
  F4_FAULT_DURING_SWING   fault during the swing (Ber23 1320 cases; Moh19; Tah22; Sah22)
  F5_LOAD_STRESS          heavy load: step x1.2/1.35/1.5 (Ven21, Ber23 up to 150 %), ramp (Ven21b),
                    outage of Line 5-6 + loads 6 and 8 x1.5/2 (Sah21, WSCC 9-bus)
  F6_VOLTAGE_STRESS        voltage stress: Q of the loads in steps every 0.5 s (Ven21, Ven21b, Sah22)
  F7_FAULT_DURING_STRESS sustained zone-3 fault during heavy load / voltage stress (Sah22)
  F8_CONTINGENCY   trip of G3 and line outages, alone and with overload (Ven21, Ven21b, Muk24)
  F9_SWITCHING       load connection (non-fault, Ber23 Table II; sizes not published)

FARM VARIANTS (to attribute the effect to the DFIG)
  DFIG        the fitted farm, wind speeds 11 / 9 / 8 m/s (22 m/s = 11: both at rated power)
  SYNC_EQ     equivalent synchronous machine (same P and Q as the DFIG at each wind speed) at the
              DFIG bus: it is CREATED during the run (type copied from that of G2 with the voltage and power of the farm)
              and DELETED at the end; the DFIG is out of service meanwhile
  NO_FARM  T WF, DFIG and its composite out of service (G1 takes the difference)

PROFILE (PERFIL)
  "PRUEBA"   1 case per family (DFIG 11 m/s) + 1 swing with SYNC_EQ and NO_FARM + check of the
             parallel loads; measures computing seconds per simulated second and ESTIMATES the hours of REDUCIDO and
             COMPLETO. Run this first.
  "REDUCIDO" reduced grid (for a first campaign)
  "COMPLETO" complete grid
RESUMABLE: a case whose file is already written is skipped.

SIGNALS (compressed CSV .csv.gz per case, uniform time)
  phase-to-ground voltages (kV) at Bus 2', 4, 5, 6, 7, 8, 9, 9C ; currents (kA) at both ends
  of ALL lines (pilot names for 2'-9, 4-9 and 8-9: Iw, Ig, I4_49, I9C_49, I8_89,
  I9_89) ; G1-G3 speed and angle ; DFIG bypass, Irot, P, Q, speed ; SYNC_EQ P, speed ;
  P and Q of the loads. Short cases (F1, F9): 128 samples/cycle, -6 to +7.8 cycles (as Bera).
  Long cases: 64 samples/cycle, from 0.1 s before the first event to the end.
OUTPUTS (folder campaign_base next to the script)
  <variant>\<family>\<id>.csv.gz ; case_index.csv (labels per case) ;
  generate_event_matrix.txt ; time_estimate.txt (PRUEBA) ; PRUEBA writes to _test\
  CARGA/TENSION/MANIOBRA: parallel loads connected by a switch (EvtLod does not act in EMT, 1-Oct)
READING: ComRes exports the ElmRes to a temporary CSV (%TEMP%\z3mat_export.csv) and it is checked against
  GetValue the 1st time for each variant; if it does not match, it falls back to GetValue (slow) and warns

HOW TO RUN
  py -3.9 generate_event_matrix.py      (PERFIL = "PRUEBA" first)
"""
import sys, os, io, csv, gzip, json, math, bisect, cmath, time

# =============================================================================
PERFIL = "FULL"                      # "PRUEBA" | "REDUCIDO" | "COMPLETO" (3rd test 1-Oct: COMPLETO ~6 h, ~5 GB)
VARIANTES = ["DFIG", "SYNC_EQ", "NO_FARM"]
VIENTOS = [11, 9, 8]                     # DFIG and SYNC_EQ ; SIN_PARQUE runs only once
FAMILIAS = ["F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT", "F3_SWING", "F4_FAULT_DURING_SWING", "F5_LOAD_STRESS",
            "F6_VOLTAGE_STRESS", "F7_FAULT_DURING_STRESS", "F8_CONTINGENCY", "F9_SWITCHING"]
T_POST = 2.0                             # simulated s after the last event (swing 0.6-2.6 Hz: Ven21, Bah23; Z3 1 s)
# PRUEBA: which families and variants to test (None = all). 3rd test (1-Oct): all, to measure the times
# with the fast reading (in the 2nd one, 95 % of the time was reading the ElmRes with GetValue)
PRUEBA_FAMILIAS = None
PRUEBA_VARIANTES = None
T_Z3 = 1.2                               # s of duration of the sustained fault (Z3 timer)
CON = "YD"
CROWBAR_SUPER = (2.5, 0.07)              # adopted rule (30-Sep): crowbar 70 ms if s < 0
CROWBAR_SUB = (10.0, 0.07)               # blocked if s > 0
TIPO_T_CAL, TIPO_T2_CAL = "TypTr2 T WF Dyn11 uk3 cal", "T2 uk0 156 cal"
LINEAS = ["Line 2'-9", "Line 4-9", "Line 8-9", "Line 4-5", "Line 5-6", "Line 6-7", "Line 7-8"]
BARRAS = [("V2p", "Bus 2 prime"), ("V4", "Bus 4"), ("V5", "Bus 5"), ("V6", "Bus 6"), ("V7", "Bus 7"),
          ("V8", "Bus 8"), ("V9", "Bus 9"), ("V9C", "Bus 9C")]
CARGAS = ["Load 4", "Load 6", "Load 8"]
GENS = ["G1", "G2", "G3"]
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
F = 50.0
T = 1.0 / F
W = 2 * math.pi * F
FRACCION = {8: 0.2815 / 1.0044, 9: 0.5991 / 1.0044, 11: 1.0, 22: 1.0}
PGINI_NOM = 1.94
T_REF = 0.30
UBIC_BERA = {1: ("bus", "Bus 1 prime", None, None), 2: ("bus", "Bus T33", None, None),
             3: ("bus", "Bus 2 prime", None, None), 4: ("lin", "Line 2'-9", 10.0, "Bus 2 prime"),
             5: ("lin", "Line 2'-9", 50.0, "Bus 2 prime"), 6: ("bus", "Bus 9C", None, None),
             7: ("lin", "Line 4-9", 50.0, "Bus 9C"), 8: ("lin", "Line 8-9", 50.0, "Bus 9")}
TIPOS = {"abcg": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2), "abg": (3, 0), "bcg": (3, 1),
         "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}
TODOS_TIPOS = ["ag", "bg", "cg", "ab", "bc", "ac", "abg", "bcg", "acg", "abcg"]

DIR = os.path.dirname(os.path.abspath(__file__))
DIR_OUT = os.path.join(DIR, "campaign_base")
os.makedirs(DIR_OUT, exist_ok=True)
DIR_EST = DIR_OUT                        # state and estimates always in the main folder
if PERFIL == "TEST":
    # the test writes to _prueba\ (the previous one is MOVED to _prueba_anterior_<date>\): it does not mix with the matrix
    _pr = os.path.join(DIR_OUT, "_test")
    if os.path.isdir(_pr):
        os.replace(_pr, os.path.join(DIR_OUT, "_prueba_anterior_" + time.strftime("%Y%m%d_%H%M%S")))
    DIR_OUT = _pr
    os.makedirs(DIR_OUT, exist_ok=True)
ESTADO = os.path.join(DIR_EST, "run_state.json")
_f = io.open(os.path.join(DIR, "generate_event_matrix.txt"), "a", encoding="utf-8")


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
        raise RuntimeError("GetApplication() returned None")
except Exception as exc:
    abortar("Could not load PowerFactory: %s" % exc)


# ------------------------------------------------------------- utilities
def leer(o, a, d=None):
    try:
        v = o.GetAttribute(a)
        return d if v is None else v
    except Exception:
        return d


def existe(o, a):
    try:
        o.GetAttribute(a)
        return True
    except Exception:
        return False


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


def fmt_n(x):
    try:
        return "%g" % float(x)
    except Exception:
        return str(x)


def terminal_de(cub):
    t = leer(cub, "cterm")
    if t is None:
        try:
            t = cub.GetParent()
        except Exception:
            t = None
    return t


def ventana(limpiar=False):
    try:
        w = app.GetOutputWindow()
        if limpiar:
            w.Clear()
            return []
        return [str(m) for m in (w.GetContent() or [])]
    except Exception:
        return []


def errores(msgs):
    return [m for m in msgs if m.strip().lower().startswith("err")]


def interp_lista(t, y, grid):
    out, i, n = [], 1, len(t)
    for tk in grid:
        while i < n - 1 and t[i] < tk:
            i += 1
        t0, t1 = t[i - 1], t[i]
        if tk <= t0:
            out.append(y[i - 1])
        elif tk >= t1:
            out.append(y[i])
        else:
            out.append(y[i - 1] + (y[i] - y[i - 1]) * (tk - t0) / (t1 - t0))
    return out


def iguales(a, b):
    try:
        return abs(float(a) - float(b)) <= 1e-3 * max(1.0, abs(float(a)))
    except Exception:
        return str(a) == str(b)


# ------------------------------------------------------------- cases (grid)
def L(nom, pct, ref):
    return ("lin", nom, float(pct), ref)


def Bu(nom):
    return ("bus", nom, None, None)


def ubic_txt(u):
    return u[1] if u[0] == "bus" else "%s@%g%%(%s)" % (u[1], u[2], u[3].replace("Bus ", "B").replace(" prime", "p"))


def ubic_id(u):
    if u[0] == "bus":
        return u[1].replace("Bus ", "B").replace(" prime", "p").replace(" ", "")
    return "%s_%02d" % (u[1].replace("Line ", "L").replace("'", "p").replace("-", ""), int(round(u[2])))


def region_dr29(u):
    """fault region for the Bera relay DR2'9 (at 2' looking towards Bus 9)"""
    if u[0] == "bus" and u[1] in ("Bus 1 prime", "Bus T33", "Bus 2 prime"):
        return "reverse"
    if u[0] == "lin" and u[1] == "Line 2'-9":
        return "internal"
    if u[1] in ("Bus 9C", "Line 4-9", "Line 8-9", "Bus 9"):
        return "forward"
    return "remote"


def familias(perfil):
    """list of (family, descriptor) ; the descriptor is a dict with what defines the case"""
    R = perfil == "REDUCED"
    out = []
    # F1: Z1/Z2/region faults (clearing 6 cycles, window as in Bera)
    ub = [("loc%d" % k, UBIC_BERA[k]) for k in range(1, 9)] + [
        ("b29_70", L("Line 2'-9", 70, "Bus 2 prime")), ("b29_90", L("Line 2'-9", 90, "Bus 2 prime")),
        ("b89_10", L("Line 8-9", 10, "Bus 9")), ("b89_90", L("Line 8-9", 90, "Bus 9")),
        ("b49_90", L("Line 4-9", 90, "Bus 9C"))]
    if R:
        ub = [x for x in ub if x[0] in ("loc3", "loc4", "loc5", "loc6", "loc7", "loc8", "b29_90")]
    for nm, u in ub:
        for tp in (["ag", "bc", "bcg", "abcg"] if R else TODOS_TIPOS):
            for rf in ([0.01, 10.0] if R else [0.01, 1.0, 10.0]):
                out.append(("F1_FAULT", {"ub": u, "ub_nombre": nm, "tipo": tp, "rf": rf, "dur": 6 * T, "theta": 0.0}))
    # F2: sustained backup fault (Z3), includes outside Z3
    lug = [L("Line 8-9", 10, "Bus 9"), L("Line 8-9", 50, "Bus 9"), L("Line 8-9", 90, "Bus 9"),
           L("Line 4-9", 10, "Bus 9C"), L("Line 4-9", 50, "Bus 9C"), L("Line 4-9", 90, "Bus 9C"),
           L("Line 7-8", 50, "Bus 8"), L("Line 4-5", 50, "Bus 4")]
    if R:
        lug = [lug[1], lug[2], lug[4], lug[5], lug[6]]
    for u in lug:
        for tp in (["ag", "abcg"] if R else ["ag", "bc", "bcg", "abcg"]):
            for rf in ([0.01, 50.0] if R else [0.01, 10.0, 50.0]):
                out.append(("F2_SUSTAINED_ZONE3_FAULT", {"ub": u, "tipo": tp, "rf": rf, "dur": T_Z3, "theta": 0.0}))
    # F3: swings without a fault
    ini = [L("Line 4-5", 50, "Bus 4")] if R else [L("Line 4-5", 20, "Bus 4"), L("Line 4-5", 50, "Bus 4"),
                                                  L("Line 4-5", 80, "Bus 4"), L("Line 6-7", 50, "Bus 6")]
    for u in ini:
        for cic in ([3, 9, 15] if R else [3, 6, 9, 12, 15, 18]):
            for modo in ("fault_removed", "line_opened"):
                out.append(("F3_SWING", {"ub": u, "tipo": "abcg", "rf": 0.01, "dur": cic * T, "modo": modo}))
    # F4: fault during the swing
    for cic in ([15] if R else [6, 15]):
        for dt2 in ([1.0] if R else [0.5, 1.0]):
            for nm, u2 in ([("loc5", UBIC_BERA[5]), ("loc8", UBIC_BERA[8])] if R else
                           [("loc5", UBIC_BERA[5]), ("b29_90", L("Line 2'-9", 90, "Bus 2 prime")),
                            ("loc7", UBIC_BERA[7]), ("loc8", UBIC_BERA[8])]):
                for tp in (["ag", "abcg"] if R else ["ag", "bc", "abcg"]):
                    for rf in ([0.01] if R else [0.01, 10.0]):
                        out.append(("F4_FAULT_DURING_SWING", {"ub": L("Line 4-5", 50, "Bus 4"), "tipo": "abcg", "rf": 0.01,
                                                        "dur": cic * T, "modo": "line_opened", "dt2": dt2, "ub2": u2,
                                                        "ub2_nombre": nm, "tipo2": tp, "rf2": rf, "dur2": 6 * T}))
    # F5: heavy load
    for fac in ([1.5] if R else [1.2, 1.35, 1.5]):
        out.append(("F5_LOAD_STRESS", {"cargas": CARGAS, "load_p_factor": fac, "load_q_factor": fac, "pasos": 1, "dtp": 0.0}))
    if not R:
        out.append(("F5_LOAD_STRESS", {"cargas": CARGAS, "load_p_factor": 1.5, "load_q_factor": 1.5, "pasos": 10, "dtp": 0.15}))
    for fac in ([2.0] if R else [1.5, 2.0]):
        out.append(("F5_LOAD_STRESS", {"cargas": ["Load 6", "Load 8"], "load_p_factor": fac, "load_q_factor": fac, "pasos": 1, "dtp": 0.0,
                                 "fuera": "Line 5-6"}))
    # F6: voltage stress (Q in steps every 0.5 s)
    for fac in ([3.0] if R else [2.0, 3.0, 4.0]):
        out.append(("F6_VOLTAGE_STRESS", {"cargas": CARGAS, "load_p_factor": 1.0, "load_q_factor": fac, "pasos": 6, "dtp": 0.5}))
    if not R:
        out.append(("F6_VOLTAGE_STRESS", {"cargas": CARGAS, "load_p_factor": 1.0, "load_q_factor": 3.0, "pasos": 6, "dtp": 0.5, "fuera": "Line 5-6"}))
    # F7: sustained zone-3 fault during stress
    for est in ([("carga", 1.5, 1.5, 1, 0.0)] if R else [("carga", 1.5, 1.5, 1, 0.0), ("tension", 1.0, 3.0, 6, 0.5)]):
        for nm, u2 in ([("loc8", UBIC_BERA[8])] if R else [("loc8", UBIC_BERA[8]), ("b49_90", L("Line 4-9", 90, "Bus 9C"))]):
            for tp in (["abcg"] if R else ["ag", "abcg"]):
                for rf in ([0.01] if R else [0.01, 10.0]):
                    out.append(("F7_FAULT_DURING_STRESS", {"cargas": CARGAS, "estres": est[0], "load_p_factor": est[1], "load_q_factor": est[2],
                                                      "pasos": est[3], "dtp": est[4], "ub2": u2, "ub2_nombre": nm,
                                                      "tipo2": tp, "rf2": rf, "dur2": T_Z3}))
    # F8: contingencies
    for c in ([("gen", "G3", 1.0), ("lin", "Line 5-6", 1.0)] if R else
              [("gen", "G3", 1.0), ("lin", "Line 5-6", 1.0), ("lin", "Line 6-7", 1.0), ("lin", "Line 7-8", 1.0),
               ("gen", "G3", 1.35)]):
        out.append(("F8_CONTINGENCY", {"tipo_c": c[0], "objeto": c[1], "load_p_factor": c[2], "load_q_factor": c[2], "cargas": CARGAS}))
    # F9: load switching (non-fault)
    for cg in (["Load 8"] if R else CARGAS):
        for pct in ([40.0] if R else [20.0, 40.0]):
            for th in ([0.0] if R else [0.0, 90.0]):
                out.append(("F9_SWITCHING", {"cargas": [cg], "load_p_factor": 1 + pct / 100.0, "load_q_factor": 1 + pct / 100.0,
                                            "pasos": 1, "dtp": 0.0, "theta": th}))
    return out


def id_caso(fam, d):
    if fam in ("F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT"):
        return "%s_%s_%s_R%s" % (fam[:2], d.get("ub_nombre") or ubic_id(d["ub"]), d["tipo"], fmt_n(d["rf"]).replace(".", "p"))
    if fam == "F3_SWING":
        return "F3_%s_c%02d_%s" % (ubic_id(d["ub"]), int(round(d["dur"] / T)), "QF" if d["modo"] == "fault_removed" else "AL")
    if fam == "F4_FAULT_DURING_SWING":
        return "F4_c%02d_d%02d_%s_%s_R%s" % (int(round(d["dur"] / T)), int(round(10 * d["dt2"])), d["ub2_nombre"],
                                             d["tipo2"], fmt_n(d["rf2"]).replace(".", "p"))
    if fam in ("F5_LOAD_STRESS", "F6_VOLTAGE_STRESS"):
        return "%s_%s_p%03d_q%03d_n%02d%s" % (fam[:2], "".join(c.split()[-1] for c in d["cargas"]), int(round(100 * d["load_p_factor"])),
                                              int(round(100 * d["load_q_factor"])), d["pasos"], ("_sin" + d["fuera"].split()[-1].replace("-", "")) if d.get("fuera") else "")
    if fam == "F7_FAULT_DURING_STRESS":
        return "F7_%s_%s_%s_R%s" % (d["estres"], d["ub2_nombre"], d["tipo2"], fmt_n(d["rf2"]).replace(".", "p"))
    if fam == "F8_CONTINGENCY":
        return "F8_%s_%s_p%03d" % (d["tipo_c"], d["objeto"].replace("Line ", "L").replace("-", ""), int(round(100 * d["load_p_factor"])))
    if fam == "F9_SWITCHING":
        return "F9_%s_p%03d_th%03d" % (d["cargas"][0].split()[-1], int(round(100 * d["load_p_factor"])), int(d["theta"]))
    return fam


# computing s per simulated s measured in the 1st PRUEBA (1-Oct, DFIG 11 m/s): used to estimate the
# families that the current test does not run
TASA_PREVIA = {"F1_FAULT": 71.7, "F2_SUSTAINED_ZONE3_FAULT": 52.9, "F3_SWING": 63.8, "F4_FAULT_DURING_SWING": 64.8,
               "F5_LOAD_STRESS": 107.5, "F6_VOLTAGE_STRESS": 127.4, "F7_FAULT_DURING_STRESS": 138.2, "F8_CONTINGENCY": 108.4,
               "F9_SWITCHING": 58.3}


def duracion(fam, d):
    """simulated s of a case (nominal t0 = T_REF + half a cycle)"""
    t0 = T_REF + T / 2
    if fam in ("F1_FAULT", "F9_SWITCHING"):
        return t0 + 7.8 * T
    if fam == "F2_SUSTAINED_ZONE3_FAULT":
        return t0 + d["dur"] + 0.3
    if fam == "F3_SWING":
        return t0 + d["dur"] + T_POST
    if fam == "F4_FAULT_DURING_SWING":
        return t0 + d["dur"] + d["dt2"] + d["dur2"] + 0.3
    if fam in ("F5_LOAD_STRESS", "F6_VOLTAGE_STRESS"):
        return t0 + (0.3 if d.get("fuera") else 0.0) + (d["pasos"] - 1) * d["dtp"] + T_POST
    if fam == "F7_FAULT_DURING_STRESS":
        return t0 + (d["pasos"] - 1) * d["dtp"] + 1.0 + d["dur2"] + 0.3
    if fam == "F8_CONTINGENCY":
        return t0 + (0.5 if d["load_p_factor"] != 1.0 else 0.0) + T_POST
    return 2.0


def es_largo(fam):
    return fam not in ("F1_FAULT", "F9_SWITCHING")


def seleccion_prueba(casos):
    """PRUEBA: the first 'representative' case of each family"""
    pref = {"F1_FAULT": "F1_loc5_bc_R0p01", "F2_SUSTAINED_ZONE3_FAULT": "F2_L89_50_abcg_R0p01",
            "F3_SWING": "F3_L45_50_c15_AL", "F4_FAULT_DURING_SWING": "F4_c15_d10_loc8_abcg_R0p01",
            "F5_LOAD_STRESS": "F5_468_p150_q150_n01", "F6_VOLTAGE_STRESS": "F6_468_p100_q300_n06",
            "F7_FAULT_DURING_STRESS": "F7_carga_loc8_abcg_R0p01", "F8_CONTINGENCY": "F8_gen_G3_p100",
            "F9_SWITCHING": "F9_8_p140_th000"}
    sel = []
    for fam in FAMILIAS:
        c = [x for x in casos if x[0] == fam and id_caso(*x) == pref.get(fam)]
        if not c:
            c = [x for x in casos if x[0] == fam][:1]
        sel += c
    return sel


# ------------------------------------------------------------- PowerFactory
P("=" * 78)
P("Z3 / SWING MATRIX OF THE NINE-BUS (%s) ; PERFIL %s" % (time.strftime("%Y-%m-%d %H:%M"), PERFIL))
P("=" * 78)
if PERFIL not in ("TEST", "REDUCED", "FULL"):
    abortar("PERFIL must be PRUEBA, REDUCIDO or COMPLETO")
if app.ActivateProject(PROYECTO) != 0:
    abortar("could not activate '%s'" % PROYECTO)
prj = app.GetActiveProject()
caso = app.GetActiveStudyCase()
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc is not in EMT")
P("  EMT step %s s" % fmt_n(leer(inc, "dtemt")))
red = None


def todos(patron):
    try:
        return list(red.GetContents(patron, 1) or [])
    except Exception:
        return []


terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
b9 = terms.get("Bus 9")
x = b9
for _ in range(10):
    try:
        x = x.GetParent()
    except Exception:
        x = None
    if x is None or clase(x) == "ElmNet":
        break
red = x
if red is None:
    abortar("network not found (ElmNet)")


# --- state of a previous interrupted run
def restaurar_estado_previo():
    if not os.path.isfile(ESTADO):
        return
    try:
        with io.open(ESTADO, encoding="utf-8") as fh:
            st = json.load(fh)
    except Exception:
        return
    if not st.get("activo"):
        return
    P("  !! the previous run did not finish: restoring its saved state")
    cand = todos("*.ElmTr2") + todos("*.ElmAsm") + todos("*.ElmComp") + todos("*.ElmLod")
    for rt_, cambios in st.get("attrs", {}).items():
        o = next((x for x in cand if ruta(x) == rt_), None)
        for a, val in cambios.items():
            if o is not None:
                try:
                    o.SetAttribute(a, val)
                    P("     %s.%s = %s" % (rt_, a, val))
                except Exception:
                    P("     !! could not restore %s.%s (check it by hand: %s)" % (rt_, a, val))
    try:
        sobrantes = list(prj.GetContents("Z3MAT_*", 1) or [])
    except Exception:
        sobrantes = []
    for o in sobrantes:
        if nombre(o).startswith("Z3MAT_"):
            try:
                o.Delete()
                P("     deleted %s" % nombre(o))
            except Exception:
                pass
    st["activo"] = False
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


restaurar_estado_previo()
for e in list(evtfold.GetContents() or []):
    if nombre(e).startswith("Z3MAT_"):
        e.Delete()
for o in list(caso.GetContents("*.ElmRes") or []):
    if nombre(o).startswith("Res_matriz_z3"):
        o.Delete()
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
lineas = {nombre(l): l for l in (app.GetCalcRelevantObjects("*.ElmLne") or [])}
trafos = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmTr2") or [])}
cargas = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmLod") or [])}
gens = {nombre(x): x for x in (app.GetCalcRelevantObjects("*.ElmSym") or [])}
falta = [n for n in LINEAS if n not in lineas] + [n for _, n in BARRAS if n not in terms] + \
        [n for n in CARGAS if n not in cargas] + [n for n in GENS if n not in gens]
P("  lines: %s" % ", ".join(sorted(lineas)))
P("  loads: %s ; generators: %s" % (", ".join(sorted(cargas)), ", ".join(sorted(gens))))
if falta:
    abortar("not found: %s (adjust LINEAS/BARRAS/CARGAS/GENS above)" % ", ".join(falta))
for el, esperado in (("T WF", TIPO_T_CAL), ("T2", TIPO_T2_CAL)):
    if nombre(leer(trafos.get(el), "typ_id")) != esperado:
        abortar("%s does not have the fitted type '%s'" % (el, esperado))
asm = (app.GetCalcRelevantObjects("*.ElmAsm") or [None])[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
twf = trafos.get("T WF")
if asm is None or comp is None:
    abortar("DFIG or its composite not found")


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)


def es_evento_del_dfig(e):
    if clase(e) != "EvtParam":
        return False
    tgt = leer(e, "p_target")
    ok_tgt = tgt is not None and (ruta(tgt) == ruta(asm) or any(
        x is not None and ruta(x) == ruta(tgt) for x in (leer(comp, "pelm") or [])))
    return ok_tgt or "crow" in nombre(e).lower()


activos = [e for e in (evtfold.GetContents() or []) if not int(leer(e, "outserv", 0) or 0)]
activos = [e for e in activos if not es_evento_del_dfig(e)]
if activos:
    abortar("the case has active events that do not belong to this script: %s" % ", ".join(nombre(e) for e in activos))
for _n in LINEAS:
    if int(leer(lineas[_n], "ishclne", 0) or 0):
        lineas[_n].SetAttribute("ishclne", 0)

prot = bloque("Protection")
_sp = leer(leer(prot, "typ_id"), "sParams")
_sp = _sp if isinstance(_sp, str) else ",".join(map(str, _sp or []))
nombres_prot = [x.strip() for x in _sp.split(",") if x.strip()]
params_prot_orig = list(leer(prot, "params") or [])
if "MaxIrotor" not in nombres_prot or "tbypass" not in nombres_prot:
    abortar("the DFIG protection block has no MaxIrotor/tbypass")
i_mx, i_tb = nombres_prot.index("MaxIrotor"), nombres_prot.index("tbypass")


def poner_crowbar(mx, tb):
    lst = list(params_prot_orig)
    lst[i_mx], lst[i_tb] = mx, tb
    prot.SetAttribute("params", lst)
    ld = list(leer(prot, "params") or [])
    if not (iguales(ld[i_mx], mx) and iguales(ld[i_tb], tb)):
        raise RuntimeError("MaxIrotor/tbypass were not set")


# --- modifiable state (recorded in order to restore it)
cambios = []          # (object, attribute, original value)
creados = []


def cambiar(o, a, v):
    if not any(o is c[0] and a == c[1] for c in cambios):
        cambios.append((o, a, leer(o, a)))
    o.SetAttribute(a, v)


def guardar_estado(activo):
    st = {"activo": activo, "date": time.strftime("%Y-%m-%d %H:%M"), "attrs": {}}
    for (o, a, val) in cambios:
        try:
            json.dumps(val)
        except Exception:
            continue
        st["attrs"].setdefault(ruta(o), {})[a] = val
    with io.open(ESTADO, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1)


def lado_de(linea, barra):
    return "bus1" if nombre(terminal_de(leer(linea, "bus1"))) == barra else "bus2"


def num(barra):
    return barra.replace("Bus ", "").replace(" prime", "p")


# --- variables to record
ALIAS = {("Line 2'-9", "Bus 2 prime"): "Iw", ("Line 2'-9", "Bus 9"): "Ig", ("Line 4-9", "Bus 4"): "I4_49",
         ("Line 4-9", "Bus 9C"): "I9C_49", ("Line 8-9", "Bus 8"): "I8_89", ("Line 8-9", "Bus 9"): "I9_89"}
VARS = []
for pref, bn in BARRAS:
    for f_ in "ABC":
        VARS.append(("%s_%s" % (pref, f_.lower()), terms[bn], "m:U:%s" % f_))
for ln in LINEAS:
    l_ = lineas[ln]
    for lado in ("bus1", "bus2"):
        bn = nombre(terminal_de(leer(l_, lado)))
        pref = ALIAS.get((ln, bn), "I%s_%s" % (ln.replace("Line ", "").replace("'", "p").replace("-", ""), num(bn)))
        for f_ in "ABC":
            VARS.append(("%s_%s" % (pref, f_.lower()), l_, "m:I:%s:%s" % (lado, f_)))
for g in GENS:
    VARS += [("%s_speed" % g, gens[g], "s:speed"), ("%s_ang" % g, gens[g], "c:firel"), ("%s_P" % g, gens[g], "m:Psum:bus1")]
for c in CARGAS:
    VARS += [("%s_P" % c.replace(" ", ""), cargas[c], "m:Psum:bus1"), ("%s_Q" % c.replace(" ", ""), cargas[c], "m:Qsum:bus1")]
VARS_DFIG = [("bypass", bloque("Protection"), "s:bypass"), ("Irot", bloque("Current Meas"), "s:irot"),
             ("DFIG_P", asm, "m:Psum:bus1"), ("DFIG_Q", asm, "m:Qsum:bus1"), ("DFIG_speed", bloque("Shaft"), "s:speed_gen")]
res_orig, tstop_orig, pgini_orig = leer(inc, "p_resvar"), leer(sim, "tstop"), leer(asm, "pgini")
dtout_orig = leer(inc, "dtout")


def nuevo_res(extra):
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_matriz_z3"):
            o.Delete()
    res = caso.CreateObject("ElmRes", "Res_matriz_z3")
    LECTURA["ok"].clear()                  # new ElmRes -> the fast reading is verified again (3rd test:
                                           # SIN_PARQUE was not verified because Python reused the object id)
    for _, o, v in VARS + extra:
        if o is not None:
            res.AddVariable(o, v)
    inc.SetAttribute("p_resvar", res)
    return res


def series_lento(res, lista):
    """cell-by-cell reading with GetValue (the one of the 1st and 2nd tests: ~95 % of the time of each case)"""
    res.Load()
    n = res.GetNumberOfRows()
    t = [res.GetValue(i, -1)[1] for i in range(n)]
    out = {"t": t}
    for e, o, v in lista:
        c = res.FindColumn(o, v) if o is not None else -1
        out[e] = [res.GetValue(i, c)[1] for i in range(n)] if c >= 0 else None
    return out


# fast reading: ComRes exports the ElmRes to a temporary CSV (outside your folders) and it is read at once.
# The 1st time for each ElmRes it is COMPARED against GetValue (rows, time and 6 columns in 40 rows); if it does not
# match or ComRes fails, it falls back to GetValue (slow) and a warning goes to the log.
import tempfile
F_EXPORT = os.path.join(tempfile.gettempdir(), "z3mat_export.csv")
LECTURA = {"cr": None, "ok": {}, "aviso": False}


def _a_float(x, dec_coma):
    x = x.strip().strip('"')
    if dec_coma:
        x = x.replace(",", ".")
    return float(x)


def _leer_csv_export(n_col):
    with io.open(F_EXPORT, "r", encoding="latin-1") as fh:
        lineas_ = fh.read().splitlines()
    filas = []
    ult = [ln for ln in lineas_ if ln.strip()][-1] if any(ln.strip() for ln in lineas_) else ""
    delim = ";" if ult.count(";") >= n_col - 1 else ("\t" if ult.count("\t") >= n_col - 1 else ",")
    dec_coma = delim != ","                            # with ; or tab, a comma can only be a decimal separator
    for ln in lineas_:
        if not ln.strip():
            continue
        campos = ln.split(delim)
        if len(campos) != n_col:
            continue
        try:
            filas.append([_a_float(c, dec_coma) for c in campos])
        except ValueError:
            continue                                   # headers
    return filas


def series_rapido(res, lista):
    res.Load()
    sel = [(e, o, v) for e, o, v in lista if o is not None and res.FindColumn(o, v) >= 0]
    cr = LECTURA["cr"]
    if cr is None:
        cr = caso.CreateObject("ComRes", "Z3MAT_export")
        creados.append(cr)
        LECTURA["cr"] = cr
    for a, val in (("pResult", res), ("iopt_exp", 6), ("f_name", F_EXPORT), ("iopt_csel", 1), ("iopt_tsel", 0),
                   ("iopt_sep", 0), ("col_Sep", ";"), ("dec_Sep", "."), ("iopt_honly", 0)):
        if existe(cr, a):
            cr.SetAttribute(a, val)
    cr.SetAttribute("resultobj", [res] * (len(sel) + 1))
    cr.SetAttribute("element", [res] + [o for _, o, _ in sel])
    cr.SetAttribute("variable", ["b:tnow"] + [v for _, _, v in sel])
    if os.path.isfile(F_EXPORT):
        os.remove(F_EXPORT)
    rc = cr.Execute()
    if rc or not os.path.isfile(F_EXPORT):
        raise RuntimeError("ComRes returned %s / no file" % rc)
    filas = _leer_csv_export(len(sel) + 1)
    if not filas:
        raise RuntimeError("exported CSV without numeric rows")
    cols = list(zip(*filas))
    out = {"t": list(cols[0])}
    for k, (e, _, _) in enumerate(sel):
        out[e] = list(cols[k + 1])
    for e, o, v in lista:
        out.setdefault(e, None)
    return out, sel


def verificar(res, rap, sel):
    """compares the export against GetValue; returns '' if it matches, otherwise the reason"""
    n = res.GetNumberOfRows()
    if n != len(rap["t"]):
        return "rows %d (ComRes) vs %d (GetValue)" % (len(rap["t"]), n)
    filas = sorted(set(int(round(k * (n - 1) / 39.0)) for k in range(40)))
    for i in filas:
        if abs(res.GetValue(i, -1)[1] - rap["t"][i]) > 1e-5:
            return "time of row %d" % i
    for e, o, v in [sel[k] for k in sorted(set(int(round(j * (len(sel) - 1) / 5.0)) for j in range(6)))]:
        c = res.FindColumn(o, v)
        ref = [res.GetValue(i, c)[1] for i in filas]
        esc = max(1e-9, max(abs(x) for x in ref))
        if any(abs(a - rap[e][i]) > 1e-4 * esc for a, i in zip(ref, filas)):
            return "values of %s" % e
    return ""


def series(res, lista):
    clave = nombre(res) + "|" + str(id(res))
    if LECTURA["ok"].get(clave) is False:
        return series_lento(res, lista)
    try:
        rap, sel = series_rapido(res, lista)
        if clave not in LECTURA["ok"]:
            motivo = verificar(res, rap, sel)
            LECTURA["ok"][clave] = not motivo
            if motivo:
                P("  !! fast reading (ComRes) does NOT match GetValue (%s): continuing with GetValue (slow)" % motivo)
                return series_lento(res, lista)
            P("  fast reading (ComRes -> CSV) checked against GetValue: %d rows, %d columns" % (len(rap["t"]), len(sel)))
        return rap
    except Exception as exc:
        LECTURA["ok"][clave] = False
        P("  !! fast reading (ComRes) failed (%s): continuing with GetValue (slow)" % exc)
        return series_lento(res, lista)


def correr(tstop, n_out):
    if existe(inc, "dtout"):
        try:
            inc.SetAttribute("dtout", T / n_out)
        except Exception:
            pass
    ventana(limpiar=True)
    rc_l = ldf.Execute()
    m0 = ventana()
    ventana(limpiar=True)
    rc_i = inc.Execute()
    m1 = ventana()
    sim.SetAttribute("tstop", tstop)
    ventana(limpiar=True)
    rc_s = sim.Execute()
    m2 = ventana()
    return rc_l, rc_i, rc_s, errores(m0) + errores(m1) + errores(m2)


# ------------------------------------------------------------- events
def objeto_ubic(u):
    obj = terms.get(u[1]) if u[0] == "bus" else lineas.get(u[1])
    if obj is None:
        raise RuntimeError("%s not found" % u[1])
    return obj


def ev_falla(tag, u, tipo, rf, t_on, t_off, abrir=False):
    obj = objeto_ubic(u)
    i_shc, fases = TIPOS[tipo]
    e = evtfold.CreateObject("EvtShc", "Z3MAT_%s_SC" % tag)
    creados.append(e)
    e.SetAttribute("p_target", obj)
    e.SetAttribute("time", t_on)
    e.SetAttribute("i_shc", i_shc)
    e.SetAttribute("R_f", rf)
    e.SetAttribute("X_f", 0.0)
    if fases is not None:
        for a in ("i_pspgf", "i_p2psc", "i_p2pgf"):
            if existe(e, a):
                try:
                    e.SetAttribute(a, fases)
                except Exception:
                    pass
    if u[0] == "lin":
        pct = u[2] if nombre(terminal_de(leer(obj, "bus1"))) == u[3] else 100.0 - u[2]
        for o, a in ((e, "shcLocation"), (e, "i_loc"), (obj, "fshcloc")):
            if existe(o, a):
                try:
                    o.SetAttribute(a, pct)
                except Exception:
                    pass
        if existe(obj, "ishclne"):
            obj.SetAttribute("ishclne", 1)
    d = evtfold.CreateObject("EvtShc", "Z3MAT_%s_CLR" % tag)
    creados.append(d)
    d.SetAttribute("p_target", obj)
    d.SetAttribute("time", t_off)
    d.SetAttribute("i_shc", 4)
    if abrir:
        if u[0] != "lin":
            raise RuntimeError("opening is only for line faults")
        ev_abrir("%s_AB" % tag, obj, t_off)


def ev_abrir(tag, obj, t_):
    sw = evtfold.CreateObject("EvtSwitch", "Z3MAT_%s" % tag)
    creados.append(sw)
    sw.SetAttribute("p_target", obj)
    sw.SetAttribute("time", t_)
    if existe(sw, "i_switch"):
        sw.SetAttribute("i_switch", 0)


TEMP_CASO = []          # temporary objects of the case (switched loads): deleted together with the events


def ev_cargas(tag, lista, fac_p, fac_q, pasos, dtp, t0):
    """brings P and Q of the loads to fac_p, fac_q x their load-flow value in 'pasos' steps separated by dtp.
    1-Oct: EvtLod does NOT act in EMT (the load stays the same; measured in the 1st test), so the increase
    is a PARALLEL LOAD (same load type) whose switch is closed with EvtSwitch: it is the
    'load connection' of Ber23. One step = one parallel load."""
    for cn in lista:
        base = cargas[cn]
        p0, q0 = float(leer(base, "plini", 0) or 0), float(leer(base, "qlini", 0) or 0)
        barra = terminal_de(leer(base, "bus1"))
        dp, dq = (fac_p - 1) * p0 / pasos, (fac_q - 1) * q0 / pasos
        if abs(dp) < 1e-6 and abs(dq) < 1e-6:
            continue
        for j in range(1, pasos + 1):
            cub = barra.CreateObject("StaCubic", "Z3MAT_cub_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(cub)
            sw = cub.CreateObject("StaSwitch", "Z3MAT_sw_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(sw)
            for a, v in (("on_off", 0), ("isclosed", 0)):
                if existe(sw, a):
                    try:
                        sw.SetAttribute(a, v)
                    except Exception:
                        pass
            ld = red.CreateObject("ElmLod", "Z3MAT_L_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            TEMP_CASO.append(ld)
            ld.SetAttribute("bus1", cub)
            if leer(base, "typ_id") is not None:
                ld.SetAttribute("typ_id", leer(base, "typ_id"))
            ld.SetAttribute("plini", dp)
            ld.SetAttribute("qlini", dq)
            e = evtfold.CreateObject("EvtSwitch", "Z3MAT_%s_%s_%d" % (tag, cn.replace(" ", ""), j))
            creados.append(e)
            e.SetAttribute("p_target", sw)
            e.SetAttribute("time", t0 + (j - 1) * dtp)
            if existe(e, "i_switch"):
                e.SetAttribute("i_switch", 1)


def borrar_eventos():
    for e in list(evtfold.GetContents() or []):
        if nombre(e).startswith("Z3MAT_"):
            try:
                e.Delete()
            except Exception:
                pass
    creados[:] = [o for o in creados if not clase(o).startswith("Evt")]
    for o in reversed(TEMP_CASO):
        try:
            o.Delete()
        except Exception:
            pass
    TEMP_CASO[:] = []
    for _n in LINEAS:
        if int(leer(lineas[_n], "ishclne", 0) or 0):
            lineas[_n].SetAttribute("ishclne", 0)


# ------------------------------------------------------------- farm variants
SYNC = {"obj": None, "tipo": None}


def poner_variante(var, viento, ref_dfig):
    """sets the network to the variant; returns a text"""
    for o, a in ((asm, "outserv"), (comp, "outserv"), (twf, "outserv")):
        cambiar(o, a, 0)
    if SYNC["obj"] is not None:
        cambiar(SYNC["obj"], "outserv", 1)
    if var == "DFIG":
        cambiar(asm, "pgini", round(FRACCION[viento] * PGINI_NOM, 4))
        return "DFIG pgini %s MW/machine" % fmt_n(leer(asm, "pgini"))
    if var == "NO_FARM":
        for o in (asm, comp, twf):
            cambiar(o, "outserv", 1)
        return "farm out of service (T WF, DFIG and composite)"
    # SYNC_EQ
    if SYNC["obj"] is None:
        crear_sync()
    for o in (asm, comp):
        cambiar(o, "outserv", 1)
    s = SYNC["obj"]
    cambiar(s, "outserv", 0)
    p_mw, q_mv = ref_dfig[viento]
    cambiar(s, "pgini", p_mw)
    cambiar(s, "qgini", q_mv)
    return "SYNC_EQ P %.1f MW Q %+.1f Mvar (those of the DFIG at %d m/s)" % (p_mw, q_mv, viento)


def crear_sync():
    """equivalent synchronous machine at the DFIG bus: type = copy of that of G2 with the voltage of the
    bus and the power of the farm; PQ dispatch (not the reference machine)"""
    g2 = gens["G2"]
    ty2 = leer(g2, "typ_id")
    cub_dfig = leer(asm, "bus1")
    barra = terminal_de(cub_dfig)
    u_b = float(leer(barra, "uknom", 0) or 0)
    sgn_t = float(leer(leer(asm, "typ_id"), "sgn", 0) or 0)
    if sgn_t > 50.0:                     # the DFIG type gives it in kVA (2222 = 2.222 MVA): 1-Oct, it came out as 222200 MVA
        sgn_t /= 1000.0
    s_parque = sgn_t * float(leer(asm, "ngnum", 1) or 1)
    if not 50.0 < s_parque < 1000.0:
        raise RuntimeError("farm power out of range: %.1f MVA" % s_parque)
    if ty2 is None or barra is None or u_b <= 0 or s_parque <= 0:
        raise RuntimeError("could not build the synchronous equivalent (type of G2 / bus / farm power)")
    carpeta = ty2.GetParent()
    ty = carpeta.AddCopy(ty2, "Z3MAT_TypSym_equiv")
    if ty is None:
        raise RuntimeError("AddCopy of the G2 type failed")
    creados.append(ty)
    for a, v in (("ugn", u_b), ("sgn", s_parque)):
        ty.SetAttribute(a, v)
        if not iguales(leer(ty, a), v):
            raise RuntimeError("%s was not set in the copy of the type" % a)
    cub = barra.CreateObject("StaCubic", "Z3MAT_cub")
    creados.append(cub)
    s = red.CreateObject("ElmSym", "Z3MAT_SYNC_EQ")
    creados.append(s)
    s.SetAttribute("bus1", cub)
    s.SetAttribute("typ_id", ty)
    for a, v in (("ngnum", 1), ("ip_ctrl", 0), ("av_mode", "constq"), ("outserv", 1)):
        if existe(s, a):
            try:
                s.SetAttribute(a, v)
            except Exception:
                pass
    SYNC["obj"], SYNC["tipo"] = s, ty
    P("  SYNC_EQ created at %s (%.2f kV): type copied from '%s' with Sn %.1f MVA (H and reactances of G2 in pu), PQ mode"
      % (nombre(barra), u_b, nombre(ty2), s_parque))


# ------------------------------------------------------------- one case
def armar_eventos(fam, d, t0, tag):
    """creates the events; returns (t of the last event, extra labels)"""
    et = {}
    if fam in ("F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT"):
        ev_falla(tag, d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"])
        return t0 + d["dur"], et
    if fam == "F3_SWING":
        ev_falla(tag, d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"], abrir=d["modo"] == "line_opened")
        return t0 + d["dur"], et
    if fam == "F4_FAULT_DURING_SWING":
        ev_falla(tag + "a", d["ub"], d["tipo"], d["rf"], t0, t0 + d["dur"], abrir=True)
        t2 = t0 + d["dur"] + d["dt2"]
        ev_falla(tag + "b", d["ub2"], d["tipo2"], d["rf2"], t2, t2 + d["dur2"])
        et["t_second_event_s"] = "%.4f" % t2
        return t2 + d["dur2"], et
    if fam in ("F5_LOAD_STRESS", "F6_VOLTAGE_STRESS", "F9_SWITCHING"):
        if d.get("fuera"):
            ev_abrir(tag + "_out", lineas[d["fuera"]], t0)
        ev_cargas(tag, d["cargas"], d["load_p_factor"], d["load_q_factor"], d["pasos"], d["dtp"], t0 + (0.3 if d.get("fuera") else 0.0))
        return t0 + (0.3 if d.get("fuera") else 0.0) + (d["pasos"] - 1) * d["dtp"], et
    if fam == "F7_FAULT_DURING_STRESS":
        ev_cargas(tag, d["cargas"], d["load_p_factor"], d["load_q_factor"], d["pasos"], d["dtp"], t0)
        t2 = t0 + (d["pasos"] - 1) * d["dtp"] + 1.0
        ev_falla(tag + "b", d["ub2"], d["tipo2"], d["rf2"], t2, t2 + d["dur2"])
        et["t_second_event_s"] = "%.4f" % t2
        return t2 + d["dur2"], et
    if fam == "F8_CONTINGENCY":
        t1 = t0
        if d["load_p_factor"] != 1.0:
            ev_cargas(tag, d["cargas"], d["load_p_factor"], d["load_q_factor"], 1, 0.0, t0)
            t1 = t0 + 0.5
        ev_abrir(tag + "_c", gens[d["objeto"]] if d["tipo_c"] == "gen" else lineas[d["objeto"]], t1)
        return t1, et
    raise RuntimeError("unknown family %s" % fam)


def etiquetas(fam, d):
    clase_ = "fault" if fam in ("F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT", "F4_FAULT_DURING_SWING", "F7_FAULT_DURING_STRESS") else "no_fault"
    e = {"family": fam, "event_class": clase_, "clase": clase_}
    u = d.get("ub2") if fam in ("F4_FAULT_DURING_SWING", "F7_FAULT_DURING_STRESS") else (d.get("ub") if clase_ == "fault" else None)
    if u is not None:
        e.update({"fault_location": ubic_txt(u), "fault_element": u[1], "fault_position_pct": "" if u[2] is None else u[2],
                  "fault_position_measured_from": u[3] or "", "region_wrt_DR2p9": region_dr29(u),
                  "fault_type": d.get("tipo2") or d.get("tipo"), "fault_resistance_ohm": d.get("rf2", d.get("rf")),
                  "fault_duration_s": "%.4f" % d.get("dur2", d.get("dur"))})
    if fam in ("F3_SWING", "F4_FAULT_DURING_SWING"):
        e.update({"swing_initiator_location": ubic_txt(d["ub"]), "swing_initiator_clearing_cycles": int(round(d["dur"] / T)), "swing_initiator_clearing_mode": d["modo"]})
    if "cargas" in d:
        e.update({"loads": "+".join(d["cargas"]), "cargas": "+".join(d["cargas"]), "load_p_factor": d["load_p_factor"], "load_q_factor": d["load_q_factor"],
                  "stress_steps": d.get("pasos", 1), "pasos": d.get("pasos", 1), "stress_step_interval_s": d.get("dtp", 0.0), "line_out_of_service": d.get("fuera", "")})
    if fam == "F8_CONTINGENCY":
        e.update({"contingency": "%s %s" % (d["tipo_c"], d["objeto"])})
    if fam == "F7_FAULT_DURING_STRESS":
        e["stress"] = d.get("estres", d.get("stress", ""))
        e["estres"] = e["stress"]
    return e


def estabilidad(s, excluir=None):
    """stable/unstable swing: maximum rotor-angle difference (> 180 degrees = loss of synchronism);
    'excluir' = tripped generator (its angle no longer makes sense)"""
    angs = [s.get("%s_ang" % g) for g in GENS if g != excluir]
    angs = [a for a in angs if a]
    if len(angs) < 2:
        return "", ""
    dmax = 0.0
    for i in range(len(angs)):
        for j in range(i + 1, len(angs)):
            dmax = max(dmax, max(abs(a - b) for a, b in zip(angs[i], angs[j])))
    return ("unstable" if dmax > 180.0 else "stable"), "%.1f" % dmax


# ------------------------------------------------------------- principal
casos_all = familias("FULL" if PERFIL == "TEST" else PERFIL)
casos_all = [c for c in casos_all if c[0] in FAMILIAS]
P("  cases per (variant, wind speed): %d ; per family: %s"
  % (len(casos_all), ", ".join("%s %d" % (f, sum(1 for c in casos_all if c[0] == f)) for f in FAMILIAS)))
corridas = []
for var in VARIANTES:
    for v in (VIENTOS if var != "NO_FARM" else [None]):
        if PERFIL == "TEST":
            if PRUEBA_VARIANTES and var not in PRUEBA_VARIANTES:
                continue
            sel = [c for c in seleccion_prueba(casos_all) if not PRUEBA_FAMILIAS or c[0] in PRUEBA_FAMILIAS]
            if var == "DFIG" and v == VIENTOS[0]:
                corridas.append((var, v, sel))
            elif var != "DFIG" and v in (VIENTOS[0], None):
                corridas.append((var, v, [c for c in sel if c[0] == "F3_SWING"]))
        else:
            corridas.append((var, v, casos_all))
P("  runs: %s" % " ; ".join("%s %s: %d" % (a, b or "-", len(c)) for a, b, c in corridas))
IDX = os.path.join(DIR_OUT, "case_index.csv")
hechos = set()
if os.path.isfile(IDX):
    with io.open(IDX, encoding="utf-8") as fh:
        # the cases of an old PRUEBA (1st test of 1-Oct, written in the main folder) do not count as
        # done: they are redone and their new row replaces the old one (the analysis keeps the last one)
        hechos = set(r.get("file", r.get("archivo")) for r in csv.DictReader(fh) if r.get("profile", r.get("perfil")) != "TEST")
CAMPOS = ["case_id", "source_variant", "wind_speed_ms", "family", "event_class", "file", "t_event_s", "t_last_event_s", "t_stop_s",
          "samples_per_cycle", "fault_location", "fault_element", "fault_position_pct", "fault_position_measured_from", "region_wrt_DR2p9", "fault_type",
          "fault_resistance_ohm", "fault_duration_s", "t_second_event_s", "swing_initiator_location", "swing_initiator_clearing_cycles", "swing_initiator_clearing_mode", "stability_state",
          "max_rotor_angle_separation_deg", "loads", "load_p_factor", "load_q_factor", "stress_steps", "stress_step_interval_s", "line_out_of_service", "contingency", "stress",
          "crowbar_active_ms", "emt_errors", "compute_time_s", "profile"]
t_ini = time.time()
REF_DFIG = {}
medidas = []          # (family, simulated seconds, computing seconds)
n_ok = n_err = 0
try:
    guardar_estado(True)
    for (var, v, lista) in corridas:
        P("")
        P("#" * 78)
        if var == "SYNC_EQ":
            for vv in [x for x in VIENTOS if x not in REF_DFIG]:
                poner_variante("DFIG", vv, REF_DFIG)
                ldf.Execute()
                REF_DFIG[vv] = (float(leer(asm, "m:Psum:bus1", 0)), float(leer(asm, "m:Qsum:bus1", 0)))
        try:
            txt = poner_variante(var, v, REF_DFIG)
        except Exception as exc:
            P("VARIANT %s %s: COULD NOT BE BUILT (%s) -> skipped" % (var, v or "", exc))
            n_err += len(lista)
            continue
        guardar_estado(True)
        extra = VARS_DFIG if var == "DFIG" else ([("SYNC_P", SYNC["obj"], "m:Psum:bus1"), ("SYNC_speed", SYNC["obj"], "s:speed")]
                                               if var == "SYNC_EQ" else [])
        res = nuevo_res(extra)
        if var == "DFIG":
            poner_crowbar(*CROWBAR_SUPER)
        rc = correr(T_REF, 64)
        s = series(res, VARS + extra)
        if rc[1] or rc[2] or not s["t"]:
            P("VARIANT %s %s: the pre-fault does not run (ComLdf %s ComInc %s ComSim %s) -> skipped" % (var, v or "", rc[0], rc[1], rc[2]))
            for m in rc[3][:8]:
                P("   " + m)
            n_err += len(lista)
            continue
        if var == "DFIG":
            vel = s["DFIG_speed"][-1] if s.get("DFIG_speed") else 1.1
            poner_crowbar(*(CROWBAR_SUPER if vel > 1.0 else CROWBAR_SUB))
            ldf.Execute()
            REF_DFIG[v] = (float(leer(asm, "m:Psum:bus1", 0)), float(leer(asm, "m:Qsum:bus1", 0)))
            txt += " ; speed %.3f pu -> crowbar %s ; P %.1f MW Q %+.1f Mvar" % (
                vel, "70 ms" if vel > 1.0 else "blocked", REF_DFIG[v][0], REF_DFIG[v][1])
        # phase of Va at Bus 9 at the end of the pre-fault (point-on-wave reference)
        tt = s["t"]
        va = s["V9_a"]
        sre = sum(interp_lista(tt, va, [T_REF - T + k * T / 128 for k in range(128)])[k] * cmath.exp(-2j * math.pi * k / 128)
                  for k in range(128))
        fase_ref = cmath.phase(sre)
        ctx = "%s%s" % (var, ("_v%02d" % v) if v else "")
        P("VARIANT %s: %s ; %d cases" % (ctx, txt, len(lista)))
        for (fam, d) in lista:
            idc = id_caso(fam, d)
            rel = os.path.join(ctx, fam, idc + ".csv.gz")
            if rel in hechos and os.path.isfile(os.path.join(DIR_OUT, rel)):
                continue
            t_c = time.time()
            try:
                th = math.radians(d.get("theta", 0.0))
                tau = ((th - fase_ref) % (2 * math.pi)) / W
                t0 = T_REF + tau
                borrar_eventos()
                t_last, et_extra = armar_eventos(fam, d, t0, "e")
                largo = es_largo(fam)
                n_out = 64 if largo else 128
                if largo:
                    tstop = t_last + (T_POST if fam in ("F3_SWING", "F5_LOAD_STRESS", "F6_VOLTAGE_STRESS", "F8_CONTINGENCY") else 0.3)
                    t_a, t_b = t0 - 0.1, tstop
                else:
                    tstop = t0 + 7.8 * T + 0.002
                    t_a, t_b = t0 - 6 * T, t0 + 7.8 * T
                t_s0 = time.time()
                rc = correr(tstop, n_out)
                t_s1 = time.time()
                s = series(res, VARS + extra)
                t_s2 = time.time()
                borrar_eventos()
                if rc[1] or rc[2] or not s["t"] or s["t"][-1] < t_b - 2e-3:
                    raise RuntimeError("incomplete simulation (ComInc %s ComSim %s ; final t %s)"
                                       % (rc[1], rc[2], s["t"][-1] if s["t"] else "-"))
                grid = [t_a + j * T / n_out for j in range(int(round((t_b - t_a) / (T / n_out))))]
                cols = [c for c in ["t_s"] + [x[0] for x in VARS + extra]]
                datos = [grid] + [interp_lista(s["t"], s[c], grid) if s.get(c) else [float("nan")] * len(grid)
                                  for c in cols[1:]]
                os.makedirs(os.path.join(DIR_OUT, ctx, fam), exist_ok=True)
                with gzip.open(os.path.join(DIR_OUT, rel), "wt", encoding="utf-8", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow(["t_cycles"] + cols)
                    for j in range(len(grid)):
                        w.writerow(["%.5f" % ((grid[j] - t0) / T)] + ["%.6g" % col[j] for col in datos])
                et = etiquetas(fam, d)
                et.update(et_extra)
                if fam in ("F3_SWING", "F4_FAULT_DURING_SWING", "F8_CONTINGENCY"):
                    et["stability_state"], et["max_rotor_angle_separation_deg"] = estabilidad(
                        s, d.get("objeto") if d.get("tipo_c") == "gen" else None)
                on = [a for a, b in zip(s["t"], s.get("bypass") or []) if b is not None and b > 0.5]
                seg = time.time() - t_c
                fila = {"case_id": idc, "id": idc, "source_variant": var, "wind_speed_ms": v or "", "file": rel, "archivo": rel, "t_event_s": "%.4f" % t0,
                        "t_last_event_s": "%.4f" % t_last, "t_stop_s": "%.4f" % tstop, "samples_per_cycle": n_out,
                        "crowbar_active_ms": "" if not on else "%.1f-%.1f" % (1000 * (on[0] - t0), 1000 * (on[-1] - t0)),
                        "emt_errors": len(rc[3]), "compute_time_s": "%.1f" % seg, "profile": PERFIL}
                fila.update(et)
                nuevo = not os.path.isfile(IDX)
                with io.open(IDX, "a", newline="", encoding="utf-8") as fh:
                    w = csv.DictWriter(fh, fieldnames=CAMPOS, extrasaction="ignore")
                    if nuevo:
                        w.writeheader()
                    w.writerow(fila)
                medidas.append((fam, tstop, seg))
                n_ok += 1
                chk = ""
                if fam in ("F5_LOAD_STRESS", "F6_VOLTAGE_STRESS", "F7_FAULT_DURING_STRESS", "F9_SWITCHING", "F8_CONTINGENCY") and s.get("G1_P"):
                    def _vr(t_):
                        w_ = [v_ for t2, v_ in zip(s["t"], s["V4_a"]) if t_ - T <= t2 < t_]
                        return math.sqrt(sum(x * x for x in w_) / max(1, len(w_)))
                    ip = [k for k, t2 in enumerate(s["t"]) if t2 <= t0 - 0.02]
                    k0 = ip[-1] if ip else 0
                    chk = " ; G1 P %.1f -> %.1f MW, V4 %.1f -> %.1f kV" % (s["G1_P"][k0], s["G1_P"][-1], _vr(t0 - 0.02), _vr(s["t"][-1]))
                P("  %-9s %-40s %5.2f s sim ; %5.1f s (EMT %.0f + reading %.0f) ; %s%s%s%s" % (
                    ctx, idc, tstop, seg, t_s1 - t_s0, t_s2 - t_s1, et.get("stability_state", ""),
                    (" dang %s" % et.get("max_rotor_angle_separation_deg")) if et.get("max_rotor_angle_separation_deg") else "",
                    (" ; crowbar %s" % fila["crowbar_active_ms"]) if fila["crowbar_active_ms"] else "", chk))
            except Exception as exc:
                n_err += 1
                borrar_eventos()
                P("  %-9s %-40s !! failed: %s" % (ctx, idc, exc))
except Exception as exc:
    import traceback
    P("")
    P("EXCEPTION: %s" % exc)
    P(traceback.format_exc())
finally:
    borrar_eventos()
    for (o, a, val) in reversed(cambios):
        if o is SYNC["obj"]:
            continue
        try:
            o.SetAttribute(a, val)
        except Exception as exc:
            P("  !! could not restore %s.%s: %s" % (nombre(o), a, exc))
    for o in reversed(creados):
        try:
            o.Delete()
        except Exception:
            pass
    for accion in ((lambda: inc.SetAttribute("p_resvar", res_orig)), (lambda: sim.SetAttribute("tstop", tstop_orig)),
                   (lambda: prot.SetAttribute("params", params_prot_orig)),
                   (lambda: inc.SetAttribute("dtout", dtout_orig) if dtout_orig is not None else None)):
        try:
            accion()
        except Exception as exc:
            P("  !! could not restore something: %s" % exc)
    for o in list(caso.GetContents("*.ElmRes") or []):
        if nombre(o).startswith("Res_matriz_z3"):
            try:
                o.Delete()
            except Exception:
                pass
    try:
        guardar_estado(False)
    except Exception:
        pass
    P("")
    P("END: %d new cases, %d with problems, %.0f s. Restored: DFIG outserv %s pgini %s ; T WF outserv %s ; Z3MAT_ objects deleted %s"
      % (n_ok, n_err, time.time() - t_ini, leer(asm, "outserv"), fmt_n(leer(asm, "pgini")), leer(twf, "outserv"),
         not (list(prj.GetContents("Z3MAT_*", 1) or []))))
    if PERFIL == "TEST" and medidas:
        # estimate: computing seconds per simulated second, per family ; extrapolates REDUCIDO and COMPLETO
        tasa = {}
        for fam, tsim, seg in medidas:
            tasa.setdefault(fam, []).append(seg / max(tsim, 1e-3))
        t_med = sum(seg for _, _, seg in medidas) / sum(t for _, t, _ in medidas)
        lin = ["ESTIMATE (PRUEBA of %s): %.1f computing s per simulated s on average" % (time.strftime("%Y-%m-%d %H:%M"), t_med)]
        for perf in ("REDUCED", "FULL"):
            cs = [c for c in familias(perf) if c[0] in FAMILIAS]
            n_corr = sum(1 for var in VARIANTES for _ in (VIENTOS if var != "NO_FARM" else [None]))
            horas = 0.0
            det = []
            for fam in FAMILIAS:
                cf = [c for c in cs if c[0] == fam]
                k = (sum(tasa[fam]) / len(tasa[fam])) if fam in tasa else TASA_PREVIA.get(fam, t_med)
                h = sum(duracion(*c) for c in cf) * k * n_corr / 3600.0
                horas += h
                det.append("%s %d x %d = %.1f h%s" % (fam, len(cf), n_corr, h, "" if fam in tasa else "*"))
            lin.append("  %s: %d cases x %d (variant, wind speed) = %d runs ; ~%.1f h" % (perf, len(cs), n_corr, len(cs) * n_corr, horas))
            lin.append("     " + " ; ".join(det))
        lin.append("  (* = rate of the 1st test ; that of SYNC_EQ and NO_FARM is assumed equal to that of the DFIG)")
        for l_ in lin:
            P(l_)
        with io.open(os.path.join(DIR_EST, "time_estimate.txt"), "a", encoding="utf-8") as fh:
            fh.write("\n".join(lin) + "\n")
    P("See the log generate_event_matrix.txt.")
    _f.close()

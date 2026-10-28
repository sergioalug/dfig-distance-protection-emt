# -*- coding: utf-8 -*-
"""
validate_emt_setup.py      (py -3.9; PowerFactory CLOSED; run from D:\\Dataset)

EMT simulation gates of the "Nine-bus System" with the DFIG farm (Ber23).
Same logic as the earlier DFIG crowbar validation (Mod 7). It does NOT touch model parameters:
it creates TEMPORARY objects in the study case (a results file and the
fault events), uses them and DELETES them at the end; it restores tstop and the results
file of ComInc.

TESTS
-----
  T0  EMT initial conditions (ComInc = 0 and no "err" line).
  T1  Flat start: 2.0 s without events. Criterion: p2p[1.5-2.0 s] / p2p[0-2.0 s]
      < 5 % and small absolute p2p in P, Q, U and speed. It also discovers which
      instantaneous variables (phase current at CTw, phase voltage at
      Bus 2') exist in this PowerFactory, for the fault scripts.
  T2  Bolted three-phase fault at Bus 2' (Bera loc 3) from 0.50 to 0.54 s
      (2 cycles at 50 Hz, like Bera), tstop 1.5 s. Crowbar: when it enters and
      how long it lasts, maximum Irot, U_LV, recovery of P and speed.
  T3  Bolted single-phase fault (phase A) at Bus 2' with the same timing.
      |I2|/|I1| at CTw and at the DFIG.
  T2 and T3 leave a CSV with ALL the samples (EMT step) of the recorded
  signals: emt_T2_3F_bus2p.csv and emt_T3_1F_bus2p.csv. With them the
  rotor component (expected at (1-s)*50 = 60 Hz with s = -0.2) is measured in another
  analysis script.

HOW TO RUN
----------
  Close PowerFactory.   cd D:\\Dataset   py -3.9 validate_emt_setup.py
  See the log validate_emt_setup.txt.
"""
import sys, os, io, csv, math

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
BARRA_FALLA = "Bus 2 prime"
T_FALLA, T_DESPEJE = 0.50, 0.54
T_PLANO = 2.0
T_FALLAS = 1.5

DIR = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(DIR, "validate_emt_setup.txt")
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
        raise RuntimeError("GetApplication() returned None")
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


def fmt(v):
    return "-" if v is None else ("%.5g" % v)


# =============================================================================
P("=" * 78)
P("EMT GATES OF THE NINE-BUS WITH DFIG FARM")
P("=" * 78)
if app.ActivateProject(PROYECTO) != 0:
    abortar("could not activate '%s'" % PROYECTO)
caso = app.GetActiveStudyCase()
P("  case: %s" % nombre(caso))
inc = app.GetFromStudyCase("ComInc")
sim = app.GetFromStudyCase("ComSim")
ldf = app.GetFromStudyCase("ComLdf")
evtfold = leer(inc, "p_event")
if evtfold is None:
    abortar("ComInc has no events folder (p_event)")
P("  ComInc: type %s, network %s, EMT step %s s" % (leer(inc, "iopt_sim"), leer(inc, "iopt_net"), leer(inc, "dtemt")))
if str(leer(inc, "iopt_sim")) != "ins":
    abortar("ComInc is not in EMT (iopt_sim = %s). Run validate_wind_farm.py with DRY_RUN = False."
            % leer(inc, "iopt_sim"))
previos = [e for e in (evtfold.GetContents() or [])]
P("  events already in the case: %s" % ([nombre(e) for e in previos] or "ninguno"))
activos = [e for e in previos if not int(leer(e, "outserv", 0) or 0)]
if activos:
    abortar("the case has active events (%s): put them out of service or move them before running"
            % [nombre(e) for e in activos])

asms = app.GetCalcRelevantObjects("*.ElmAsm") or []
if len(asms) != 1:
    abortar("expected 1 DFIG (ElmAsm), there are %d" % len(asms))
asm = asms[0]
comp = next((c for c in (app.GetCalcRelevantObjects("*.ElmComp") or [])
             if any(e is not None and ruta(e) == ruta(asm) for e in (leer(c, "pelm") or []))), None)
if comp is None:
    abortar("the DFIG has no composite")
lv = terminal_de(leer(asm, "bus1"))
terms = {nombre(t): t for t in (app.GetCalcRelevantObjects("*.ElmTerm") or [])}
b2p, b9 = terms.get(BARRA_FALLA), terms.get("Bus 9")
lin = next((l for l in (app.GetCalcRelevantObjects("*.ElmLne") or []) if nombre(l) == "Line 2'-9"), None)
cap = next(iter(app.GetCalcRelevantObjects("*.ElmScap") or []), None)
if b2p is None or b9 is None or lin is None:
    abortar("Bus 2 prime, Bus 9 or Line 2'-9 not found")
lado = "bus1" if nombre(terminal_de(leer(lin, "bus1"))) == BARRA_FALLA else "bus2"
P("  CTw = end '%s' of %s (at %s)" % (lado, nombre(lin), BARRA_FALLA))


def bloque(clave):
    return next((d for d in (leer(comp, "pelm") or [])
                 if d is not None and clase(d) == "ElmDsl" and clave.lower() in nombre(d).lower()), None)


VARS = [("DFIG P", asm, "m:Psum:bus1"), ("DFIG Q", asm, "m:Qsum:bus1"),
        ("DFIG I1", asm, "m:I1:bus1"), ("DFIG I2", asm, "m:I2:bus1"),
        ("U_LV", lv, "m:u1"), ("U_2p", b2p, "m:u1"), ("U_9", b9, "m:u1"),
        ("speed", bloque("Shaft"), "s:speed_gen"), ("bypass", bloque("Protection"), "s:bypass"),
        ("Irot", bloque("Current Meas"), "s:irot"), ("vw", bloque("Turbine"), "s:vw"),
        ("beta", bloque("Pitch"), "s:beta"),
        ("CTw I1", lin, "m:I1:" + lado), ("CTw I2", lin, "m:I2:" + lado), ("CTw I0", lin, "m:I0:" + lado),
        ("CTw P", lin, "m:Psum:" + lado)]
for g in (app.GetCalcRelevantObjects("*.ElmSym") or []):
    if not int(leer(g, "outserv", 0) or 0):
        VARS += [(nombre(g) + " P", g, "m:Psum:bus1"), (nombre(g) + " speed", g, "s:speed")]
if cap is not None:
    VARS += [("C I1", cap, "m:I1:bus1")]
# candidate instantaneous values (which ones exist is discovered)
CAND_I = ["m:i:%s:%s" % (lado, f) for f in "ABC"] + ["m:I:%s:%s" % (lado, f) for f in "ABC"] + \
         ["m:ir:%s:%s" % (lado, f) for f in "ABC"]
CAND_U = ["m:u:%s" % f for f in "ABC"] + ["m:U:%s" % f for f in "ABC"] + ["m:ul:%s" % f for f in "ABC"] + \
         ["m:ur:%s" % f for f in "ABC"]
VARS += [("CTw " + v, lin, v) for v in CAND_I] + [("2p " + v, b2p, v) for v in CAND_U]

creados = []
res = caso.CreateObject("ElmRes", "Res_validacion_emt_ninebus")
creados.append(res)
for _, o, v in VARS:
    if o is not None:
        try:
            res.AddVariable(o, v)
        except Exception:
            pass
res_orig = leer(inc, "p_resvar")
tstop_orig = leer(sim, "tstop")
inc.SetAttribute("p_resvar", res)


def columna(o, v):
    try:
        return res.FindColumn(o, v)
    except Exception:
        return -1


def serie(etq):
    for e, o, v in VARS:
        if e == etq and o is not None:
            c = columna(o, v)
            if c < 0:
                return None
            n = res.GetNumberOfRows()
            t, y = [], []
            for i in range(n):
                t.append(res.GetValue(i, -1)[1])
                y.append(res.GetValue(i, c)[1])
            return t, y
    return None


def correr(tstop):
    ventana(limpiar=True)
    rc_ldf = ldf.Execute()
    rc_inc = inc.Execute()
    msgs_inc = ventana()
    sim.SetAttribute("tstop", tstop)
    ventana(limpiar=True)
    rc_sim = sim.Execute()
    msgs_sim = ventana()
    res.Load()
    return rc_ldf, rc_inc, msgs_inc, rc_sim, msgs_sim


def evento(nombre_e, t, i_shc):
    e = evtfold.CreateObject("EvtShc", nombre_e)
    e.SetAttribute("p_target", b2p)
    e.SetAttribute("time", t)
    e.SetAttribute("i_shc", i_shc)
    if i_shc != 4:
        e.SetAttribute("R_f", 0.0)
        e.SetAttribute("X_f", 0.0)
    creados.append(e)
    return e


def smin(it):
    l = [x for x in it if x is not None]
    return min(l) if l else None


def smax(it):
    l = [x for x in it if x is not None]
    return max(l) if l else None


def p2p(t, y, t0, t1):
    v = [b for a, b in zip(t, y) if t0 <= a <= t1 and b is not None]
    return (max(v) - min(v)) if v else None


def valor_en(t, y, tt):
    best = None
    for a, b in zip(t, y):
        if a <= tt:
            best = b
    return best


INST = []      # labels of the instantaneous variables that exist


def exportar_csv(nombre_csv):
    etqs = [e for e, o, v in VARS if o is not None and columna(o, v) >= 0]
    cols = [columna(o, v) for e, o, v in VARS if o is not None and columna(o, v) >= 0]
    n = res.GetNumberOfRows()
    ruta_csv = os.path.join(DIR, nombre_csv)
    with io.open(ruta_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["t"] + etqs)
        for i in range(n):
            w.writerow([res.GetValue(i, -1)[1]] + [res.GetValue(i, c)[1] for c in cols])
    P("  CSV: %s (%d rows, %d columns)" % (ruta_csv, n, len(etqs) + 1))


try:
    # ------------------------------------------------------------------ T0/T1
    P("")
    P("=" * 78)
    P("T0 + T1: initial conditions and flat start (0 - %.1f s, no events)" % T_PLANO)
    P("=" * 78)
    r = correr(T_PLANO)
    P("  ComLdf=%s  ComInc=%s  ComSim=%s" % (r[0], r[1], r[3]))
    P("  ComInc errors: %d   ComSim errors: %d" % (len(errores(r[2])), len(errores(r[4]))))
    for m in (errores(r[2]) + errores(r[4]))[:20]:
        P("    " + m)
    n = res.GetNumberOfRows()
    if n > 1:
        dt = res.GetValue(1, -1)[1] - res.GetValue(0, -1)[1]
        P("  recorded rows: %d, step %.3g s (%.0f Hz)" % (n, dt, 1.0 / dt if dt else 0))
    P("  %-16s %12s %12s %12s %9s" % ("senal", "t=0", "p2p total", "p2p 1.5-2.0", "ratio %"))
    malos = []
    for etq, o, v in VARS:
        if etq.startswith("CTw m:") or etq.startswith("2p m:"):
            continue
        s = serie(etq)
        if s is None:
            P("  %-16s (not recorded)" % etq)
            continue
        t, y = s
        a, b = p2p(t, y, 0, T_PLANO), p2p(t, y, T_PLANO - 0.5, T_PLANO)
        ratio = (100.0 * b / a) if a else 0.0
        P("  %-16s %12s %12s %12s %9.2f" % (etq, fmt(y[0] if y else None), fmt(a), fmt(b), ratio))
    sb = serie("bypass")
    if sb:
        on = [a for a, b in zip(*sb) if b is not None and b > 0.5]
        P("  crowbar in flat start: %s" % ("NEVER (good)" if not on else "ACTIVE %.4f-%.4f s (bad)" % (on[0], on[-1])))
    P("")
    P("  available instantaneous variables (for the fault scripts):")
    for etq, o, v in VARS:
        if not (etq.startswith("CTw m:") or etq.startswith("2p m:")):
            continue
        s = serie(etq)
        if s is None:
            P("     %-22s does not exist" % etq)
            continue
        t, y = s
        ys = [b for b in y if b is not None]
        cruces = sum(1 for a_, b_ in zip(ys[:-1], ys[1:]) if a_ < 0 <= b_)
        f_est = cruces / (t[-1] - t[0]) if len(t) > 1 and t[-1] > t[0] else 0
        P("     %-22s min %10s  max %10s  rising zero crossings -> %.1f Hz%s"
          % (etq, fmt(min(ys) if ys else None), fmt(max(ys) if ys else None), f_est,
             "   <- INSTANTANEOUS" if 45 < f_est < 55 else ""))
        if 45 < f_est < 55:
            INST.append(etq)

    # ------------------------------------------------------------------ T2
    for nombre_t, ishc, csv_n, titulo in (("T2", 0, "emt_T2_3F_bus2p.csv", "three-phase"),
                                           ("T3", 2, "emt_T3_1F_bus2p.csv", "single-phase (phase A)")):
        P("")
        P("=" * 78)
        P("%s: bolted %s fault at %s, %.2f-%.2f s, tstop %.1f s"
          % (nombre_t, titulo, BARRA_FALLA, T_FALLA, T_DESPEJE, T_FALLAS))
        P("=" * 78)
        e1 = evento("VAL_EMT_SC", T_FALLA, ishc)
        e2 = evento("VAL_EMT_CLR", T_DESPEJE, 4)
        r = correr(T_FALLAS)
        P("  ComInc=%s  ComSim=%s  errors: %d" % (r[1], r[3], len(errores(r[2]) + errores(r[4]))))
        for m in (errores(r[2]) + errores(r[4]))[:20]:
            P("    " + m)
        sb, si, sp, su, ss = serie("bypass"), serie("Irot"), serie("DFIG P"), serie("U_LV"), serie("speed")
        if sb:
            t, y = sb
            on = [a for a, b in zip(t, y) if b is not None and b > 0.5]
            P("  crowbar: %s" % ("never activates" if not on else
                                 "active from %.4f to %.4f s (%.1f ms)" % (on[0], on[-1], 1000 * (on[-1] - on[0]))))
        if si:
            t, y = si
            P("  Irot max = %s pu (MaxIrotor threshold = 2.5)" % fmt(smax(y)))
        if su:
            t, y = su
            P("  U_LV: pre %s  min during fault %s  at the end %s" % (
                fmt(valor_en(t, y, T_FALLA - 0.01)),
                fmt(smin(b for a, b in zip(t, y) if T_FALLA <= a <= T_DESPEJE)), fmt(y[-1])))
        if sp:
            t, y = sp
            P("  farm P: pre %s MW  at the end %s MW" % (fmt(valor_en(t, y, T_FALLA - 0.01)), fmt(y[-1])))
        if ss:
            t, y = ss
            P("  speed: pre %s  min %s  max %s  at the end %s" % (
                fmt(valor_en(t, y, T_FALLA - 0.01)), fmt(smin(y)),
                fmt(smax(y)), fmt(y[-1])))
        for pre in ("CTw", "DFIG"):
            s1, s2 = serie(pre + " I1"), serie(pre + " I2")
            if s1 and s2:
                t, i1 = s1
                _, i2 = s2
                z = sorted(b / a for tt, a, b in zip(t, i1, i2)
                           if T_FALLA + 0.01 <= tt <= T_DESPEJE - 0.005 and a and b is not None)
                P("  %s: |I1| pre %s -> max during fault %s kA ; |I2|/|I1| during fault median %s" % (
                    pre, fmt(valor_en(t, i1, T_FALLA - 0.01)),
                    fmt(smax(b for a, b in zip(t, i1) if T_FALLA <= a <= T_DESPEJE + 0.02)),
                    fmt(z[len(z) // 2] if z else None)))
        exportar_csv(csv_n)
        for e in (e1, e2):
            e.Delete()
            creados.remove(e)
except Exception as exc:
    import traceback
    P("")
    P("EXCEPTION: %s" % exc)
    P(traceback.format_exc())
finally:
    for o in creados:
        try:
            o.Delete()
        except Exception:
            pass
    try:
        inc.SetAttribute("p_resvar", res_orig)
        sim.SetAttribute("tstop", tstop_orig)
    except Exception:
        pass
    P("")
    P("Cleanup: temporary objects deleted; p_resvar and tstop restored (%s s)." % tstop_orig)
    P("See the log validate_emt_setup.txt.")
    _f.close()

"""Pure functions of the validation batch (no PowerFactory or numpy: they run in the Python 3.9 of PF and are tested
separately with test_checks.py)."""
import cmath
import bisect
import hashlib
import math

TIPOS_SHC = {"abcg": (0, None), "ag": (2, 0), "bg": (2, 1), "cg": (2, 2), "abg": (3, 0), "bcg": (3, 1),
             "acg": (3, 2), "ab": (1, 0), "bc": (1, 1), "ac": (1, 2)}
# EvtShc attribute that sets the phases, according to i_shc (1 = phase-to-phase, 2 = single-phase to ground, 3 = phase-to-phase to ground)
ATRIB_FASES = {1: "i_p2psc", 2: "i_pspgf", 3: "i_p2pgf"}


def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cuantizar(t, t_base, paso):
    """moves t to the closest point of the grid t_base + k*step"""
    return t_base + round((t - t_base) / paso) * paso


def filas_nativas(t_nativo, malla, tol):
    """for each instant of the grid, the index of the native row that matches (|dt| <= tol) or None"""
    out = []
    for g in malla:
        j = bisect.bisect_left(t_nativo, g)
        mejor = None
        for k in (j - 1, j):
            if 0 <= k < len(t_nativo) and abs(t_nativo[k] - g) <= tol:
                if mejor is None or abs(t_nativo[k] - g) < abs(t_nativo[mejor] - g):
                    mejor = k
        out.append(None if mejor is None else _ultimo_igual(t_nativo, mejor))
    return out


def _ultimo_igual(t_nativo, k, eps=1e-9):
    """if there are repeated rows at the same instant (PowerFactory writes the event instant twice: before and
    after), the last one is taken (state after the event)"""
    while k + 1 < len(t_nativo) and abs(t_nativo[k + 1] - t_nativo[k]) <= eps:
        k += 1
    return k


def filas_mas_cercanas(t_nativo, malla):
    """index of the native row closest to each instant of the grid (without tolerance) and its distance"""
    out, dist = [], []
    for g in malla:
        j = bisect.bisect_left(t_nativo, g)
        cand = [k for k in (j - 1, j) if 0 <= k < len(t_nativo)]
        k = min(cand, key=lambda x: abs(t_nativo[x] - g))
        k = _ultimo_igual(t_nativo, k)
        out.append(k)
        dist.append(abs(t_nativo[k] - g))
    return out, dist


def resumen_nativo(t_nativo, max_irregulares=60):
    """diagnostic of the solver time: median step and rows where the step departs from it (events, re-synchronisation)"""
    n = len(t_nativo)
    if n < 3:
        return {"filas": n}
    d = sorted(t_nativo[i + 1] - t_nativo[i] for i in range(n - 1))
    med = d[len(d) // 2]
    irr = [(i, t_nativo[i], t_nativo[i + 1] - t_nativo[i]) for i in range(n - 1)
           if abs((t_nativo[i + 1] - t_nativo[i]) - med) > 1e-3 * med]
    return {"filas": n, "t_inicial": t_nativo[0], "t_final": t_nativo[-1], "paso_mediano": med,
            "paso_min": d[0], "paso_max": d[-1], "n_irregulares": len(irr),
            "irregulares": [{"fila": i, "t": t, "paso": dt} for i, t, dt in irr[:max_irregulares]]}


def fasor_ventana(t_rel, x, c0, n_ciclo):
    """phasor (peak) of 1 cycle with the n_ciclo samples whose t_rel (cycles) is in [c0, c0+1)"""
    idx = [i for i, t in enumerate(t_rel) if c0 - 1e-9 <= t < c0 + 1 - 1e-9]
    if len(idx) != n_ciclo:
        return None
    s = 0j
    for k, i in enumerate(idx):
        s += x[i] * cmath.exp(-2j * math.pi * k / n_ciclo)
    return 2 * s / n_ciclo


def clasificar_falla(ia, ib, ic, f_fase=0.25, f_tierra=0.10, i_min=0.02):
    """type observed from the phasors of the FAULT CURRENT (KCL: carries no load).
    Faulted phase: |I| >= f_fase * max ; ground: |Ia+Ib+Ic| >= f_tierra * max. A three-phase fault gives 'abc'."""
    if ia is None or ib is None or ic is None:
        return "sin_datos"
    m = max(abs(ia), abs(ib), abs(ic))
    if m < i_min:
        return "sin_corriente"
    fases = "".join(f for f, v in zip("abc", (ia, ib, ic)) if abs(v) >= f_fase * m)
    if len(fases) == 1:
        return fases + "g"                       # a single phase with current: it can only close through ground
    tierra = abs(ia + ib + ic) >= f_tierra * m
    if fases == "abc":
        return "abc"
    return fases + ("g" if tierra else "")


def tipo_comparable(tipo):
    """'abcg' and 'abc' are the same for the observation (the symmetrical fault has no zero sequence)"""
    return "abc" if tipo in ("abc", "abcg") else tipo


def esperado_evento(tipo, rf, t_on, t_off, pct_bus1):
    i_shc, fases = TIPOS_SHC[tipo]
    return {"i_shc": i_shc, "fases": fases, "R_f": rf, "X_f": 0.0, "time_on": t_on, "time_off": t_off,
            "pct_bus1": pct_bus1}


def comparar_evento(esp, sc, clr, ruta_obj, tol_t=1e-7, tol_r=1e-6):
    """esp = esperado_evento(...); sc/clr = attributes read back from the EvtShc (dict). Returns the list of
    discrepancies (empty = the event was set as requested). Strict attributes: target, instant, type, phases,
    R_f, X_f and, on a line, the location (fshcloc) and the line-fault flag (ishclne)."""
    mal = []
    if sc is None or clr is None:
        return ["the fault event or the clearing event is missing"]
    if sc.get("p_target") != ruta_obj:
        mal.append("target %s != %s" % (sc.get("p_target"), ruta_obj))
    if sc.get("time") is None or abs(float(sc["time"]) - esp["time_on"]) > tol_t:
        mal.append("instant %s != %.9f" % (sc.get("time"), esp["time_on"]))
    if sc.get("i_shc") is None or int(sc["i_shc"]) != esp["i_shc"]:
        mal.append("i_shc %s != %s" % (sc.get("i_shc"), esp["i_shc"]))
    if sc.get("R_f") is None or abs(float(sc["R_f"]) - esp["R_f"]) > tol_r:
        mal.append("R_f %s != %s" % (sc.get("R_f"), esp["R_f"]))
    if sc.get("X_f") is None or abs(float(sc["X_f"])) > tol_r:
        mal.append("X_f %s != 0" % sc.get("X_f"))
    if esp["fases"] is not None:
        a = ATRIB_FASES[esp["i_shc"]]
        if sc.get(a) is None:
            mal.append("could not read %s" % a)
        elif int(sc[a]) != esp["fases"]:
            mal.append("%s %s != %s" % (a, sc[a], esp["fases"]))
    if esp["pct_bus1"] is not None:
        if sc.get("fshcloc") is None or abs(float(sc["fshcloc"]) - esp["pct_bus1"]) > tol_r:
            mal.append("fshcloc %s != %s" % (sc.get("fshcloc"), esp["pct_bus1"]))
        if sc.get("ishclne") is None or int(sc["ishclne"]) != 1:
            mal.append("ishclne %s != 1" % sc.get("ishclne"))
    if clr.get("p_target") != ruta_obj:
        mal.append("clearing: target %s" % clr.get("p_target"))
    if clr.get("time") is None or abs(float(clr["time"]) - esp["time_off"]) > tol_t:
        mal.append("clearing: instant %s != %.9f" % (clr.get("time"), esp["time_off"]))
    if clr.get("i_shc") is None or int(clr["i_shc"]) != 4:
        mal.append("clearing: i_shc %s != 4" % clr.get("i_shc"))
    return mal


def cota_interpolacion(t, y, t_a, t_b):
    """bound of the LINEAR interpolation error to the native grid in [t_a, t_b): each sample is predicted from its two
    neighbours (2 steps apart) and the error at 1 step is taken as 1/4 of that residual (the linear error scales with the
    square of the step). Samples next to a step jump (events) are skipped. Returns the absolute maximum."""
    peor = 0.0
    i0 = bisect.bisect_left(t, t_a)
    i1 = bisect.bisect_left(t, t_b)
    for i in range(max(1, i0), min(len(t) - 1, i1)):
        h1, h2 = t[i] - t[i - 1], t[i + 1] - t[i]
        if h1 <= 0 or h2 <= 0 or abs(h1 - h2) > 1e-3 * max(h1, h2):
            continue
        pred = (y[i - 1] * h2 + y[i + 1] * h1) / (h1 + h2)
        peor = max(peor, abs(y[i] - pred) / 4.0)
    return peor


def filas_muestra(n, i0, i1, n_max=400):
    """indices for the parity: up to n_max rows of [i0, i1) plus 100 spread over the whole record"""
    a = list(range(max(0, i0), min(n, i1)))
    if len(a) > n_max:
        a = [a[int(k * (len(a) - 1) / (n_max - 1))] for k in range(n_max)]
    b = [int(k * (n - 1) / 99) for k in range(100)] if n > 1 else [0]
    return sorted(set(a) | set(b))


def residuo_kcl(fasores_por_elemento, piso=0.005):
    """relative residual of the sum of the currents of a bus in the pre-fault interval: max per phase of |sum| / max |element|.
    It must be ~0 if all connections have the same direction; a sign or a missing element takes it to O(1).
    Phases whose largest current is <= floor (kA) are not evaluated; a non-finite phasor gives infinity."""
    peor = 0.0
    for f in "abc":
        v = [x[f] for x in fasores_por_elemento if x.get(f) is not None]
        if not v or any(z != z for z in v):
            return float("inf")
        esc = max(abs(z) for z in v)
        if not esc > piso:                 # bus without current (e.g. isolated): nothing to compare in that phase
            continue
        peor = max(peor, abs(sum(v)) / esc)
    return peor

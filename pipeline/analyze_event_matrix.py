# -*- coding: utf-8 -*-
"""
analyze_event_matrix.py      (standard Python: numpy, pandas ; scipy and matplotlib if available)

Evaluates the matrix of generate_event_matrix.py with CONVENTIONAL distance relays at both
ends of the 7 lines (14 relays), with zone timers and power-swing blocking (PSB).
Does NOT use PowerFactory: reads the CSV.gz files and writes everything to rx_matriz_z3\\.

RELAYS (same processing as reference_relay.py, from which zones and loops are imported)
  DR2'9 (the one of Ber23), R9-2' | R4-9, R9C-4 | R8-9, R9-8 | R4-5, R5-4 | R5-6, R6-5 | R6-7, R7-6 |
  R7-8, R8-7. "Rx-y" = relay at bus x looking towards y. 5th-order Butterworth 400 Hz, 32 samples/
  cycle, one-cycle DFT, loops AG/BG/CG (k0 of their line) and AB/BC/CA.
  Quadrilateral zones of reference_relay: Z1 80 %, Z2 120 %, Z3 = line + 120 % of the LONGEST
  adjacent line at the remote bus (rule of reference_relay applied to all; note: reference_relay used 2'-9 for
  R4-9 and the longest is 8-9 -> the Z3 X reach of R4-9 goes from 130 to 139 ohm).
  Timers: Z1 instantaneous, Z2 0.3 s (typical), Z3 1.0 s (Ven21b; Puj25 0.8-1.2 s).
  PSB: two concentric quadrilaterals around Z3 (inner 1.1 x Z3, Bah23; outer 1.3 x the
  inner, as in the 39-bus study); if the positive-sequence impedance takes >= 3 cycles (60 ms,
  Had19c, Jal23) to go from the outer to the inner one -> swing -> blocks Z1, Z2 and Z3 while it
  stays inside the outer one. No unblocking by I0/I2 (basic PSB of the literature).

WINDOWS (which loops and which directional element are used in each part of the case)
  falla / falla_ini : fault loops, directional element with pre-fault memory voltage
  osc / estres / post : the 6 loops, without memory (the quadrilateral is already directional)
  The timers run over the complete record (a Z3 that picks up during the fault and continues
  afterwards counts continuously).

WHAT IS REPORTED
  A. PHASE VERIFICATION of each fault: measured faulted phases (sum of the currents at the
     two ends of the faulted line = fault current; for bus faults, drop of the phase voltage
     or collapse of the line-to-line voltage)
     against the label (bc, acg, ...). abcg = abc (no I0).
  B. SECURITY (no fault: swing, stress, contingency, switching, and after clearing):
     trips per zone without and with PSB, by family and variant ; unstable swings separately.
  C. FAULTS: zone reached against the GEOMETRIC zone (impedance of the forward path, without
     infeed or Rf) -> OK / underreach / overreach / does not see, by relay and variant.
  D. ZONE 3 BACKUP (F2 and F7, sustained fault 1.2 s): Z3 trip when the fault is only
     in the geometric Z3 of the relay, DFIG vs SYNC_EQ vs SIN_PARQUE (effect of the farm infeed).
  E. PSB: detection in swings (F3) and faults during a swing (F4) that get blocked.
  F. UNPREDICTABILITY of the trajectories (6-Oct): rotation of the impedance, relative length of the trajectory,
     trajectories that enter and leave a zone, spread across wind speeds for the same fault (DFIG vs SYNC_EQ) and
     speed of the swing inside the PSB blinder. New columns in ventanas.csv (run with "todo").

OUTPUTS (rx_matriz_z3\\ next to the script ; with "prueba": rx_matriz_z3\\_prueba\\)
  disparos.csv (case x relay) ; ventanas.csv (case x relay x window) ; fases.csv ;
  analyze_event_matrix.txt ; fig_osc_<id>.png (swing trajectories)
  INCREMENTAL: a case already evaluated (same file and same date) is not recomputed; "todo" redoes everything.

HOW TO RUN
  python analyze_event_matrix.py            (main matrix; it can run while
                                             the matrix is being generated: evaluates what exists)
  python analyze_event_matrix.py prueba     (_prueba folder)
  python analyze_event_matrix.py todo       (redo everything)
"""
import os, io, sys, math, time, heapq, re
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
ARGS = [a.lower() for a in sys.argv[1:]]
PRUEBA = "prueba" in ARGS
CARP = os.path.join(AQUI, "matriz_z3_ninebus", "_prueba" if PRUEBA else "")
SAL = os.path.join(AQUI, "rx_matriz_z3", "_prueba" if PRUEBA else "")
# 13-Oct: another case folder with  carpeta=<path relative to this script>  (e.g. the network variants:
#   python analyze_event_matrix.py todo carpeta=matriz_z3_ninebus_red\RED_DEBIL)
#   -> output in rx_<that path> (rx_matriz_z3_ninebus_red\RED_DEBIL); does not touch rx_matriz_z3\
for _a in sys.argv[1:]:
    if _a.lower().startswith("carpeta="):
        _rel = _a.split("=", 1)[1].strip().strip('"').rstrip("\\/")
        CARP = os.path.join(AQUI, _rel)
        SAL = os.path.join(AQUI, "rx_" + _rel)
        if not os.path.isfile(os.path.join(CARP, "indice_matriz.csv")):
            sys.exit("there is no indice_matriz.csv in %s" % CARP)
FUENTE_RX = os.path.join(AQUI, "reference_relay.py")

# ----------------------------------------------------------------------------- settings
T_ZONA = {1: 0.0, 2: 0.3, 3: 1.0}          # s
PSB_INT, PSB_EXT = 1.1, 1.3                # inner = 1.1 x Z3 (Bah23) ; outer = 1.3 x inner
PSB_DT_CICLOS = 3.0                        # Had19c, Jal23
PSB_BLOQUEA = (1, 2, 3)
I_MIN_KA = 0.02                            # current supervision (open line -> no measurement)
GUARDA_CICLOS = 1.5                        # after each clearing: the 1-cycle DFT (+ filter) still contains the
                                           # fault; those samples are not evaluated (1st run: false Z1 "post")
SIN_REL_SIN_PARQUE = ["DR2'9"]             # without the farm, the Bera relay has no source behind it (not evaluated)
RELES_INTERES = ["DR2'9", "R9-2'", "R4-9", "R9C-4", "R8-9", "R9-8"]
FIG_IDS = ["F3_L45_50_c15_AL", "F3_L45_50_c09_AL", "F3_L45_50_c03_QF"]
# =============================================================================

if not os.path.isfile(FUENTE_RX):
    raise SystemExit("reference_relay.py not found next to this script (zones and loops come from it)")
_codigo = io.open(FUENTE_RX, encoding="utf-8").read()
_MARCA = "# ---------------------------------------------------------------- principal"
if _MARCA not in _codigo:
    raise SystemExit("the definitions section was not found in reference_relay.py")
exec(compile(_codigo.split(_MARCA)[0], FUENTE_RX, "exec"))
# from there: F, N_RELE (32), N_CONS (8), ZL, R_ALCANCE, XC_SERIE, COMPENSAR_R49, zonas(), dentro(), LAZOS, A

# --- lines missing in reference_relay: WSCC 9-bus (Anderson) x 529 ohm (230 kV, 100 MVA), the same
#     that give exactly those of 4-9 and 8-9 of reference_relay ; lengths from the Z0 fit (x1 = 0.4497 ohm/km)
DZ0 = 0.3264 + 0.8172j                      # (Z0 - Z1) per km of line 2'-9 of Ber23
for _k, _z1, _km in (("4-5", 5.29 + 44.965j, 100.0), ("5-6", 8.993 + 48.668j, 108.22),
                     ("6-7", 20.631 + 89.93j, 199.98), ("7-8", 6.2951 + 53.3232j, 118.57)):
    ZL[_k] = (_z1, _z1 + DZ0 * _km)
Z_TWF = 1j * 0.03 * 230.0 ** 2 / 250.0      # fitted T WF: uk 3 % on 250 MVA (seen from 230 kV)
Z_CABLE = 0.19 + 0.24j
ZL["TWF"] = (Z_TWF, Z_TWF)

# line: (bus a, bus b, V at a, V at b, I at a, I at b)  (currents measured towards the line)
TOPO = {"2'-9": ("2'", "9", "V2p", "V9", "Iw", "Ig"),
        "4-9": ("4", "9C", "V4", "V9C", "I4_49", "I9C_49"),
        "8-9": ("8", "9", "V8", "V9", "I8_89", "I9_89"),
        "4-5": ("4", "5", "V4", "V5", "I45_4", "I45_5"),
        "5-6": ("5", "6", "V5", "V6", "I56_5", "I56_6"),
        "6-7": ("6", "7", "V6", "V7", "I67_6", "I67_7"),
        "7-8": ("7", "8", "V7", "V8", "I78_7", "I78_8")}
UNIDA = {"9C": "9", "9": "9"}                # 9 and 9C: same bus for the adjacent-line rule


def lineas_en(barra):
    b = UNIDA.get(barra, barra)
    return [k for k, v in TOPO.items() if UNIDA.get(v[0], v[0]) == b or UNIDA.get(v[1], v[1]) == b]


RELES2 = {}                                  # name: (V, I, line, adjacent, relay bus, remote bus)
for _ln, (_a, _b, _va, _vb, _ia, _ib) in TOPO.items():
    for (_x, _y, _v, _i) in ((_a, _b, _va, _ia), (_b, _a, _vb, _ib)):
        _ady = [l for l in lineas_en(_y) if l != _ln] or (["TWF"] if _y == "2'" else [])
        _ady = max(_ady, key=lambda l: abs(ZL[l][0]))
        _nom = "DR2'9" if (_ln == "2'-9" and _x == "2'") else ("R4-9" if (_ln == "4-9" and _x == "4") else "R%s-%s" % (_x, _y))
        RELES2[_nom] = (_v, _i, _ln, _ady, _x, _y)
POLY = {r: zonas(v[2], v[3]) for r, v in RELES2.items()}
POLY_INT = {r: p[3] * PSB_INT for r, p in POLY.items()}
POLY_EXT = {r: p[3] * PSB_INT * PSB_EXT for r, p in POLY.items()}

# --- graph for the GEOMETRIC zone (impedance of the forward path, without infeed or Rf)
ARISTAS = [(TOPO[k][0], TOPO[k][1], ZL[k][0], k) for k in TOPO] + [
    ("9", "9C", -1j * XC_SERIE, "C"), ("2'", "T33", Z_TWF, "TWF"), ("T33", "1'", Z_CABLE, "cable")]


def barra_corta(nom):
    nom = str(nom).strip()
    return {"Bus 2 prime": "2'", "Bus 1 prime": "1'", "Bus T33": "T33"}.get(nom, nom.replace("Bus ", ""))


def linea_corta(nom):
    return str(nom).replace("Line ", "").strip()


def dijkstra(origen, excl_arista, excl_nodo):
    dist, zc, cola = {origen: 0.0}, {origen: 0j}, [(0.0, origen)]
    while cola:
        d, n = heapq.heappop(cola)
        if d > dist.get(n, 1e18):
            continue
        for (a, b, z, k) in ARISTAS:
            if k == excl_arista or (n not in (a, b)):
                continue
            m = b if n == a else a
            if m == excl_nodo:
                continue
            nd = d + abs(z)
            if nd < dist.get(m, 1e18):
                dist[m], zc[m] = nd, zc[n] + z
                heapq.heappush(cola, (nd, m))
    return dist, zc


def z_camino(rele, falla):
    """fault = ("bus", bus) or ("lin", line, fraction from bus a of TOPO). None = behind/unreachable"""
    v, i, ln, ady, x, y = RELES2[rele]
    zl = ZL[ln][0]
    if falla[0] == "lin" and falla[1] == ln:
        p = falla[2] if TOPO[ln][0] == x else 1.0 - falla[2]
        return p * zl
    if falla[0] == "bus" and falla[1] == x:
        return None
    dist, zc = dijkstra(y, ln, x)
    if falla[0] == "bus":
        return (zl + zc[falla[1]]) if falla[1] in zc else None
    a, b = TOPO[falla[1]][0], TOPO[falla[1]][1]
    zf = ZL[falla[1]][0]
    cand = []
    if a in zc:
        cand.append((dist[a] + abs(falla[2] * zf), zc[a] + falla[2] * zf))
    if b in zc:
        cand.append((dist[b] + abs((1 - falla[2]) * zf), zc[b] + (1 - falla[2]) * zf))
    return (zl + min(cand, key=lambda c: c[0])[1]) if cand else None


def zona_geom(rele, falla):
    if falla is None or (falla[0] == "bus" and falla[1] in ("1'", "T33")):
        return np.nan          # behind the Dyn11 T WF: the loops on the 230 kV side are not those of the fault
    z = z_camino(rele, falla)
    if z is None:
        return 0
    for k in (1, 2, 3):
        if dentro(POLY[rele][k], np.array([z]))[0]:
            return k
    return 0


def falla_de(linea_barra, pct, desde):
    """index labels -> fault descriptor for z_camino"""
    if not isinstance(linea_barra, str) or not linea_barra.strip():
        return None
    if linea_barra.startswith("Bus"):
        return ("bus", barra_corta(linea_barra))
    ln = linea_corta(linea_barra)
    if ln not in TOPO:
        return None
    p = float(pct) / 100.0
    return ("lin", ln, p if barra_corta(desde) == TOPO[ln][0] else 1.0 - p)


def falla_de_txt(txt):
    """ 'Line 4-5@50%(B4)' -> descriptor"""
    m = re.match(r"(.+)@([\d.]+)%\((.+)\)", str(txt))
    if not m:
        return None
    ref = m.group(3)
    ref = "Bus " + ref[1:].replace("p", " prime") if ref.startswith("B") else ref
    return falla_de(m.group(1), m.group(2), ref)


# ----------------------------------------------------------------------------- processing
_FILTROS = {}


def filtro(n_ciclo):
    if n_ciclo not in _FILTROS:
        try:
            from scipy.signal import butter, lfilter
            b, a = butter(5, FC / (n_ciclo * F / 2.0))
            _FILTROS[n_ciclo] = (lambda x, b=b, a=a: lfilter(b, a, x)), "5th-order Butterworth %.0f Hz" % FC
        except Exception:
            h = np.sinc(2 * FC / (n_ciclo * F) * (np.arange(33) - 16)) * np.hamming(33)
            h /= h.sum()
            _FILTROS[n_ciclo] = (lambda x, h=h: np.convolve(x, h)[:len(x)]), "FIR %.0f Hz (no scipy)" % FC
    return _FILTROS[n_ciclo][0]


EK = np.exp(-2j * np.pi * np.arange(N_RELE) / N_RELE)


def fasor(x, n_ciclo):
    dec = n_ciclo // N_RELE
    y = filtro(n_ciclo)(np.nan_to_num(np.asarray(x, dtype=float)))[::dec]
    out = np.full(len(y), np.nan + 0j)
    if len(y) >= N_RELE:
        out[N_RELE - 1:] = np.sqrt(2) / N_RELE * np.convolve(y, EK[::-1], "valid")
    return out


def memoria_v(x, k_f):
    out = np.full(len(x), np.nan + 0j)
    k = np.arange(k_f, len(x))
    m = (k - (k_f - 1)) // N_RELE + 1
    src = k - m * N_RELE
    ok = src >= N_RELE - 1
    out[k[ok]] = x[src[ok]]
    return out


def corridas(mask):
    """list of (start, exclusive end) of the True stretches"""
    m = np.concatenate(([False], np.asarray(mask, dtype=bool), [False]))
    d = np.diff(m.astype(np.int8))
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))


def primer_disparo(mask, largo):
    for a, b in corridas(mask):
        if b - a >= largo:
            return a + largo - 1
    return None


def max_corrida(mask):
    c = corridas(mask)
    return max((b - a for a, b in c), default=0)


def bloqueo_psb(z1, rele, dt_muestras):
    """concentric: returns (blocking mask, first transit in ms or nan, swing detected)"""
    fin = np.isfinite(z1)
    zz = np.where(fin, z1, 1e9 + 0j)
    ext = dentro(POLY_EXT[rele], zz) & fin
    inn = dentro(POLY_INT[rele], zz) & fin
    blq = np.zeros(len(z1), dtype=bool)
    transito, detecta = np.nan, False
    for a, b in corridas(ext):
        ki = np.where(inn[a:b])[0]
        if not len(ki):
            continue
        tr = ki[0]
        tms = tr * 1000.0 / (F * N_RELE)
        if np.isnan(transito) or tms > transito:          # the slowest crossing of the case
            transito = tms
        if tr >= dt_muestras:
            blq[a + tr:b] = True
            detecta = True
    return blq, transito, detecta


def ventanas_de(r, t_fin):
    """[(name, t_start cycles, t_end cycles, loops or None (= the 6), memory t or None, fault)]"""
    fam = r["familia"]
    T = 1.0 / F
    G = GUARDA_CICLOS
    dur = float(r["falla_dur_s"]) / T if pd.notna(r.get("falla_dur_s")) and str(r.get("falla_dur_s")) != "" else None
    fl = falla_de(r.get("falla_linea_barra"), r.get("falla_pct"), r.get("falla_pct_desde"))
    tipo = r.get("falla_tipo")
    tf2 = None
    if pd.notna(r.get("t_falla2_s")) and str(r.get("t_falla2_s")) != "":
        tf2 = (float(r["t_falla2_s"]) - float(r["t_evento_s"])) / T
    if fam in ("F1_FALLA", "F2_Z3_SOSTENIDA"):
        return [("falla", 0.0, dur, LAZOS[tipo], 0.0, fl), ("post", dur + G, t_fin, None, None, None)]
    if fam in ("F3_OSCILACION", "F4_FALLA_EN_OSC"):
        dosc = float(r["osc_despeje_ciclos"])
        fi = falla_de_txt(r.get("osc_inicio"))
        v = [("falla_ini", 0.0, dosc, LAZOS["abcg"], 0.0, fi)]
        if fam == "F3_OSCILACION":
            return v + [("osc", dosc + G, t_fin, None, None, None)]
        return v + [("osc", dosc + G, tf2, None, None, None), ("falla", tf2, tf2 + dur, LAZOS[tipo], tf2, fl),
                    ("post", tf2 + dur + G, t_fin, None, None, None)]
    if fam == "F7_FALLA_EN_ESTRES":
        return [("estres", 0.0, tf2, None, None, None), ("falla", tf2, tf2 + dur, LAZOS[tipo], tf2, fl),
                ("post", tf2 + dur + G, t_fin, None, None, None)]
    return [("estres", 0.0, t_fin, None, None, None)]


def lazos_rele(D, n_ciclo, rele, cache):
    v, i, ln, ady, x, y = RELES2[rele]
    if (v, i) in cache:
        return cache[(v, i)]
    V = {f: fasor(D["%s_%s" % (v, f)].values, n_ciclo) for f in "abc"}
    I = {f: fasor(D["%s_%s" % (i, f)].values, n_ciclo) for f in "abc"}
    z1l, z0l = ZL[ln]
    k0 = (z0l - z1l) / (3 * z1l)
    i0 = (I["a"] + I["b"] + I["c"]) / 3
    lz = {"AG": (V["a"], I["a"] + 3 * k0 * i0), "BG": (V["b"], I["b"] + 3 * k0 * i0),
          "CG": (V["c"], I["c"] + 3 * k0 * i0), "AB": (V["a"] - V["b"], I["a"] - I["b"]),
          "BC": (V["b"] - V["c"], I["b"] - I["c"]), "CA": (V["c"] - V["a"], I["c"] - I["a"])}
    v1 = (V["a"] + A * V["b"] + A * A * V["c"]) / 3
    i1 = (I["a"] + A * I["b"] + A * A * I["c"]) / 3
    with np.errstate(all="ignore"):
        z = {e: np.where(np.abs(ii) > I_MIN_KA, vv / ii, np.nan + 0j) for e, (vv, ii) in lz.items()}
        z1 = np.where(np.abs(i1) > I_MIN_KA, v1 / i1, np.nan + 0j)
    cache[(v, i)] = (z, z1, lz, np.angle(z1l))
    return cache[(v, i)]


def impredecibilidad(rele, nv, ta, tb, t_rel, z, z1, usa, ade, lazos):
    """metrics of how erratic the trajectory is (literature: Ber23 Fig. 3, Yan25 rotation from -180 to 180 degrees,
    Raj24 variable impedance, Bah23 faster swing). Fault windows: cycles 1 to 6 from inception (the
    1st cycle is the DFT transition and is excluded), fault loops:
      giro_deg       sum of |delta angle| of the impedance (max over loops)
      recorrido_rel  trajectory length / median |Z| (max over loops)
      cambios_zona   number of times the zone containing the impedance changes (out/Z3/Z2/Z1; the lowest of the loops,
                     with the directional element of the window): 1 = enters and stays ; >= 2 = enters and leaves (erratic)
      zR_med, zX_med median impedance of the 1st fault loop between cycles 2 and 5 (for the spread across
                     wind speeds, computed in the report)
    Swing windows: vel_osc_ohm_s = median of |dZ1/dt| while Z1 is inside the outer PSB blinder
    (speed at which the swing crosses the zone region; Bah23)"""
    out = {"giro_deg": np.nan, "recorrido_rel": np.nan, "cambios_zona": np.nan, "zR_med": np.nan, "zX_med": np.nan,
           "vel_osc_ohm_s": np.nan}
    if nv in ("falla", "falla_ini") and lazos:
        m6 = (t_rel >= ta + 1.0) & (t_rel < min(tb, ta + 6.0))
        if m6.sum() < 4:
            return out
        giro, rec = 0.0, 0.0
        zi = np.full(len(t_rel), 4)
        for e in usa:
            zz = z[e]
            ok = m6 & np.isfinite(zz)
            if ok.sum() > 3:
                zs = zz[ok]
                giro = max(giro, float(np.degrees(np.abs(np.diff(np.unwrap(np.angle(zs)))).sum())))
                med = float(np.median(np.abs(zs)))
                if med > 0:
                    rec = max(rec, float(np.abs(np.diff(zs)).sum()) / med)
            fin = np.isfinite(zz)
            zsafe = np.where(fin, zz, 1e9 + 0j)
            for k in (3, 2, 1):
                dk = dentro(POLY[rele][k], zsafe) & fin & ade[e]
                zi = np.where(dk, np.minimum(zi, k), zi)
        seq = zi[m6]
        out.update({"giro_deg": round(giro, 1), "recorrido_rel": round(rec, 2),
                    "cambios_zona": int((np.diff(seq) != 0).sum()) + (1 if seq[0] != 4 else 0)})
        m25 = (t_rel >= ta + 2.0) & (t_rel < min(tb, ta + 5.0))
        zr = z[lazos[0]][m25]
        zr = zr[np.isfinite(zr)]
        if len(zr):
            out["zR_med"] = round(float(np.median(zr.real)), 2)
            out["zX_med"] = round(float(np.median(zr.imag)), 2)
    elif nv == "osc":
        w = (t_rel >= ta) & (t_rel < tb) & np.isfinite(z1)
        if w.sum() > 3:
            ext = dentro(POLY_EXT[rele], np.where(np.isfinite(z1), z1, 1e9 + 0j)) & w
            d = np.abs(np.diff(z1)) * F * N_RELE
            sel = ext[1:] & ext[:-1] & np.isfinite(d)
            if sel.sum() > 3:
                out["vel_osc_ohm_s"] = round(float(np.median(d[sel])), 1)
    return out


def evaluar_caso(r, D):
    n_ciclo = int(r["n_ciclo"])
    dec = n_ciclo // N_RELE
    t_rel = D["t_ciclos"].values[::dec]
    t_fin = float(t_rel[-1]) + 1e-9
    vent = ventanas_de(r, t_fin)
    dt_psb = int(round(PSB_DT_CICLOS * N_RELE))
    filas_d, filas_v, tray = [], [], {}
    cache = {}
    for rele in RELES2:
        if r.get("variante") == "SIN_PARQUE" and rele in SIN_REL_SIN_PARQUE:
            continue
        z, z1, lz, ang = lazos_rele(D, n_ciclo, rele, cache)
        dentro_k = {k: np.zeros(len(t_rel), dtype=bool) for k in (1, 2, 3)}
        info_v = []
        for (nv, ta, tb, lazos, tmem, fl) in vent:
            if ta is None or tb is None or tb <= ta:
                continue
            w = (t_rel >= ta) & (t_rel < tb)
            usa = lazos or list(z.keys())
            if tmem is not None:
                k_f = int(np.argmax(t_rel >= tmem))
                ade = {}
                for e in usa:
                    vm = memoria_v(lz[e][0], k_f)
                    with np.errstate(all="ignore"):
                        ade[e] = np.cos(np.angle(vm) - np.angle(lz[e][1]) - ang) > 0
            else:
                ade = {}
                for e in usa:
                    with np.errstate(all="ignore"):
                        ade[e] = np.cos(np.angle(lz[e][0]) - np.angle(lz[e][1]) - ang) > 0
            mejor = (0, "", np.nan)
            tmax = {}
            for k in (1, 2, 3):
                acc = np.zeros(len(t_rel), dtype=bool)
                for e in usa:
                    zz = z[e]
                    fin = np.isfinite(zz)
                    d = dentro(POLY[rele][k], np.where(fin, zz, 1e9 + 0j)) & fin & ade[e] & w
                    acc |= d
                    if mejor[0] == 0 or k <= mejor[0]:
                        j = primer_disparo(d, N_CONS)
                        if j is not None:
                            te = (t_rel[j - N_CONS + 1]) * 1000.0 / F
                            if mejor[0] == 0 or k < mejor[0] or te < mejor[2]:
                                mejor = (k, e, te)
                dentro_k[k] |= acc
                tmax[k] = max_corrida(acc) / (F * N_RELE)
            zg = zona_geom(rele, fl) if nv in ("falla", "falla_ini") else np.nan
            imp = impredecibilidad(rele, nv, ta, tb, t_rel, z, z1, usa, ade, lazos)
            fila_v = {"ventana": nv, "t_ini_ms": round(ta * 1000 / F, 1), "t_fin_ms": round(tb * 1000 / F, 1),
                      "zona_arranque": mejor[0], "lazo": mejor[1],
                      "t_arranque_ms": round(mejor[2], 1) if mejor[0] else "",
                      "t_max_Z2_s": round(tmax[2], 3), "t_max_Z3_s": round(tmax[3], 3), "zona_geom": zg}
            fila_v.update(imp)
            info_v.append(fila_v)
        blq, transito, detecta = bloqueo_psb(z1, rele, dt_psb)
        res = {}
        for psb in (False, True):
            best = None
            for k in (1, 2, 3):
                m = dentro_k[k] & (~blq if (psb and k in PSB_BLOQUEA) else True)
                j = primer_disparo(m, N_CONS + int(round(T_ZONA[k] * F * N_RELE)))
                if j is not None and (best is None or t_rel[j] < best[1]):
                    best = (k, t_rel[j])
            if best is None:
                res[psb] = (0, "", "")
            else:
                vn = next((v[0] for v in vent if v[1] is not None and v[2] is not None and v[1] <= best[1] < v[2]), "")
                res[psb] = (best[0], round(best[1] * 1000 / F, 1), vn)
        fin = np.isfinite(z1) & (t_rel >= 0)
        filas_d.append({"rele": rele, "zona_disparo": res[False][0], "t_disparo_ms": res[False][1],
                        "ventana_disparo": res[False][2], "zona_disparo_psb": res[True][0],
                        "t_disparo_psb_ms": res[True][1], "ventana_disparo_psb": res[True][2],
                        "psb_detecta": int(detecta), "psb_transito_max_ms": round(transito, 1) if not np.isnan(transito) else "",
                        "psb_bloqueo_ms": round(blq.sum() * 1000.0 / (F * N_RELE), 1),
                        "min_absZ1_ohm": round(float(np.nanmin(np.abs(z1[fin]))), 2) if fin.any() else ""})
        for iv in info_v:
            iv["rele"] = rele
            filas_v.append(iv)
        tray[rele] = (t_rel, z1)
    return filas_d, filas_v, tray


def estabilidad_de(D, excluir=None):
    """maximum rotor-angle difference between G1, G2 and G3 over the whole record (c:firel, degrees):
    > 180 = loss of synchronism (same criterion as the event-matrix generator for F3/F4/F8)"""
    # 13-Oct: (1) columns of out-of-service machines (all NaN, e.g. G2 in RED_DEBIL) are discarded; before,
    # they left the table empty; (2) c:firel comes in (-180, 180]: it is unwrapped, otherwise a pole slip
    # against G1 (0 degrees) shows as 180.0 and stayed 'estable'; (3) a machine without a recorded angle (SYNC_EQ)
    # that runs away (|speed - 1| > 5 % in the last 0.2 s of the record) ; 'excluir' = tripped generator (F8) is also marked 'inestable'
    cols = [c for c in ("G1_ang", "G2_ang", "G3_ang") if c in D.columns and c != "%s_ang" % excluir
            and np.isfinite(D[c].values.astype(float)).any()]
    if len(cols) < 2:
        return "", np.nan
    a = D[cols].values.astype(float)
    a = a[np.all(np.isfinite(a), axis=1)]
    if not len(a):
        return "", np.nan
    a = np.degrees(np.unwrap(np.radians(a), axis=0))
    dmax = float(np.max(a.max(axis=1) - a.min(axis=1)))
    embala = False
    for c in ("G1_speed", "G2_speed", "G3_speed", "SYNC_speed"):
        if c in D.columns and c != "%s_speed" % excluir:
            v = D[c].values.astype(float)
            v = v[np.isfinite(v)]
            n = max(1, int(0.2 * len(v) / max(1e-9, (D["t_s"].values[-1] - D["t_s"].values[0]))) if "t_s" in D.columns else 1)
            if len(v) and np.max(np.abs(v[-n:] - 1.0)) > 0.05:
                embala = True
    return ("inestable" if (dmax > 180.0 or embala) else "estable"), round(dmax, 1)


# ----------------------------------------------------------------------------- phase verification
V_BARRA = {"2'": "V2p", "4": "V4", "5": "V5", "6": "V6", "7": "V7", "8": "V8", "9": "V9", "9C": "V9C"}


def fases_medidas(r, D):
    fl = falla_de(r.get("falla_linea_barra"), r.get("falla_pct"), r.get("falla_pct_desde"))
    if fl is None:
        return None, "sin ubicacion"
    n_ciclo = int(r["n_ciclo"])
    t_rel = D["t_ciclos"].values[::n_ciclo // N_RELE]
    t_f = 0.0
    if r["familia"] in ("F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES"):
        t_f = (float(r["t_falla2_s"]) - float(r["t_evento_s"])) * F
    if fl[0] == "lin":
        ia, ib = TOPO[fl[1]][4], TOPO[fl[1]][5]
        X = {f: fasor(D["%s_%s" % (ia, f)].values + D["%s_%s" % (ib, f)].values, n_ciclo) for f in "abc"}
        metodo, umbral = "I falla (suma de extremos)", 0.4
    elif fl[1] in V_BARRA:
        X = {f: fasor(D["%s_%s" % (V_BARRA[fl[1]], f)].values, n_ciclo) for f in "abc"}
        metodo = "|V| en la barra"
    else:
        return None, "barra sin medida (detras de T WF)"
    k0 = int(np.argmin(np.abs(t_rel - (t_f - 1.0))))
    k1 = int(np.argmin(np.abs(t_rel - (t_f + 3.0))))
    if fl[0] == "lin":
        # sum of the currents at both ends = fault current ; ground if 3I0 >= 10 % (with a high Z0,
        # e.g. 2'-9 next to the delta side of the T WF, the 2F-G fault carries almost no ground current)
        dX = {f: X[f][k1] - X[f][k0] for f in "abc"}
        mx = max(abs(v) for v in dX.values())
        if not np.isfinite(mx) or mx <= 0:
            return None, "sin senal"
        fs = "".join(f for f in "abc" if abs(dX[f]) >= 0.4 * mx)
        tierra = abs(dX["a"] + dX["b"] + dX["c"]) >= 0.1 * mx
    else:
        # bus fault: phases with |V| < 0.6 of their pre-fault value ; ground if |V0| >= 10 % of pre-fault |V1|
        # (the 1st version used the change of the phasor and marked healthy phases that only change angle)
        v1p = abs(X["a"][k0] + A * X["b"][k0] + A * A * X["c"][k0]) / 3
        if not np.isfinite(v1p) or v1p <= 0:
            return None, "sin senal"
        fs = set(f for f in "abc" if abs(X[f][k1]) < 0.6 * abs(X[f][k0]))
        for f, g in (("a", "b"), ("b", "c"), ("c", "a")):        # phase-to-phase fault: the line-to-line voltage collapses
            if abs(X[f][k1] - X[g][k1]) < 0.4 * abs(X[f][k0] - X[g][k0]):   # even if |V| of one phase stays > 0.6
                fs |= {f, g}
        fs = "".join(f for f in "abc" if f in fs)
        tierra = abs(X["a"][k1] + X["b"][k1] + X["c"][k1]) / 3 >= 0.1 * v1p
    return fs + ("g" if (tierra and len(fs) < 3) else ""), metodo


def normal(tipo):
    t = str(tipo)
    return "abc" if t in ("abcg", "abc") else t


# ----------------------------------------------------------------------------- principal
os.makedirs(SAL, exist_ok=True)
_f = io.open(os.path.join(SAL, "analyze_event_matrix.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


F_IDX = os.path.join(CARP, "indice_matriz.csv")
if not os.path.isfile(F_IDX):
    raise SystemExit("%s not found" % F_IDX)
idx = pd.read_csv(F_IDX, dtype=str, keep_default_na=False)
if not PRUEBA:
    idx = idx[idx.perfil != "PRUEBA"]
idx = idx.drop_duplicates("archivo", keep="last").reset_index(drop=True)
for c in ("n_ciclo",):
    idx[c] = pd.to_numeric(idx[c], errors="coerce")
P("ANALYSIS OF THE Z3 / SWING MATRIX (%s) ; %s ; %d cases in the index"
  % (time.strftime("%Y-%m-%d %H:%M"), CARP, len(idx)))
P("  relays: %s" % ", ".join(RELES2))
P("  zones: Z1 80 %%, Z2 120 %%, Z3 line + 120 %% longest adjacent ; T: Z2 %.1f s, Z3 %.1f s ; PSB %.0f cycles, "
  "internal %.1f x Z3, external %.2f x Z3" % (T_ZONA[2], T_ZONA[3], PSB_DT_CICLOS, PSB_INT, PSB_INT * PSB_EXT))
for r_, (v_, i_, ln_, ady_, x_, y_) in RELES2.items():
    P("    %-6s V %-4s I %-7s line %-5s adjacent %-5s | X reach Z1 %5.1f Z2 %5.1f Z3 %6.1f prim. ohm"
      % (r_, v_, i_, ln_, ady_, POLY[r_][1][1:3, 1].max(), POLY[r_][2][1:3, 1].max(), POLY[r_][3][1:3, 1].max()))

F_D, F_V, F_F = (os.path.join(SAL, n) for n in ("disparos.csv", "ventanas.csv", "fases.csv"))
viejos = {"d": None, "v": None, "f": None}
hechos = set()
if "todo" not in ARGS and all(os.path.isfile(x) for x in (F_D, F_V, F_F)):
    viejos = {"d": pd.read_csv(F_D, dtype={"id": str}), "v": pd.read_csv(F_V, dtype={"id": str}),
              "f": pd.read_csv(F_F, dtype={"id": str})}
    hechos = set(zip(viejos["d"].archivo, viejos["d"].mtime))
META = ["id", "variante", "viento_ms", "familia", "clase", "falla_ubic", "falla_tipo", "falla_rf_ohm", "region_DR29",
        "osc_inicio", "osc_despeje_ciclos", "osc_modo", "osc_estado", "cargas", "fac_p", "fac_q", "linea_fuera",
        "contingencia", "estres"]
nuevos_d, nuevos_v, nuevos_f, trays = [], [], [], {}
t0 = time.time()
n_new = 0
for n, r in idx.iterrows():
    ruta = os.path.join(CARP, *str(r["archivo"]).replace("/", "\\").split("\\"))
    if not os.path.isfile(ruta):
        continue
    mt = int(os.path.getmtime(ruta))
    if (r["archivo"], mt) in hechos and r["id"] not in FIG_IDS:
        continue
    try:
        D = pd.read_csv(ruta)
        fd, fv, tray = evaluar_caso(r, D)
    except Exception as exc:
        P("  !! %s: %s" % (r["archivo"], exc))
        continue
    if r["id"] in FIG_IDS:
        trays[(r["id"], r["variante"], r["viento_ms"], r.get("osc_estado", ""), float(r["osc_despeje_ciclos"] or 0))] = tray
    if (r["archivo"], mt) in hechos:
        continue
    base = {k: r.get(k, "") for k in META}
    _cont = str(r.get("contingencia", "") or "")
    est_c, dang_c = estabilidad_de(D, _cont.split()[-1] if _cont.startswith("gen") else None)
    base.update({"archivo": r["archivo"], "mtime": mt, "estab_calc": est_c, "dang_max_calc": dang_c})
    for x in fd:
        x.update(base)
    for x in fv:
        x.update(base)
    nuevos_d += fd
    nuevos_v += fv
    if r["clase"] == "falla":
        fm, met = fases_medidas(r, D)
        nuevos_f.append(dict(base, etiqueta=r["falla_tipo"], fases_medidas=fm or "", metodo=met,
                             coincide=("" if fm is None else int(normal(fm) == normal(r["falla_tipo"])))))
    n_new += 1
    if n_new % 50 == 0:
        print("  %d new cases evaluated (%.0f s)..." % (n_new, time.time() - t0))


def juntar(viejo, nuevo):
    nv = pd.DataFrame(nuevo)
    if viejo is None or not len(viejo):
        return nv
    if not len(nv):
        return viejo
    viejo = viejo[~viejo.archivo.isin(set(nv.archivo))]
    return pd.concat([viejo, nv], ignore_index=True)


Dd, Dv, Df = juntar(viejos["d"], nuevos_d), juntar(viejos["v"], nuevos_v), juntar(viejos["f"], nuevos_f)
vivos = set(idx.archivo)
Dd, Dv = Dd[Dd.archivo.isin(vivos)], Dv[Dv.archivo.isin(vivos)]
if len(Df):
    Df = Df[Df.archivo.isin(vivos)]
Dd.to_csv(F_D, index=False)
Dv.to_csv(F_V, index=False)
Df.to_csv(F_F, index=False)
P("  evaluated now: %d cases (%.0f s) ; in total: %d cases x %d relays"
  % (n_new, time.time() - t0, Dd.archivo.nunique() if len(Dd) else 0, len(RELES2)))
if not len(Dd):
    raise SystemExit("nothing to analyze")


def ctx_de(var, v):
    try:
        return "%s %d" % (var, int(float(v)))
    except Exception:
        return str(var)


Dd["ctx"] = [ctx_de(a, b) for a, b in zip(Dd.variante, Dd.viento_ms)]
Dv["ctx"] = [ctx_de(a, b) for a, b in zip(Dv.variante, Dv.viento_ms)]
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 400)
zt = lambda z: "Z%d" % int(z) if (pd.notna(z) and str(z) not in ("", "0", "0.0")) else "-"

# ---------------------------------------------------------------- A. phases
P("")
P("=" * 100)
P("A. PHASE VERIFICATION (measured faulted phases vs label; abcg = abc)")
if len(Df):
    ok_ = Df[Df.coincide.astype(str).isin(["0", "1", "0.0", "1.0"])]
    P("  verified %d faults ; match %d ; do NOT match %d ; no direct measurement %d (Bus 1' and Bus T33, behind T WF)"
      % (len(ok_), (ok_.coincide.astype(float) == 1).sum(), (ok_.coincide.astype(float) == 0).sum(), len(Df) - len(ok_)))
    tab = ok_.assign(ok=ok_.coincide.astype(float) == 1).groupby("etiqueta").ok.agg(["sum", "count"])
    P("  by type (match / verified): " + " ; ".join("%s %d/%d" % (k, v["sum"], v["count"]) for k, v in tab.iterrows()))
    mal = ok_[ok_.coincide.astype(float) == 0]
    if len(mal):
        P("  those that do NOT match, grouped (location | label -> measured | method : cases ; variants):")
        g_ = mal.groupby(["falla_ubic", "etiqueta", "fases_medidas", "metodo"])
        for (u_, e_, m_, me_), h in sorted(g_, key=lambda kv: -len(kv[1]))[:30]:
            P("    %-28s %-5s -> %-5s | %-26s : %3d ; %s" % (u_, e_, m_, me_, len(h),
                                                           ",".join(sorted(set(h.variante.astype(str))))))

# ---------------------------------------------------------------- B. security
P("")
P("=" * 100)
P("B. SECURITY: trips WITHOUT a fault (windows osc / estres / post), by family and variant")
P("   (case-relay pairs that trip ; without PSB -> with PSB) ; UNSTABLE cases separately (rotor-angle difference > 180")
P("   degrees in the record: F3/F4/F8 from the index, the rest computed from G1-G3_ang). In an unstable case a")
P("   'post' trip is the passage through the electrical center of the loss of synchronism, not an undue fault trip")
seg = Dd[Dd.ventana_disparo.isin(["osc", "estres", "post"]) | Dd.ventana_disparo_psb.isin(["osc", "estres", "post"])].copy()
if "estab_calc" not in Dd.columns:
    Dd["estab_calc"] = ""
# 13-Oct: if the index or the computation (unwrapped angles / runaway machine) says 'inestable', the case is unstable
Dd["estab"] = ["inestable" if "inestable" in (str(x), str(y)) else
               (x if isinstance(x, str) and x.strip() and x != "nan" else
                (y if isinstance(y, str) and y.strip() and y != "nan" else "-"))
               for x, y in zip(Dd.osc_estado, Dd.estab_calc)]
for fam, g in Dd.groupby("familia"):
    filas = []
    for (ctx, est), h in g.groupby(["ctx", "estab"]):
        s0 = h[h.ventana_disparo.isin(["osc", "estres", "post"])]
        s1 = h[h.ventana_disparo_psb.isin(["osc", "estres", "post"])]
        cnt = lambda s, col: "/".join(str(int((s[col] == k).sum())) for k in (1, 2, 3))
        filas.append("%s%s: cases %d | Z1/Z2/Z3 without PSB %s, with PSB %s" % (
            ctx, (" [%s]" % est) if est not in ("-",) else "", h.archivo.nunique(), cnt(s0, "zona_disparo"),
            cnt(s1, "zona_disparo_psb")))
    P("  %s" % fam)
    for x in filas:
        P("    " + x)
mal_seg = Dd[Dd.ventana_disparo.isin(["osc", "estres", "post"])]
if len(mal_seg):
    P("  relays that trip most without a fault (without PSB): " + ", ".join(
        "%s %d" % (k, v) for k, v in mal_seg.rele.value_counts().head(8).items()))
z3c = Dv[Dv.ventana.isin(["osc", "estres"])]
if len(z3c):
    P("  maximum continuous time inside Z3 without a fault (s; timer %.1f s), by family and variant (max over relays):"
      % T_ZONA[3])
    P(z3c.pivot_table(index="familia", columns="ctx", values="t_max_Z3_s", aggfunc="max").round(2).to_string())

# ---------------------------------------------------------------- C. faults
P("")
P("=" * 100)
P("C. FAULTS: zone reached (pickup, fault loops) vs GEOMETRIC zone (forward path, without infeed)")
fv = Dv[Dv.ventana.isin(["falla"])].copy()


def ver(row):
    zg, za = row.zona_geom, row.zona_arranque
    if pd.isna(zg):
        return "?"
    zg, za = int(zg), int(za)
    if zg == 0:
        return "OK (no ve)" if za == 0 else "SOBREALCANCE (ve Z%d)" % za
    if za == zg:
        return "OK"
    if za == 0:
        return "NO VE"
    return "subalcance" if za > zg else "sobrealcance"


if len(fv):
    fv["veredicto"] = fv.apply(ver, axis=1)
    for fam in ("F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES"):
        g = fv[(fv.familia == fam) & fv.rele.isin(RELES_INTERES)]
        if not len(g):
            continue
        P("  %s (relays of interest; cases)" % fam)
        P(pd.crosstab([g.rele, g.zona_geom.map(zt)], [g.ctx, g.veredicto]).to_string())

# ---------------------------------------------------------------- D. Z3 backup
P("")
P("=" * 100)
P("D. ZONE 3 BACKUP (F2 and F7: sustained fault 1.2 s ; faults whose geometric zone is Z3)")
dd = Dd.merge(fv[["archivo", "rele", "zona_geom", "zona_arranque"]], on=["archivo", "rele"], how="inner") if len(fv) else Dd.iloc[:0]
d3 = dd[dd.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (dd.zona_geom == 3)]
if len(d3):
    d3 = d3.assign(res=d3.zona_disparo.map(lambda z: "trips Z%d" % z if z else "does NOT trip"),
                   res_psb=d3.zona_disparo_psb.map(lambda z: "trips Z%d" % z if z else "does NOT trip"))
    P("  without PSB:")
    P(pd.crosstab(d3.rele, [d3.ctx, d3.res]).to_string())
    P("  with PSB:")
    P(pd.crosstab(d3.rele, [d3.ctx, d3.res_psb]).to_string())
    ne = d3[d3.estab == "inestable"].archivo.nunique()
    P("  unstable cases among these faults: %d of %d (lose synchronism before or after clearing)"
      % (ne, d3.archivo.nunique()))
    if ne:
        P("  without PSB, ONLY stable cases:")
        P(pd.crosstab(d3[d3.estab != "inestable"].rele, [d3[d3.estab != "inestable"].ctx,
                                                       d3[d3.estab != "inestable"].res]).to_string())
        P("  unstable cases by family, variant and fault type (all locations):")
        ii = Dd[Dd.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"])].drop_duplicates("archivo")
        P(pd.crosstab([ii.familia, ii.falla_tipo], [ii.ctx, ii.estab]).to_string())
    P("  Z3 trip time (ms from the event), median by relay and variant:")
    P(d3[d3.zona_disparo == 3].pivot_table(index="rele", columns="ctx", values="t_disparo_ms", aggfunc="median").round(0).to_string())
else:
    P("  (no F2/F7 cases with geometric zone Z3 yet)")

# ---------------------------------------------------------------- E. PSB
P("")
P("=" * 100)
P("E. PSB")
f3 = Dd[Dd.familia == "F3_OSCILACION"]
if len(f3):
    P("  F3: relays that detect the swing (outer -> inner transit >= %.0f cycles), by variant and state:" % PSB_DT_CICLOS)
    P(f3.groupby(["ctx", "estab"]).agg(casos=("archivo", "nunique"), reles_detectan=("psb_detecta", "sum"),
                                       transito_max_ms=("psb_transito_max_ms", lambda s: pd.to_numeric(s, errors="coerce").max()))
      .to_string())
f4 = Dd[(Dd.familia == "F4_FALLA_EN_OSC") & (Dd.ventana_disparo == "falla")]
if len(f4):
    blq = f4[f4.ventana_disparo_psb != "falla"]
    P("  F4: trips during the 2nd fault without PSB %d ; of those, the PSB BLOCKS %d (by variant: %s)" % (
        len(f4), len(blq), ", ".join("%s %d/%d" % (c, (blq.ctx == c).sum(), (f4.ctx == c).sum()) for c in sorted(f4.ctx.unique()))))

# ---------------------------------------------------------------- F. unpredictability
P("")
P("=" * 100)
P("F. UNPREDICTABILITY OF THE TRAJECTORIES (faults: cycles 1-6 of the fault, fault loops ; DFIG vs SYNC_EQ vs SIN_PARQUE)")
P("   rotation = sum of |delta angle| of Z (degrees) ; path = trajectory length / |Z| ; erratic = the zone")
P("   changes 2 or more times (enters and leaves) ; only relays with the fault inside their geometric reach (Z1-Z3)")
if "giro_deg" in Dv.columns:
    fw = Dv[(Dv.ventana == "falla") & Dv.zona_geom.isin([1, 2, 3, 1.0, 2.0, 3.0])].copy()
    for c in ("giro_deg", "recorrido_rel", "cambios_zona", "zR_med", "zX_med", "vel_osc_ohm_s"):
        Dv[c] = pd.to_numeric(Dv[c], errors="coerce")
        if c in fw.columns:
            fw[c] = pd.to_numeric(fw[c], errors="coerce")
    fw["grupo"] = np.where(fw.rele == "DR2'9", "DR2'9 (farm)", "other relays")
    fw["zg"] = fw.zona_geom.map(zt)
    fw["erratica"] = (fw.cambios_zona >= 2).astype(float) * 100
    p90 = lambda x: np.nanpercentile(x, 90) if np.isfinite(x).any() else np.nan
    for fam in ("F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES"):
        g = fw[fw.familia == fam]
        if not len(g):
            continue
        P("")
        P("  %s: case-relay pairs %d" % (fam, len(g)))
        for col, fn, tit in (("giro_deg", "median", "median rotation (degrees)"), ("giro_deg", p90, "90th-percentile rotation (degrees)"),
                             ("recorrido_rel", "median", "median relative path length"),
                             ("erratica", "mean", "% of erratic trajectories (enter and leave a zone)")):
            T = g.pivot_table(index=["grupo", "zg"], columns="ctx", values=col, aggfunc=fn)
            P("   %s:" % tit)
            P(T.round(1).to_string())
    # spread across wind speeds (same fault, same variant): CV of the median impedance of the 1st loop
    P("")
    P("  SPREAD ACROSS WIND SPEEDS (8/9/11 m/s) of the impedance seen by the relay for THE SAME fault:")
    P("   |complex standard deviation| / |mean| of Z (cycles 2-5), median over faults ; DFIG vs SYNC_EQ (same P and Q)")
    dv = fw[fw.familia.isin(["F1_FALLA", "F2_Z3_SOSTENIDA"]) & fw.variante.isin(["DFIG", "SYNC_EQ"])].copy()
    dv["z"] = dv.zR_med + 1j * dv.zX_med
    filas_cv = []
    for (var, fam, rel, ub, ti, rf), h in dv.groupby(["variante", "familia", "rele", "falla_ubic", "falla_tipo", "falla_rf_ohm"]):
        zz = h.z.values[np.isfinite(h.z.values)]
        if len(zz) >= 2 and abs(zz.mean()) > 0:
            filas_cv.append({"variante": var, "familia": fam, "grupo": "DR2'9 (farm)" if rel == "DR2'9" else "other relays",
                             "zg": h.zg.iloc[0], "cv": float(np.sqrt(np.mean(np.abs(zz - zz.mean()) ** 2)) / abs(zz.mean()))})
    if filas_cv:
        CV = pd.DataFrame(filas_cv)
        P(CV.pivot_table(index=["familia", "grupo", "zg"], columns="variante", values="cv", aggfunc="median").round(3).to_string())
    else:
        P("   (no faults with more than one wind speed yet)")
    # swings: speed at which the impedance crosses the zone region
    os_ = Dv[(Dv.ventana == "osc") & (Dv.familia == "F3_OSCILACION")].copy()
    if len(os_):
        os_["estab"] = [x if isinstance(x, str) and x.strip() and x != "nan" else "-" for x in os_.osc_estado]
        P("")
        P("  F3: speed of the impedance inside the outer PSB blinder (|dZ1/dt|, prim. ohm/s; Bah23):")
        P(os_.groupby(["ctx", "estab"]).agg(casos_rele=("vel_osc_ohm_s", lambda x: int(np.isfinite(x).sum())),
                                            mediana=("vel_osc_ohm_s", "median"),
                                            p90=("vel_osc_ohm_s", p90)).round(0).to_string())
else:
    P("  (ventanas.csv without the new metrics: run with 'todo')")

# ---------------------------------------------------------------- swing figures
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = {"DFIG": "#c8641e", "SYNC_EQ": "#2c6fb0", "SIN_PARQUE": "#3a8a3a"}

    def min_osc(k, rr):
        if rr not in trays[k]:                # SIN_PARQUE does not evaluate DR2'9
            return 1e9
        t_, z_ = trays[k][rr]
        m = np.isfinite(z_) & (t_ > k[4] + 2) & (z_.real > 0)
        if not m.any():
            return 1e9
        p3 = POLY[rr][3]
        xr3, r3 = p3[1, 1], p3[2, 0]
        dr = np.maximum(0, z_[m].real - r3)
        dx = np.maximum(0, z_[m].imag - xr3)
        return float(np.hypot(dr, dx).min())

    for fid in FIG_IDS:
        ks = [k for k in trays if k[0] == fid]
        if not ks:
            continue
        # panel 1: the relay that the swing approaches most in the forward direction ; panel 2: DR2'9 (Ber23)
        rel = min(RELES2, key=lambda rr: min(min_osc(k, rr) for k in ks))
        fig, axs = plt.subplots(1, 2, figsize=(13, 6))
        for ax, rr in zip(axs, (rel, "DR2'9")):
            for kz, st in ((1, "-"), (2, "--"), (3, ":")):
                p = POLY[rr][kz]
                ax.fill(p[:, 0], p[:, 1], fill=False, ec="k", lw=1, ls=st)
            for pp, cc in ((POLY_INT[rr], "0.5"), (POLY_EXT[rr], "0.75")):
                ax.fill(pp[:, 0], pp[:, 1], fill=False, ec=cc, lw=0.8)
            for k in ks:
                if rr not in trays[k]:
                    continue
                t_, z_ = trays[k][rr]
                m = t_ > k[4] + 1
                ax.plot(z_[m].real, z_[m].imag, lw=0.9, color=cols.get(k[1], "k"),
                        label="%s %s (%s)" % (k[1], k[2], k[3] or "?"))
            r_box = POLY_EXT[rr][:, 0].max()
            x_box = POLY_EXT[rr][:, 1].max()
            lim = max(r_box, x_box) * 1.5
            ax.set_xlim(-0.25 * lim, lim)
            ax.set_ylim(-0.25 * lim, lim)
            ax.set_aspect("equal")
            ax.axhline(0, color="0.8", lw=0.5)
            ax.axvline(0, color="0.8", lw=0.5)
            ax.set_xlabel("R (ohm prim.)")
            ax.set_ylabel("X (ohm prim.)")
            ax.set_title("%s (after clearing)" % rr, fontsize=10)
            ax.legend(fontsize=8, loc="lower left")
        fig.suptitle("%s: positive-sequence impedance; Z1-Z3 black (Z1 solid, Z2 dashed, Z3 dotted), "
                     "PSB blinders gray" % fid, fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SAL, "fig_osc_%s.png" % fid), dpi=120)
        plt.close(fig)
        P("figure: fig_osc_%s.png (relays %s and DR2'9)" % (fid, rel))
except Exception as exc:
    P("no figures (%s)" % exc)
P("")
P("Done: %s" % SAL)
_f.close()

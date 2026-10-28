# -*- coding: utf-8 -*-
"""
analyze_event_matrix.py      (standard Python: numpy, pandas ; scipy and matplotlib if available)

Evaluates the matrix of generate_event_matrix.py with CONVENTIONAL distance relays at both
ends of the 7 lines (14 relays), with zone timers and power-swing blocking (PSB).
Does NOT use PowerFactory: reads the CSV.gz files and writes everything to relay_results_base\\.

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
     in the geometric Z3 of the relay, DFIG vs SYNC_EQ vs NO_FARM (effect of the farm infeed).
  E. PSB: detection in swings (F3) and faults during a swing (F4) that get blocked.
  F. UNPREDICTABILITY of the trajectories (6-Oct): rotation of the impedance, relative length of the trajectory,
     trajectories that enter and leave a zone, spread across wind speeds for the same fault (DFIG vs SYNC_EQ) and
     speed of the swing inside the PSB blinder. New columns in windows.csv (run with "todo").

OUTPUTS (relay_results_base\\ next to the script ; with "prueba": relay_results_base\\_test\\)
  trips.csv (case x relay) ; windows.csv (case x relay x window) ; phases.csv ;
  analyze_event_matrix.txt ; fig_osc_<id>.png (swing trajectories)
  INCREMENTAL: a case already evaluated (same file and same date) is not recomputed; "todo" redoes everything.

HOW TO RUN
  python analyze_event_matrix.py            (main matrix; it can run while
                                             the matrix is being generated: evaluates what exists)
  python analyze_event_matrix.py prueba     (_test folder)
  python analyze_event_matrix.py todo       (redo everything)
"""
import os, io, sys, math, time, heapq, re
import numpy as np
import pandas as pd
import labels

AQUI = os.path.dirname(os.path.abspath(__file__))
ARGS = [a.lower() for a in sys.argv[1:]]
PRUEBA = "prueba" in ARGS or "test" in ARGS
TODO = "todo" in ARGS or "all" in ARGS

_test_folder = "_test" if PRUEBA else ""
_base_cand = labels.find(AQUI, "campaign_base", "matriz_z3_ninebus")
CARP = os.path.join(str(_base_cand), _test_folder) if _test_folder else str(_base_cand)
SAL = os.path.join(AQUI, "relay_results_base", _test_folder)

# 13-Oct: another case folder with  folder=<path relative to this script> or carpeta=...
#   python analyze_event_matrix.py all folder=campaign_networks\WEAK_GRID
for _a in sys.argv[1:]:
    if _a.lower().startswith("folder=") or _a.lower().startswith("carpeta="):
        _rel = _a.split("=", 1)[1].strip().strip('"').rstrip("\\/")
        if os.path.isabs(_rel):
            CARP = _rel
        else:
            CARP = os.path.join(AQUI, _rel)
            if not os.path.isdir(CARP):
                _rel_alias = labels.translate_path(_rel)
                if os.path.isdir(os.path.join(AQUI, _rel_alias)):
                    CARP = os.path.join(AQUI, _rel_alias)
                else:
                    _rel_es = labels.translate_path(_rel, target="es")
                    if os.path.isdir(os.path.join(AQUI, _rel_es)):
                        CARP = os.path.join(AQUI, _rel_es)
        _norm_parts = labels.translate_path(_rel).replace("\\", "/").split("/")
        _subpath = None
        for i, part in enumerate(_norm_parts):
            if part in ("campaign_networks", "campaign_base", "reference_pilot"):
                _subpath = "/".join(_norm_parts[i:])
                break
        if _subpath:
            if _subpath.startswith("campaign_networks"):
                SAL = os.path.join(AQUI, _subpath.replace("campaign_networks", "relay_results_networks", 1))
            elif _subpath.startswith("campaign_base"):
                SAL = os.path.join(AQUI, _subpath.replace("campaign_base", "relay_results_base", 1))
            elif _subpath.startswith("reference_pilot"):
                SAL = os.path.join(AQUI, _subpath.replace("reference_pilot", "relay_results_pilot", 1))
            else:
                SAL = os.path.join(AQUI, "relay_results_" + _subpath)
        else:
            SAL = os.path.join(AQUI, "rx_" + _rel)
        if not os.path.isfile(str(labels.find(CARP, "case_index.csv", "indice_matriz.csv"))):
            sys.exit("there is no case_index.csv in %s" % CARP)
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


geometric_zone = zona_geom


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
    fam = r.get("family", r.get("familia"))
    T = 1.0 / F
    G = GUARDA_CICLOS
    dur_raw = r.get("fault_duration_s", r.get("falla_dur_s"))
    dur = float(dur_raw) / T if pd.notna(dur_raw) and str(dur_raw) != "" else None
    fl = falla_de(r.get("fault_element", r.get("falla_linea_barra")),
                  r.get("fault_position_pct", r.get("falla_pct")),
                  r.get("fault_position_measured_from", r.get("falla_pct_desde")))
    tipo = r.get("fault_type", r.get("falla_tipo"))
    tf2 = None
    t2_raw = r.get("t_second_event_s", r.get("t_falla2_s"))
    t1_raw = r.get("t_event_s", r.get("t_evento_s"))
    if pd.notna(t2_raw) and str(t2_raw) != "":
        tf2 = (float(t2_raw) - float(t1_raw)) / T
    if fam in ("F1_FAULT", "F1_FALLA", "F2_SUSTAINED_ZONE3_FAULT", "F2_Z3_SOSTENIDA"):
        return [("fault", 0.0, dur, LAZOS[tipo], 0.0, fl), ("post", dur + G, t_fin, None, None, None)]
    if fam in ("F3_SWING", "F3_OSCILACION", "F4_FAULT_DURING_SWING", "F4_FALLA_EN_OSC"):
        dosc = float(r.get("swing_initiator_clearing_cycles", r.get("osc_tciclos")))
        fi = falla_de_txt(r.get("swing_initiator_location", r.get("osc_ubic")))
        v = [("fault_initiator", 0.0, dosc, LAZOS["abcg"], 0.0, fi)]
        if fam in ("F3_SWING", "F3_OSCILACION"):
            return v + [("swing", dosc + G, t_fin, None, None, None)]
        return v + [("swing", dosc + G, tf2, None, None, None), ("fault", tf2, tf2 + dur, LAZOS[tipo], tf2, fl),
                    ("post", tf2 + dur + G, t_fin, None, None, None)]
    if fam in ("F7_FAULT_DURING_STRESS", "F7_FALLA_EN_ESTRES"):
        t_est = tf2 if tf2 is not None else float(r.get("stress_duration_cycles", 15.0))
        return [("stress", 0.0, t_est, None, None, None), ("fault", t_est, t_est + dur, LAZOS[tipo], t_est, fl),
                ("post", t_est + dur + G, t_fin, None, None, None)]
    return [("stress", 0.0, t_fin, None, None, None)]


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
    out = {"rotation_deg": np.nan, "relative_travel": np.nan, "zone_changes": np.nan, "z_r_med": np.nan, "z_x_med": np.nan,
           "swing_speed_ohm_s": np.nan}
    if nv in ("fault", "fault_initiator", "falla", "falla_ini") and lazos:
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
        out.update({"rotation_deg": round(giro, 1), "relative_travel": round(rec, 2),
                    "zone_changes": int((np.diff(seq) != 0).sum()) + (1 if seq[0] != 4 else 0)})
        m25 = (t_rel >= ta + 2.0) & (t_rel < min(tb, ta + 5.0))
        zr = z[lazos[0]][m25]
        zr = zr[np.isfinite(zr)]
        if len(zr):
            out["z_r_med"] = round(float(np.median(zr.real)), 2)
            out["z_x_med"] = round(float(np.median(zr.imag)), 2)
    elif nv in ("swing", "osc"):
        w = (t_rel >= ta) & (t_rel < tb) & np.isfinite(z1)
        if w.sum() > 3:
            ext = dentro(POLY_EXT[rele], np.where(np.isfinite(z1), z1, 1e9 + 0j)) & w
            d = np.abs(np.diff(z1)) * F * N_RELE
            sel = ext[1:] & ext[:-1] & np.isfinite(d)
            if sel.sum() > 3:
                out["swing_speed_ohm_s"] = round(float(np.median(d[sel])), 1)
    return out


def evaluar_caso(r, D):
    n_ciclo = int(r["samples_per_cycle"] if "samples_per_cycle" in r and pd.notna(r["samples_per_cycle"]) and str(r["samples_per_cycle"]) != "" else r.get("n_ciclo", 32))
    dec = n_ciclo // N_RELE
    tcol = labels.waveform_time_column(D)
    t_rel = D[tcol].values[::dec]
    t_fin = float(t_rel[-1]) + 1e-9
    vent = ventanas_de(r, t_fin)
    dt_psb = int(round(PSB_DT_CICLOS * N_RELE))
    filas_d, filas_v, tray = [], [], {}
    cache = {}
    for rele in RELES2:
        if (r.get("source_variant") == "NO_FARM" or r.get("variante") == "SIN_PARQUE") and rele in SIN_REL_SIN_PARQUE:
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
            zg = zona_geom(rele, fl) if nv in ("fault", "fault_initiator", "falla", "falla_ini") else np.nan
            imp = impredecibilidad(rele, nv, ta, tb, t_rel, z, z1, usa, ade, lazos)
            fila_v = {"window": nv, "t_start_ms": round(ta * 1000 / F, 1), "t_end_ms": round(tb * 1000 / F, 1),
                      "pickup_zone": mejor[0], "loop": mejor[1],
                      "t_pickup_ms": round(mejor[2], 1) if mejor[0] else "",
                      "t_max_z2_s": round(tmax[2], 3), "t_max_z3_s": round(tmax[3], 3), "geometric_zone": zg}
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
        filas_d.append({"relay": rele, "trip_zone": res[False][0], "t_trip_ms": res[False][1],
                        "trip_window": res[False][2], "trip_zone_psb": res[True][0],
                        "t_trip_psb_ms": res[True][1], "trip_window_psb": res[True][2],
                        "psb_detected": int(detecta), "psb_transit_max_ms": round(transito, 1) if not np.isnan(transito) else "",
                        "psb_block_ms": round(blq.sum() * 1000.0 / (F * N_RELE), 1),
                        "min_abs_z1_ohm": round(float(np.nanmin(np.abs(z1[fin]))), 2) if fin.any() else ""})
        for iv in info_v:
            iv["relay"] = rele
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
    return ("unstable" if (dmax > 180.0 or embala) else "stable"), round(dmax, 1)


# ----------------------------------------------------------------------------- phase verification
V_BARRA = {"2'": "V2p", "4": "V4", "5": "V5", "6": "V6", "7": "V7", "8": "V8", "9": "V9", "9C": "V9C"}


def fases_medidas(r, D):
    fl = falla_de(r.get("fault_element"), r.get("fault_position_pct"), r.get("fault_position_measured_from"))
    if fl is None:
        return None, "no location"
    n_ciclo = int(r["samples_per_cycle"])
    t_rel = D[labels.waveform_time_column(D)].values[::n_ciclo // N_RELE]
    t_f = 0.0
    if r["family"] in ("F4_FAULT_DURING_SWING", "F7_FAULT_DURING_STRESS"):
        t_f = (float(r["t_second_event_s"]) - float(r["t_event_s"])) * F
    if fl[0] == "lin":
        ia, ib = TOPO[fl[1]][4], TOPO[fl[1]][5]
        X = {f: fasor(D["%s_%s" % (ia, f)].values + D["%s_%s" % (ib, f)].values, n_ciclo) for f in "abc"}
        metodo, umbral = "fault current (sum of ends)", 0.4
    elif fl[1] in V_BARRA:
        X = {f: fasor(D["%s_%s" % (V_BARRA[fl[1]], f)].values, n_ciclo) for f in "abc"}
        metodo = "|V| at the bus"
    else:
        return None, "bus without measurement (behind T WF)"
    k0 = int(np.argmin(np.abs(t_rel - (t_f - 1.0))))
    k1 = int(np.argmin(np.abs(t_rel - (t_f + 3.0))))
    if fl[0] == "lin":
        # sum of the currents at both ends = fault current ; ground if 3I0 >= 10 % (with a high Z0,
        # e.g. 2'-9 next to the delta side of the T WF, the 2F-G fault carries almost no ground current)
        dX = {f: X[f][k1] - X[f][k0] for f in "abc"}
        mx = max(abs(v) for v in dX.values())
        if not np.isfinite(mx) or mx <= 0:
            return None, "no signal"
        fs = "".join(f for f in "abc" if abs(dX[f]) >= 0.4 * mx)
        tierra = abs(dX["a"] + dX["b"] + dX["c"]) >= 0.1 * mx
    else:
        # bus fault: phases with |V| < 0.6 of their pre-fault value ; ground if |V0| >= 10 % of pre-fault |V1|
        # (the 1st version used the change of the phasor and marked healthy phases that only change angle)
        v1p = abs(X["a"][k0] + A * X["b"][k0] + A * A * X["c"][k0]) / 3
        if not np.isfinite(v1p) or v1p <= 0:
            return None, "no signal"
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


F_IDX = labels.find(CARP, "case_index.csv", "indice_matriz.csv")
if not os.path.isfile(str(F_IDX)):
    raise SystemExit("%s not found" % F_IDX)
idx = labels.read_index(CARP)
if not PRUEBA:
    prof_col = "profile" if "profile" in idx.columns else ("perfil" if "perfil" in idx.columns else None)
    if prof_col:
        idx = idx[idx[prof_col] != "TEST"]
fcol = "file" if "file" in idx.columns else "archivo"
idx = idx.drop_duplicates(fcol, keep="last").reset_index(drop=True)
for c in ("samples_per_cycle", "n_ciclo"):
    if c in idx.columns:
        idx[c] = pd.to_numeric(idx[c], errors="coerce")

for old_k, new_k in [("archivo", "file"), ("id", "case_id"), ("familia", "family"), ("clase", "event_class"),
                     ("variante", "source_variant"), ("viento_ms", "wind_speed_ms"), ("perfil", "profile"),
                     ("n_ciclo", "samples_per_cycle"), ("falla_dur_s", "fault_duration_s"),
                     ("falla_tipo", "fault_type"), ("falla_ubic", "fault_location"),
                     ("falla_linea_barra", "fault_element"), ("falla_pct", "fault_position_pct"),
                     ("falla_pct_desde", "fault_position_measured_from"),
                     ("falla_rf_ohm", "fault_resistance_ohm"), ("region_DR29", "region_wrt_DR2p9"),
                     ("osc_tciclos", "swing_initiator_clearing_cycles"),
                     ("osc_ubic", "swing_initiator_location"), ("osc_modo", "swing_initiator_clearing_mode"),
                     ("osc_estado", "stability_state"),
                     ("t_falla2_s", "t_second_event_s"), ("t_evento_s", "t_event_s"),
                     ("cargas", "loads"), ("p_cargas", "load_p_factor"), ("q_cargas", "load_q_factor"),
                     ("lin_fuera", "line_out_of_service"), ("contingencia", "contingency"),
                     ("estres", "stress")]:
    if new_k in idx.columns and old_k not in idx.columns:
        idx[old_k] = idx[new_k]
    elif old_k in idx.columns and new_k not in idx.columns:
        idx[new_k] = idx[old_k]

P("ANALYSIS OF THE Z3 / SWING MATRIX (%s) ; %s ; %d cases in the index"
  % (time.strftime("%Y-%m-%d %H:%M"), CARP, len(idx)))
P("  relays: %s" % ", ".join(RELES2))
P("  zones: Z1 80 %%, Z2 120 %%, Z3 line + 120 %% longest adjacent ; T: Z2 %.1f s, Z3 %.1f s ; PSB %.0f cycles, "
  "internal %.1f x Z3, external %.2f x Z3" % (T_ZONA[2], T_ZONA[3], PSB_DT_CICLOS, PSB_INT, PSB_INT * PSB_EXT))
for r_, (v_, i_, ln_, ady_, x_, y_) in RELES2.items():
    P("    %-6s V %-4s I %-7s line %-5s adjacent %-5s | X reach Z1 %5.1f Z2 %5.1f Z3 %6.1f prim. ohm"
      % (r_, v_, i_, ln_, ady_, POLY[r_][1][1:3, 1].max(), POLY[r_][2][1:3, 1].max(), POLY[r_][3][1:3, 1].max()))

F_D, F_V, F_F = (os.path.join(SAL, n) for n in ("trips.csv", "windows.csv", "phases.csv"))
viejos = {"d": None, "v": None, "f": None}
hechos = set()
cand_d = labels.find(SAL, "trips.csv", "disparos.csv")
cand_v = labels.find(SAL, "windows.csv", "ventanas.csv")
cand_f = labels.find(SAL, "phases.csv", "fases.csv")
if not TODO and all(os.path.isfile(str(x)) for x in (cand_d, cand_v, cand_f)):
    viejos = {"d": labels.normalize(pd.read_csv(cand_d, dtype=str)),
              "v": labels.normalize(pd.read_csv(cand_v, dtype=str)),
              "f": labels.normalize(pd.read_csv(cand_f, dtype=str))}
    hechos = set(zip(viejos["d"].file, pd.to_numeric(viejos["d"].mtime, errors="coerce").fillna(0).astype(int)))

META = ["case_id", "source_variant", "wind_speed_ms", "family", "event_class", "fault_location", "fault_type", "fault_resistance_ohm", "region_wrt_DR2p9",
        "swing_initiator_location", "swing_initiator_clearing_cycles", "swing_initiator_clearing_mode", "stability_state", "loads", "load_p_factor", "load_q_factor", "line_out_of_service",
        "contingency", "stress"]
nuevos_d, nuevos_v, nuevos_f, trays = [], [], [], {}
t0 = time.time()
n_new = 0
for n, r in idx.iterrows():
    f_rel = str(r["file"]).replace("/", "\\")
    ruta = os.path.join(CARP, *f_rel.split("\\"))
    if not os.path.isfile(ruta):
        f_rel_es = labels.translate_path(f_rel, target="es")
        ruta_es = os.path.join(CARP, *f_rel_es.split("\\"))
        if os.path.isfile(ruta_es):
            ruta = ruta_es
        else:
            continue
    mt = int(os.path.getmtime(ruta))
    cid = r["case_id"]
    if (r["file"], mt) in hechos and cid not in FIG_IDS:
        continue
    try:
        D = pd.read_csv(ruta)
        fd, fv, tray = evaluar_caso(r, D)
    except Exception as exc:
        P("  !! %s: %s" % (r["file"], exc))
        continue
    if cid in FIG_IDS:
        trays[(cid, r["source_variant"], r["wind_speed_ms"], r.get("stability_state", ""), float(r.get("swing_initiator_clearing_cycles") or 0))] = tray
    if (r["file"], mt) in hechos:
        continue
    base = {k: r.get(k, "") for k in META}
    _cont = str(r.get("contingency", "") or "")
    est_c, dang_c = estabilidad_de(D, _cont.split()[-1] if (_cont.startswith("generator ") or _cont.startswith("gen ")) else None)
    base.update({"file": r["file"], "mtime": mt, "stability_calc": est_c, "dang_max_calc": dang_c})
    for x in fd:
        x.update(base)
    for x in fv:
        x.update(base)
    nuevos_d += fd
    nuevos_v += fv
    if r["event_class"] in ("fault", "falla"):
        fm, met = fases_medidas(r, D)
        f_tipo = r.get("fault_type", "")
        nuevos_f.append(dict(base, label=f_tipo, measured_phases=fm or "", method=met,
                             match=("" if fm is None else int(normal(fm) == normal(f_tipo)))))
    n_new += 1
    if n_new % 50 == 0:
        print("  %d new cases evaluated (%.0f s)..." % (n_new, time.time() - t0))


def juntar(viejo, nuevo):
    nv = pd.DataFrame(nuevo)
    if viejo is None or not len(viejo):
        return nv
    if not len(nv):
        return viejo
    viejo = viejo[~viejo.file.isin(set(nv.file))]
    return pd.concat([viejo, nv], ignore_index=True)


Dd, Dv, Df = juntar(viejos["d"], nuevos_d), juntar(viejos["v"], nuevos_v), juntar(viejos["f"], nuevos_f)
vivos = set(idx.file)
if "file" in Dd.columns:
    Dd = Dd[Dd.file.isin(vivos)]
if "file" in Dv.columns:
    Dv = Dv[Dv.file.isin(vivos)]
if len(Df) and "file" in Df.columns:
    Df = Df[Df.file.isin(vivos)]
Dd.to_csv(F_D, index=False)
Dv.to_csv(F_V, index=False)
Df.to_csv(F_F, index=False)
P("  evaluated now: %d cases (%.0f s) ; in total: %d cases x %d relays"
  % (n_new, time.time() - t0, Dd.file.nunique() if len(Dd) else 0, len(RELES2)))
if not len(Dd):
    raise SystemExit("nothing to analyze")


def ctx_de(var, v):
    try:
        return "%s %d" % (var, int(float(v)))
    except Exception:
        return str(var)


for df_obj in (Dd, Dv, Df):
    if df_obj is not None and len(df_obj):
        for o_k, n_k in [("archivo", "file"), ("id", "case_id"), ("familia", "family"), ("clase", "event_class"),
                         ("variante", "source_variant"), ("viento_ms", "wind_speed_ms"), ("rele", "relay"),
                         ("ventana", "window"), ("lazo", "loop"), ("zona_geom", "geometric_zone"),
                         ("zona_arranque", "pickup_zone"), ("t_arranque_ms", "t_pickup_ms"),
                         ("zona_disparo", "trip_zone"), ("t_disparo_ms", "t_trip_ms"),
                         ("ventana_disparo", "trip_window"), ("zona_disparo_psb", "trip_zone_psb"),
                         ("t_disparo_psb_ms", "t_trip_psb_ms"), ("ventana_disparo_psb", "trip_window_psb"),
                         ("psb_detecta", "psb_detected"), ("psb_transito_max_ms", "psb_transit_max_ms"),
                         ("psb_bloqueo_ms", "psb_block_ms"), ("min_absZ1_ohm", "min_abs_z1_ohm"),
                         ("estab_calc", "stability_calc"), ("t_ini_ms", "t_start_ms"),
                         ("t_fin_ms", "t_end_ms"), ("t_max_Z2_s", "t_max_z2_s"), ("t_max_Z3_s", "t_max_z3_s"),
                         ("giro_deg", "rotation_deg"), ("recorrido_rel", "relative_travel"),
                         ("cambios_zona", "zone_changes"), ("zR_med", "z_r_med"), ("zX_med", "z_x_med"),
                         ("vel_osc_ohm_s", "swing_speed_ohm_s"), ("etiqueta", "label"),
                         ("fases_medidas", "measured_phases"), ("metodo", "method"), ("coincide", "match"),
                         ("falla_tipo", "fault_type"), ("falla_ubic", "fault_location"),
                         ("falla_rf_ohm", "fault_resistance_ohm"), ("osc_estado", "stability_state")]:
            if n_k in df_obj.columns and o_k not in df_obj.columns:
                df_obj[o_k] = df_obj[n_k]
            elif o_k in df_obj.columns and n_k not in df_obj.columns:
                df_obj[n_k] = df_obj[o_k]

Dd["context"] = [ctx_de(a, b) for a, b in zip(Dd.source_variant, Dd.wind_speed_ms)]
Dv["context"] = [ctx_de(a, b) for a, b in zip(Dv.source_variant, Dv.wind_speed_ms)]
Dd["ctx"] = Dd["context"]
Dv["ctx"] = Dv["context"]
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 400)
zt = lambda z: "Z%d" % int(z) if (pd.notna(z) and str(z) not in ("", "0", "0.0")) else "-"

# ---------------------------------------------------------------- A. phases
P("")
P("=" * 100)
P("A. PHASE VERIFICATION (measured faulted phases vs label; abcg = abc)")
if len(Df):
    ok_ = Df[Df["match"].astype(str).isin(["0", "1", "0.0", "1.0"])]
    P("  verified %d faults ; match %d ; do NOT match %d ; no direct measurement %d (Bus 1' and Bus T33, behind T WF)"
      % (len(ok_), (ok_["match"].astype(float) == 1).sum(), (ok_["match"].astype(float) == 0).sum(), len(Df) - len(ok_)))
    tab = ok_.assign(ok=ok_["match"].astype(float) == 1).groupby("label").ok.agg(["sum", "count"])
    P("  by type (match / verified): " + " ; ".join("%s %d/%d" % (k, v["sum"], v["count"]) for k, v in tab.iterrows()))
    mal = ok_[ok_["match"].astype(float) == 0]
    if len(mal):
        P("  those that do NOT match, grouped (location | label -> measured | method : cases ; variants):")
        g_ = mal.groupby(["fault_location", "label", "measured_phases", "method"])
        for (u_, e_, m_, me_), h in sorted(g_, key=lambda kv: -len(kv[1]))[:30]:
            P("    %-28s %-5s -> %-5s | %-26s : %3d ; %s" % (u_, e_, m_, me_, len(h),
                                                           ",".join(sorted(set(h.source_variant.astype(str))))))

# ---------------------------------------------------------------- B. security
P("")
P("=" * 100)
P("B. SECURITY: trips WITHOUT a fault (windows osc / estres / post), by family and variant")
P("   (case-relay pairs that trip ; without PSB -> with PSB) ; UNSTABLE cases separately (rotor-angle difference > 180")
P("   degrees in the record: F3/F4/F8 from the index, the rest computed from G1-G3_ang). In an unstable case a")
P("   'post' trip is the passage through the electrical center of the loss of synchronism, not an undue fault trip")
seg = Dd[Dd.trip_window.isin(["swing", "stress", "post", "osc", "estres"]) | Dd.trip_window_psb.isin(["swing", "stress", "post", "osc", "estres"])].copy()
if "stability_calc" not in Dd.columns:
    Dd["stability_calc"] = ""
# 13-Oct: if the index or the computation (unwrapped angles / runaway machine) says 'inestable', the case is unstable
Dd["estab"] = ["unstable" if "unstable" in (str(x), str(y)) else
               (x if isinstance(x, str) and x.strip() and x != "nan" else
                (y if isinstance(y, str) and y.strip() and y != "nan" else "-"))
               for x, y in zip(Dd.stability_state, Dd.stability_calc)]
for fam, g in Dd.groupby("family"):
    filas = []
    for (ctx, est), h in g.groupby(["context", "estab"]):
        s0 = h[h.trip_window.isin(["swing", "stress", "post", "osc", "estres"])]
        s1 = h[h.trip_window_psb.isin(["swing", "stress", "post", "osc", "estres"])]
        cnt = lambda s, col: "/".join(str(int((s[col] == k).sum())) for k in (1, 2, 3))
        filas.append("%s%s: cases %d | Z1/Z2/Z3 without PSB %s, with PSB %s" % (
            ctx, (" [%s]" % est) if est not in ("-",) else "", h.file.nunique(), cnt(s0, "trip_zone"),
            cnt(s1, "trip_zone_psb")))
    P("  %s" % fam)
    for x in filas:
        P("    " + x)
mal_seg = Dd[Dd.trip_window.isin(["swing", "stress", "post", "osc", "estres"])]
if len(mal_seg):
    P("  relays that trip most without a fault (without PSB): " + ", ".join(
        "%s %d" % (k, v) for k, v in mal_seg.relay.value_counts().head(8).items()))
z3c = Dv[Dv.window.isin(["swing", "stress", "osc", "estres"])]
if len(z3c):
    P("  maximum continuous time inside Z3 without a fault (s; timer %.1f s), by family and variant (max over relays):"
      % T_ZONA[3])
    P(z3c.pivot_table(index="family", columns="context", values="t_max_z3_s", aggfunc="max").round(2).to_string())

# ---------------------------------------------------------------- C. faults
P("")
P("=" * 100)
P("C. FAULTS: zone reached (pickup, fault loops) vs GEOMETRIC zone (forward path, without infeed)")
fv = Dv[Dv.window.isin(["fault", "falla"])].copy()


def ver(row):
    zg, za = row.geometric_zone, row.pickup_zone
    if pd.isna(zg):
        return "?"
    zg, za = int(zg), int(za)
    if zg == 0:
        return "OK (does not see)" if za == 0 else "OVERREACH (sees Z%d)" % za
    if za == zg:
        return "OK"
    if za == 0:
        return "DOES NOT SEE"
    return "underreach" if za > zg else "overreach"


if len(fv):
    fv["verdict"] = fv.apply(ver, axis=1)
    fv["veredicto"] = fv["verdict"]
    for fam in ("F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT", "F4_FAULT_DURING_SWING", "F7_FAULT_DURING_STRESS"):
        g = fv[(fv.family == fam) & fv.relay.isin(RELES_INTERES)]
        if not len(g):
            continue
        P("  %s (relays of interest; cases)" % fam)
        P(pd.crosstab([g.relay, g.geometric_zone.map(zt)], [g.context, g.verdict]).to_string())

# ---------------------------------------------------------------- D. Z3 backup
P("")
P("=" * 100)
P("D. ZONE 3 BACKUP (F2 and F7: sustained fault 1.2 s ; faults whose geometric zone is Z3)")
dd = Dd.merge(fv[["file", "relay", "geometric_zone", "pickup_zone"]], on=["file", "relay"], how="inner") if len(fv) else Dd.iloc[:0]
d3 = dd[dd.family.isin(["F2_SUSTAINED_ZONE3_FAULT", "F7_FAULT_DURING_STRESS"]) & (dd.geometric_zone == 3)]
if len(d3):
    d3 = d3.assign(res=d3.trip_zone.map(lambda z: "trips Z%d" % z if z else "does NOT trip"),
                   res_psb=d3.trip_zone_psb.map(lambda z: "trips Z%d" % z if z else "does NOT trip"))
    P("  without PSB:")
    P(pd.crosstab(d3.relay, [d3.context, d3.res]).to_string())
    P("  with PSB:")
    P(pd.crosstab(d3.relay, [d3.context, d3.res_psb]).to_string())
    ne = d3[d3.estab == "unstable"].file.nunique()
    P("  unstable cases among these faults: %d of %d (lose synchronism before or after clearing)"
      % (ne, d3.file.nunique()))
    if ne:
        P("  without PSB, ONLY stable cases:")
        P(pd.crosstab(d3[d3.estab != "unstable"].relay, [d3[d3.estab != "unstable"].context,
                                                       d3[d3.estab != "unstable"].res]).to_string())
        P("  unstable cases by family, variant and fault type (all locations):")
        ii = Dd[Dd.family.isin(["F2_SUSTAINED_ZONE3_FAULT", "F7_FAULT_DURING_STRESS"])].drop_duplicates("file")
        P(pd.crosstab([ii.family, ii.fault_type], [ii.context, ii.estab]).to_string())
    P("  Z3 trip time (ms from the event), median by relay and variant:")
    P(d3[d3.trip_zone == 3].pivot_table(index="relay", columns="context", values="t_trip_ms", aggfunc="median").round(0).to_string())
else:
    P("  (no F2/F7 cases with geometric zone Z3 yet)")

# ---------------------------------------------------------------- E. PSB
P("")
P("=" * 100)
P("E. PSB")
f3 = Dd[Dd.family == "F3_SWING"]
if len(f3):
    P("  F3: relays that detect the swing (outer -> inner transit >= %.0f cycles), by variant and state:" % PSB_DT_CICLOS)
    P(f3.groupby(["context", "estab"]).agg(cases=("file", "nunique"), relays_detecting=("psb_detected", "sum"),
                                           transit_max_ms=("psb_transit_max_ms", lambda s: pd.to_numeric(s, errors="coerce").max()))
      .to_string())
f4 = Dd[(Dd.family == "F4_FAULT_DURING_SWING") & (Dd.trip_window.isin(["fault", "falla"]))]
if len(f4):
    blq = f4[~f4.trip_window_psb.isin(["fault", "falla"])]
    P("  F4: trips during the 2nd fault without PSB %d ; of those, the PSB BLOCKS %d (by variant: %s)" % (
        len(f4), len(blq), ", ".join("%s %d/%d" % (c, (blq.context == c).sum(), (f4.context == c).sum()) for c in sorted(f4.context.unique()))))

# ---------------------------------------------------------------- F. unpredictability
P("")
P("=" * 100)
P("F. UNPREDICTABILITY OF THE TRAJECTORIES (faults: cycles 1-6 of the fault, fault loops ; DFIG vs SYNC_EQ vs NO_FARM)")
P("   rotation = sum of |delta angle| of Z (degrees) ; path = trajectory length / |Z| ; erratic = the zone")
P("   changes 2 or more times (enters and leaves) ; only relays with the fault inside their geometric reach (Z1-Z3)")
if "rotation_deg" in Dv.columns:
    fw = Dv[(Dv.window.isin(["fault", "falla"])) & Dv.geometric_zone.isin([1, 2, 3, 1.0, 2.0, 3.0])].copy()
    for c in ("rotation_deg", "relative_travel", "zone_changes", "z_r_med", "z_x_med", "swing_speed_ohm_s"):
        Dv[c] = pd.to_numeric(Dv[c], errors="coerce")
        if c in fw.columns:
            fw[c] = pd.to_numeric(fw[c], errors="coerce")
    fw["grupo"] = np.where(fw.relay == "DR2'9", "DR2'9 (farm)", "other relays")
    fw["zg"] = fw.geometric_zone.map(zt)
    fw["erratica"] = (fw.zone_changes >= 2).astype(float) * 100
    p90 = lambda x: np.nanpercentile(x, 90) if np.isfinite(x).any() else np.nan
    for fam in ("F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT", "F4_FAULT_DURING_SWING", "F7_FAULT_DURING_STRESS"):
        g = fw[fw.family == fam]
        if not len(g):
            continue
        P("")
        P("  %s: case-relay pairs %d" % (fam, len(g)))
        for col, fn, tit in (("rotation_deg", "median", "median rotation (degrees)"), ("rotation_deg", p90, "90th-percentile rotation (degrees)"),
                             ("relative_travel", "median", "median relative path length"),
                             ("erratica", "mean", "% of erratic trajectories (enter and leave a zone)")):
            T = g.pivot_table(index=["grupo", "zg"], columns="context", values=col, aggfunc=fn)
            P("   %s:" % tit)
            P(T.round(1).to_string())
    # spread across wind speeds (same fault, same variant): CV of the median impedance of the 1st loop
    P("")
    P("  SPREAD ACROSS WIND SPEEDS (8/9/11 m/s) of the impedance seen by the relay for THE SAME fault:")
    P("   |complex standard deviation| / |mean| of Z (cycles 2-5), median over faults ; DFIG vs SYNC_EQ (same P and Q)")
    dv = fw[fw.family.isin(["F1_FAULT", "F2_SUSTAINED_ZONE3_FAULT"]) & fw.source_variant.isin(["DFIG", "SYNC_EQ"])].copy()
    dv["z"] = dv.z_r_med + 1j * dv.z_x_med
    filas_cv = []
    for (var, fam, rel, ub, ti, rf), h in dv.groupby(["source_variant", "family", "relay", "fault_location", "fault_type", "fault_resistance_ohm"]):
        zz = h.z.values[np.isfinite(h.z.values)]
        if len(zz) >= 2 and abs(zz.mean()) > 0:
            filas_cv.append({"source_variant": var, "family": fam, "grupo": "DR2'9 (farm)" if rel == "DR2'9" else "other relays",
                             "zg": h.zg.iloc[0], "cv": float(np.sqrt(np.mean(np.abs(zz - zz.mean()) ** 2)) / abs(zz.mean()))})
    if filas_cv:
        CV = pd.DataFrame(filas_cv)
        P(CV.pivot_table(index=["family", "grupo", "zg"], columns="source_variant", values="cv", aggfunc="median").round(3).to_string())
    else:
        P("   (no faults with more than one wind speed yet)")
    # swings: speed at which the impedance crosses the zone region
    os_ = Dv[(Dv.window.isin(["swing", "osc"])) & (Dv.family == "F3_SWING")].copy()
    if len(os_):
        os_["estab"] = [x if isinstance(x, str) and x.strip() and x != "nan" else "-" for x in os_.stability_state]
        P("")
        P("  F3: speed of the impedance inside the outer PSB blinder (|dZ1/dt|, prim. ohm/s; Bah23):")
        P(os_.groupby(["context", "estab"]).agg(relay_cases=("swing_speed_ohm_s", lambda x: int(np.isfinite(x).sum())),
                                                median=("swing_speed_ohm_s", "median"),
                                                p90=("swing_speed_ohm_s", p90)).round(0).to_string())
else:
    P("  (windows.csv without the new metrics: run with 'todo')")

# ---------------------------------------------------------------- swing figures
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = {"DFIG": "#c8641e", "SYNC_EQ": "#2c6fb0", "NO_FARM": "#3a8a3a"}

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

# -*- coding: utf-8 -*-
"""
reference_relay.py      (standard Python: numpy, pandas, matplotlib; scipy if available)

R-X trajectories and zones of the distance relays for the 400 cases of the
reference pilot (generate_reference_pilot.py). Does NOT use PowerFactory: reads the
CSV files in reference_pilot\\ and writes results to relay_results_pilot\\. Everything stays on your PC.

RELAYS
------
  DR2'9 : at Bus 2' looking towards Bus 9 (V2p, Iw)  -> the relay of Bera et al. (CTw)
  R4-9  : at Bus 4 looking towards Bus 9 through Line 4-9 (V4, I4_49): backup
  R8-9  : at Bus 8 looking towards Bus 9 through Line 8-9 (V8, I8_89): backup
  Elements: AG, BG, CG (with the k0 compensation of their line) and AB, BC, CA.

PROCESSING (as in Ber23, converted to 50 Hz)
--------------------------------------------
  5th-order low-pass Butterworth at 400 Hz (Bera: 480 Hz at 60 Hz) and
  relay sampling at 1600 Hz = 32 samples/cycle (Bera: 1920 Hz); phasor by a
  full-cycle DFT, recomputed at every sample. Without scipy an equivalent FIR
  is used (a warning is printed).

ZONES (quadrilaterals; PRIMARY ohm; adjustable below)
-----------------------------------------------------
  Z1 = 80 % of the protected line (Ber23: Z1 80 % of 2'-9). Z2 = 120 %.
  R4-9: COMPENSAR_R49 selects setting on the line with or without the series capacitor.
  Z3 = line + 120 % of the longest adjacent line (without series compensation).
  Shape taken from Fig. 3 of Ber23: reactance top tilted -10 degrees, directional
  lower boundary at -10 degrees, left side at 110 degrees, resistive reach
  ~ 104 primary ohm (25 secondary ohm with CTR/VTR ~ 0.24, which is what makes
  the Z1 of the figure -X ~ 6 ohm- match 80 % of 31.2 ohm).
  Figures are drawn in SECONDARY ohm (x K_SEC) to compare them with Bera.

DIRECTION
---------
  Each element is supervised by a directional element with MEMORY voltage
  (the pre-fault phasor of the same loop, taken an integer number of cycles
  earlier): forward if the angle V_mem - I_loop is within 90 degrees
  of the line angle. This way a fault at the relay bus (V ~ 0) is not
  mistaken for a forward fault.

DECISION
--------
  The FAULT LOOPS are evaluated (ag -> AG ; bc -> BC ; abg -> AB, AG, BG ;
  abcg -> AB, BC, CA), as in Fig. 3 of Bera; the zone reached by ANY loop is
  also reported (column zona_cualquier_lazo: without a phase selector,
  healthy loops may enter Z3 in reverse faults).
  An element "enters" a zone if it stays inside for N_CONS consecutive samples
  (8 = 1/4 cycle) between the fault and its clearing (6 cycles). The lowest
  zone reached by any element is reported, with which element and when.
  Expected for DR2'9: loc 4 and 5 (on the line) -> Z1 ; loc 6, 7, 8 (beyond
  Bus 9) -> Z2 or Z3, never Z1 ; loc 1, 2, 3 (behind the relay) -> none.
  Z1 at loc 6-8 = OVERREACH (what Ber23 shows in its Fig. 3).

OUTPUTS (folder relay_results_pilot next to the script)
  rx_piloto_resumen.csv : per case and relay: zone, element, entry time, verdict
  relay_results_pilot.txt         : tables by location and fault type
  fig_rx_loc7.png       : as Fig. 3 of Ber23 (loc 7, 11 m/s, YD, k = 0)
  fig_rx_<location>.png : AG and BC of DR2'9 for 1F-G and 3F at each location

HOW TO RUN
  python reference_relay.py      (from PowerFactory's Python\\3.9 folder,
  where reference_pilot\\ is, or change CARPETA below)
"""
import os, io, sys, math
import numpy as np
import pandas as pd
import labels

AQUI = os.path.dirname(os.path.abspath(__file__))
_pilot_cand = labels.find(AQUI, "reference_pilot", "piloto_ninebus")
CARPETA = str(_pilot_cand)
if not os.path.isdir(CARPETA):
    CARPETA = r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\reference_pilot"
SALIDA = os.path.join(AQUI, "relay_results_pilot")

F = 50.0
N_DATOS = 128                  # samples/cycle of the CSV files
DEC = 4                        # 6400 -> 1600 Hz
N_RELE = N_DATOS // DEC        # 32 samples/cycle
FC = 400.0                     # Butterworth cutoff
N_CONS = 8                     # consecutive samples required to declare zone entry
CICLOS_FALLA = 6
K_SEC = 0.24                   # CTR/VTR to plot in secondary ohm

# lines (primary ohm). Z0 = Z1 + (0.3264 + j0.8172) ohm/km (criterion of the line-length script)
ZL = {"2'-9": (0.96 + 31.18j, 33.6 + 112.9j),
      "4-9": (16.93 + 85.17j, 16.93 + 0.3264 * 189.41 + 1j * (85.17 + 0.8172 * 189.41)),
      "8-9": (4.50 + 38.09j, 4.50 + 0.3264 * 84.7 + 1j * (38.09 + 0.8172 * 84.7))}
RELES = {  # name: (voltage, current, protected line, longest adjacent line for Z3)
    "DR2'9": ("V2p", "Iw", "2'-9", "4-9"),
    "R4-9": ("V4", "I4_49", "4-9", "2'-9"),
    "R8-9": ("V8", "I8_89", "8-9", "4-9"),
}
R_ALCANCE_Z1 = 15.0 / K_SEC    # 62.5 ohm prim (15 ohm sec in Bera Fig. 3)
R_ALCANCE_Z2 = 25.0 / K_SEC    # 104.16 ohm prim (25 ohm sec in Bera Fig. 3)
R_ALCANCE = R_ALCANCE_Z2       # backward compatibility
# Quadrilateral shape (Ber23 says "quadrilateral" and Z1 = 80 %, without giving the geometry): the
# usual shape of numerical relays. 7-Oct: replaces the rectangle of 1-Oct (horizontal top, left
# side at R = 0, base at X = 0)
IZQ = 110.0                    # left side: straight line from the origin at 110 degrees
TECHO = -10.0                  # top (reactive reach) tilted -10 degrees: does not overreach with exported load
DIR_INF = -10.0                # base: directional line from the origin at -10 degrees (close resistive faults)
# right side (resistive reach): parallel to the line angle, crosses the R axis at the R_ALCANCE of each zone


XC_SERIE = 42.58              # series capacitor of Line 4-9 (at the Bus 9 end)
# R4-9: set Z1/Z2 on the COMPENSATED line (True) or on the uncompensated line (False, conventional
# setting). With True, R4-9 sees the fault at the middle of its own line (loc 7) only in Z2;
# with False it sees it in Z1 but its Z1 reaches beyond Bus 9 (overreach caused by the
# capacitor, a real effect of series compensation). Default: conventional.
COMPENSAR_R49 = False


def zonas(linea, adyacente):
    # Line 4-9 seen from Bus 4 includes the series capacitor: Z1/Z2 are set on the
    # COMPENSATED impedance (usual practice; otherwise Z1 overreaches beyond Bus 9)
    z1l = ZL[linea][0] - (1j * XC_SERIE if (linea == "4-9" and COMPENSAR_R49) else 0)
    ang = math.atan2(z1l.imag, z1l.real)
    xs = {1: 0.8 * abs(z1l) * math.sin(ang), 2: 1.2 * abs(z1l) * math.sin(ang),
          3: (abs(z1l) + 1.2 * abs(ZL[adyacente][0])) * math.sin(ang)}
    
    # Resistive reaches: Z1 = 15 ohm sec (62.5 prim), Z2 = 25 ohm sec (104.2 prim), Z3 = 145 prim
    r_z1 = R_ALCANCE_Z1 if linea == "2'-9" else max(R_ALCANCE_Z1, 1.5 * xs[1])
    r_z2 = R_ALCANCE_Z2 if linea == "2'-9" else max(R_ALCANCE_Z2, 1.5 * xs[2])
    r_z3 = r_z2 + 1.2 * (abs(ZL[adyacente][0]) * math.cos(ang))
    rs = {1: r_z1, 2: r_z2, 3: r_z3}
    
    out = {}
    tt, td = (math.tan(math.radians(a)) for a in (TECHO, DIR_INF))
    ci, si = math.cos(math.radians(IZQ)), math.sin(math.radians(IZQ))
    ca, sa = math.cos(ang), math.sin(ang)
    for k, xr in xs.items():
        ri = rs[k]
        rr = xr * ca / sa                # setting point on the line angle: (rr, xr)
        # top: X = xr + tan(TECHO) (R - rr) (passes through the setting point) ; left side:
        # t (cos IZQ, sin IZQ) ; right side: (ri + u cos ang, u sin ang) ; base: R tan(DIR_INF)
        t = (xr - tt * rr) / (si - tt * ci)
        p_izq = (t * ci, t * si)
        u_top = (xr + tt * (ri - rr)) / (sa - tt * ca)
        u_bot = td * ri / (sa - td * ca)
        p_der_arr = (ri + u_top * ca, u_top * sa)
        p_der_abj = (ri + u_bot * ca, u_bot * sa)
        # vertices in clockwise order (required by dentro()): origin, upper-left, upper-right, lower-right
        out[k] = np.array([(0.0, 0.0), p_izq, p_der_arr, p_der_abj])
    return out


def dentro(poly, z):
    """point(s) z (complex) inside the convex polygon"""
    r, x = np.real(z), np.imag(z)
    ok = np.ones_like(r, dtype=bool)
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        ok &= ((x1 - x0) * (x - y0) - (y1 - y0) * (r - x0)) <= 1e-9
    return ok


# ---------------------------------------------------------------- filter
try:
    from scipy.signal import butter, lfilter
    _b, _a = butter(5, FC / (N_DATOS * F / 2.0))
    def filtrar(x):
        return lfilter(_b, _a, x)
    FILTRO = "5th-order Butterworth %.0f Hz (scipy)" % FC
except Exception:
    _h = np.sinc(2 * FC / (N_DATOS * F) * (np.arange(33) - 16)) * np.hamming(33)
    _h /= _h.sum()
    def filtrar(x):
        return np.convolve(x, _h)[:len(x)]
    FILTRO = "FIR 33 coef. %.0f Hz (no scipy; delay ~ equal to the Butterworth)" % FC

A = np.exp(2j * np.pi / 3)
E = np.exp(-2j * np.pi * np.arange(N_RELE) / N_RELE)


def fasores(x):
    """phasor (RMS value) by a one-cycle DFT at every relay sample"""
    y = filtrar(x)[::DEC]
    out = np.full(len(y), np.nan + 0j)
    for k in range(N_RELE, len(y) + 1):
        out[k - 1] = np.sqrt(2) / N_RELE * np.dot(y[k - N_RELE:k], E)
    return out


def memoria(x, k_f):
    """pre-fault phasor of the same rotation point: x[k - m*N] with the window before the fault"""
    out = np.full(len(x), np.nan + 0j)
    for k in range(k_f, len(x)):
        m = (k - (k_f - 1)) // N_RELE + 1
        if k - m * N_RELE >= N_RELE - 1:
            out[k] = x[k - m * N_RELE]
    return out


def impedancias(D, pref_v, pref_i, linea, k_f):
    """apparent impedance of each loop and 'forward' flag (directional element with memory)"""
    V = {f: fasores(D["%s_%s" % (pref_v, f)].values) for f in "abc"}
    I = {f: fasores(D["%s_%s" % (pref_i, f)].values) for f in "abc"}
    z1, z0 = ZL[linea]
    ang = np.angle(z1)
    k0 = (z0 - z1) / (3 * z1)
    i0 = (I["a"] + I["b"] + I["c"]) / 3
    lazos = {"AG": (V["a"], I["a"] + 3 * k0 * i0), "BG": (V["b"], I["b"] + 3 * k0 * i0),
             "CG": (V["c"], I["c"] + 3 * k0 * i0), "AB": (V["a"] - V["b"], I["a"] - I["b"]),
             "BC": (V["b"] - V["c"], I["b"] - I["c"]), "CA": (V["c"] - V["a"], I["c"] - I["a"])}
    z, adelante = {}, {}
    with np.errstate(all="ignore"):
        for el, (v, i) in lazos.items():
            z[el] = v / i
            vm = memoria(v, k_f)
            adelante[el] = np.cos(np.angle(vm) - np.angle(i) - ang) > 0
    return z, adelante


LAZOS = {"ag": ["AG"], "bg": ["BG"], "cg": ["CG"], "ab": ["AB"], "bc": ["BC"], "ac": ["CA"],
         "abg": ["AB", "AG", "BG"], "bcg": ["BC", "BG", "CG"], "acg": ["CA", "AG", "CG"], "abcg": ["AB", "BC", "CA"]}


def primera_zona(z, adelante, polys, t_rel, ventana=(0.0, None)):
    """lowest zone with N_CONS consecutive samples inside (and forward) during the fault"""
    t0_, t1_ = ventana[0], (CICLOS_FALLA if ventana[1] is None else ventana[1])
    en_falla = (t_rel >= t0_) & (t_rel < t1_)
    mejor = (0, "", np.nan)
    for zona in (1, 2, 3):
        for el, zz in z.items():
            d = dentro(polys[zona], zz) & adelante[el] & en_falla & np.isfinite(zz)
            run = 0
            for i, v in enumerate(d):
                run = run + 1 if v else 0
                if run >= N_CONS:
                    t_ent = t_rel[i - N_CONS + 1] * 1000.0 / F
                    if mejor[0] == 0 or zona < mejor[0] or (zona == mejor[0] and t_ent < mejor[2]):
                        mejor = (zona, el, t_ent)
                    break
        if mejor[0] == zona:
            return mejor
    return mejor


def esperado(rele, loc):
    if rele == "DR2'9":
        return "nada" if loc in (1, 2, 3) else ("Z1" if loc in (4, 5) else "Z2/Z3")
    return "Z2/Z3"


def veredicto(rele, loc, zona):
    if rele != "DR2'9":
        return "sees Z%d" % zona if zona else "does not see"
    if loc in (1, 2, 3):
        return "OK" if zona == 0 else "REVERSE TRIP (Z%d)" % zona
    if loc in (4, 5):
        return "OK" if zona == 1 else ("UNDERREACH (Z%d)" % zona if zona else "DOES NOT SEE THE FAULT")
    return "OVERREACH Z1" if zona == 1 else ("OK" if zona else "does not see (external)")


# ---------------------------------------------------------------- principal
os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "relay_results_pilot.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


F_PILOT = labels.find(CARPETA, "pilot_index.csv", "indice_piloto.csv")
idx = pd.read_csv(F_PILOT)
id_col = "case_id" if "case_id" in idx.columns else ("id" if "id" in idx.columns else idx.columns[0])
idx = idx.drop_duplicates(id_col, keep="last")
P("PILOT R-X: %d cases in the index ; folder %s" % (len(idx), CARPETA))
P("filter: %s ; relay at %d samples/cycle ; zone entry after %d consecutive samples" % (FILTRO, N_RELE, N_CONS))
POLYS = {r: zonas(v[2], v[3]) for r, v in RELES.items()}
for r, p in POLYS.items():
    P("  %-6s X reach (prim. ohm): Z1 %.1f  Z2 %.1f  Z3 %.1f" % (r, p[1][1:3, 1].max(), p[2][1:3, 1].max(),
                                                                     p[3][1:3, 1].max()))
filas, trayectorias = [], {}
for n, r in idx.iterrows():
    csv_file = r.get("file", r.get("csv", ""))
    ruta = os.path.join(CARPETA, csv_file)
    if not os.path.isfile(ruta):
        continue
    D = pd.read_csv(ruta)
    t_col = labels.waveform_time_column(D)
    t_rel = D[t_col].values[::DEC]
    k_f = int(np.argmax(t_rel >= 0))
    cid = r.get("case_id", r.get("id"))
    loc = r.get("location", r.get("ubicacion"))
    ftype = r.get("fault_type", r.get("tipo"))
    k_val = r.get("inception_index", r.get("k"))
    for rele, (pv, pi, lin, ady) in RELES.items():
        z, adelante = impedancias(D, pv, pi, lin, k_f)
        propios = LAZOS[ftype]
        zona, el, t_ent = primera_zona({e: z[e] for e in propios}, adelante, POLYS[rele], t_rel)
        zc, elc, tc = primera_zona(z, adelante, POLYS[rele], t_rel)
        # after clearing (6 to 7.8 cycles): the marks of Fig. 3 of Ber23 (t = 11.115 to
        # 11.14 s with the fault from 11.0 to 11.1 s) fall in this interval
        zd, eld, td = primera_zona({e: z[e] for e in propios}, adelante, POLYS[rele], t_rel,
                                   (CICLOS_FALLA, t_rel[-1] + 1))
        filas.append({"case_id": cid, "location": loc, "fault_type": ftype, "inception_index": k_val, "relay": rele,
                      "zone": zona, "element": el, "t_entry_ms": round(t_ent, 1) if zona else "",
                      "zone_any_loop": zc, "loop_any": elc,
                      "zone_after_clearing": zd, "loop_after_clearing": eld,
                      "expected": esperado(rele, loc), "verdict": veredicto(rele, loc, zona)})
        if rele == "DR2'9" and (k_val == 0 or k_val == "0"):
            trayectorias[(loc, ftype)] = (t_rel, z)
    if (n + 1) % 50 == 0:
        print("  %d cases..." % (n + 1))
R = pd.DataFrame(filas)
for o_k, n_k in [("id", "case_id"), ("ubicacion", "location"), ("tipo", "fault_type"),
                 ("k", "inception_index"), ("rele", "relay"), ("zona", "zone"),
                 ("elemento", "element"), ("veredicto", "verdict")]:
    if n_k in R.columns and o_k not in R.columns:
        R[o_k] = R[n_k]
    elif o_k in R.columns and n_k not in R.columns:
        R[n_k] = R[o_k]
R.to_csv(os.path.join(SALIDA, "rx_piloto_resumen.csv"), index=False)
grupo = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F"}
R["grupo"] = R.tipo.map(grupo)
pd.set_option("display.width", 200)
for rele in RELES:
    S = R[R.rele == rele]
    P("")
    P("=" * 78)
    P("%s : zone reached (cases) by location" % rele)
    P(pd.crosstab(S.ubicacion, S.zona.map(lambda z: "Z%d" % z if z else "nada")).to_string())
    if rele == "DR2'9":
        P("")
        P("verdict by location and fault group (cases):")
        P(pd.crosstab([S.ubicacion, S.grupo], S.veredicto).to_string())
S = R[R.rele == "DR2'9"]
P("")
P("DR2'9 AFTER CLEARING (6 to 7.8 cycles; what Fig. 3 of Ber23 marks): zone by location")
P(pd.crosstab(S.ubicacion, S.zona_tras_despeje.map(lambda z: "Z%d" % z if z else "nada")).to_string())
P("")
P("Summary DR2'9: " + ", ".join("%s %d" % (k, v) for k, v in R[R.rele == "DR2'9"].veredicto.value_counts().items()))

# ---------------------------------------------------------------- figures
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def dibujar(ax, t_rel, z, elementos, titulo):
        for k, c in ((1, "#b22222"), (2, "#1f4e9c")):
            p = POLYS["DR2'9"][k] * K_SEC
            ax.fill(p[:, 0], p[:, 1], fill=False, ec="k", lw=1)
            ax.text(p[:, 0].mean(), p[:, 1].mean() * (0.6 if k == 1 else 1.25), "ZONE %d" % k, color=c,
                    ha="center", fontsize=9, weight="bold")
        m = (t_rel >= 0) & (t_rel <= CICLOS_FALLA + 1.5)
        for el, col in zip(elementos, ("r", "b")):
            zz = z[el][m] * K_SEC
            ax.plot(zz.real, zz.imag, col + "-", lw=1, label="element %s" % el)
            ax.plot(zz.real[0], zz.imag[0], col + "o", ms=3)
            tt = t_rel[m]
            for tm, mk in ((CICLOS_FALLA, "s"), (7.2, "^")):     # clearing ; 7.2 cycles = 11.12 s in Bera
                j = int(np.argmin(abs(tt - tm)))
                ax.plot(zz.real[j], zz.imag[j], col + mk, ms=6, mfc="none")
        ax.axhline(0, color="0.6", lw=0.5)
        ax.axvline(0, color="0.6", lw=0.5)
        ax.set_xlim(-10, 35)
        ax.set_ylim(-10, 15)
        ax.set_xlabel("R (ohm sec.)")
        ax.set_ylabel("X (ohm sec.)")
        ax.set_title(titulo, fontsize=9)
        ax.legend(fontsize=7, loc="upper right", title="o fault  [] clearing  ^ 7.2 cycles", title_fontsize=6)

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, tipo in zip(axs, ("ag", "abcg")):
        if (7, tipo) in trayectorias:
            t_rel, z = trayectorias[(7, tipo)]
            dibujar(ax, t_rel, z, ("AG", "BC"), "Fault %s, 11 m/s, loc 7, YD, k = 0 (model)" % tipo)
    fig.suptitle("DR2'9 at CTw: AG and BC trajectories (compare with Ber23 Fig. 3 c and d)", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(SALIDA, "fig_rx_loc7.png"), dpi=130)
    plt.close(fig)
    for loc in range(1, 9):
        if (loc, "ag") not in trayectorias and (loc, "abcg") not in trayectorias:
            continue
        fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))
        for ax, tipo in zip(axs, ("ag", "abcg")):
            if (loc, tipo) in trayectorias:
                t_rel, z = trayectorias[(loc, tipo)]
                dibujar(ax, t_rel, z, ("AG", "BC"), "Fault %s, 11 m/s, loc %d, k = 0" % (tipo, loc))
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_rx_loc%d.png" % loc), dpi=110)
        plt.close(fig)
    P("figures: fig_rx_loc7.png (as Ber23 Fig. 3) and fig_rx_loc1..8.png")
except Exception as exc:
    P("no figures (%s)" % exc)
P("Done: %s" % SALIDA)
_f.close()

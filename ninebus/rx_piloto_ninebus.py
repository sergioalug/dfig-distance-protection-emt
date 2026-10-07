# -*- coding: utf-8 -*-
"""
rx_piloto_ninebus.py      (python normal: numpy, pandas, matplotlib; scipy si esta)

Trayectorias R-X y zonas de los reles de distancia para los 400 casos del
piloto (generar_piloto_ninebus.py). NO usa PowerFactory: lee los CSV de
piloto_ninebus\\ y deja resultados en rx_piloto\\. Todo queda en tu PC.

RELES
-----
  DR2'9 : en Bus 2' mirando hacia Bus 9 (V2p, Iw)  -> el rele de Bera (CTw)
  R4-9  : en Bus 4 mirando hacia Bus 9 por Line 4-9 (V4, I4_49): respaldo
  R8-9  : en Bus 8 mirando hacia Bus 9 por Line 8-9 (V8, I8_89): respaldo
  Elementos: AG, BG, CG (con compensacion k0 de su linea) y AB, BC, CA.

PROCESAMIENTO (como Ber23, pasado a 50 Hz)
------------------------------------------
  Butterworth pasa-bajos de 5.o orden a 400 Hz (Bera: 480 Hz a 60 Hz) y
  muestreo del rele a 1600 Hz = 32 muestras/ciclo (Bera: 1920 Hz); fasor por
  DFT de un ciclo completo, recalculado en cada muestra. Si no hay scipy se
  usa un FIR equivalente (se avisa).

ZONAS (cuadrilateros; ohm PRIMARIOS; ajustables abajo)
------------------------------------------------------
  Z1 = 80 % de la linea protegida (Ber23: Z1 80 % de 2'-9). Z2 = 120 %.
  R4-9: COMPENSAR_R49 elige ajustar sobre la linea con o sin el capacitor serie.
  Z3 = linea + 120 % de la linea adyacente mas larga (sin compensacion serie).
  Forma tomada de la Fig. 3 de Ber23: techo inclinado -10 grados, limite
  inferior direccional a -10 grados, lado izquierdo a 110 grados, alcance
  resistivo ~ 104 ohm primarios (25 ohm secundarios con CTR/VTR ~ 0,24, que es
  lo que hace coincidir el Z1 de la figura -X ~ 6 ohm- con 80 % de 31,2 ohm).
  Las figuras se dibujan en ohm SECUNDARIOS (x K_SEC) para compararlas con Bera.

DIRECCION
---------
  Cada elemento esta supervisado por un direccional con tension de MEMORIA
  (el fasor de prefalla del mismo lazo, tomado un numero entero de ciclos
  antes): hacia adelante si el angulo V_mem - I_lazo esta a menos de 90 grados
  del angulo de la linea. Asi una falla en la barra del rele (V ~ 0) no se
  confunde con una falla adelante.

DECISION
--------
  Se evaluan los LAZOS DE LA FALLA (ag -> AG ; bc -> BC ; abg -> AB, AG, BG ;
  abcg -> AB, BC, CA), como en la Fig. 3 de Bera; ademas se informa la zona que
  alcanza CUALQUIER lazo (columna zona_cualquier_lazo: sin selector de fases,
  los lazos sanos pueden entrar en Z3 en fallas inversas).
  Un elemento "entra" en una zona si queda dentro N_CONS muestras seguidas
  (8 = 1/4 de ciclo) entre la falla y su despeje (6 ciclos). Se informa la
  zona mas baja alcanzada por cualquier elemento, cual y cuando.
  Esperado para DR2'9: loc 4 y 5 (en la linea) -> Z1 ; loc 6, 7, 8 (mas alla
  de Bus 9) -> Z2 o Z3, nunca Z1 ; loc 1, 2, 3 (detras del rele) -> nada.
  Z1 en loc 6-8 = SOBREALCANCE (lo que muestra Ber23 en su Fig. 3).

SALIDAS (carpeta rx_piloto junto al script)
  rx_piloto_resumen.csv : por caso y rele: zona, elemento, t de entrada, veredicto
  rx_piloto.txt         : tablas por ubicacion y tipo de falla
  fig_rx_loc7.png       : como la Fig. 3 de Ber23 (loc 7, 11 m/s, YD, k = 0)
  fig_rx_<ubicacion>.png: AG y BC de DR2'9 para 1F-T y 3F en cada ubicacion

COMO SE EJECUTA
  python rx_piloto_ninebus.py      (desde la carpeta Python\\3.9 de PowerFactory,
  donde esta piloto_ninebus\\, o cambia CARPETA abajo)
"""
import os, io, sys, math
import numpy as np
import pandas as pd

CARPETA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "piloto_ninebus")
if not os.path.isdir(CARPETA):
    CARPETA = r"D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\piloto_ninebus"
SALIDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rx_piloto")

F = 50.0
N_DATOS = 128                  # muestras/ciclo de los CSV
DEC = 4                        # 6400 -> 1600 Hz
N_RELE = N_DATOS // DEC        # 32 muestras/ciclo
FC = 400.0                     # corte del Butterworth
N_CONS = 8                     # muestras seguidas para dar por entrada en zona
CICLOS_FALLA = 6
K_SEC = 0.24                   # CTR/VTR para dibujar en ohm secundarios

# lineas (ohm primarios). Z0 = Z1 + (0,3264 + j0,8172) ohm/km (criterio del script 2)
ZL = {"2'-9": (0.96 + 31.18j, 33.6 + 112.9j),
      "4-9": (16.93 + 85.17j, 16.93 + 0.3264 * 189.41 + 1j * (85.17 + 0.8172 * 189.41)),
      "8-9": (4.50 + 38.09j, 4.50 + 0.3264 * 84.7 + 1j * (38.09 + 0.8172 * 84.7))}
RELES = {  # nombre: (tension, corriente, linea protegida, linea adyacente mas larga para Z3)
    "DR2'9": ("V2p", "Iw", "2'-9", "4-9"),
    "R4-9": ("V4", "I4_49", "4-9", "2'-9"),
    "R8-9": ("V8", "I8_89", "8-9", "4-9"),
}
R_ALCANCE_Z1 = 15.0 / K_SEC    # 62.5 ohm prim (15 ohm sec en Bera Fig. 3)
R_ALCANCE_Z2 = 25.0 / K_SEC    # 104.16 ohm prim (25 ohm sec en Bera Fig. 3)
R_ALCANCE = R_ALCANCE_Z2       # compatibilidad hacia atras
# Forma del cuadrilatero (Ber23 dice "quadrilateral" y Z1 = 80 %, sin dar la geometria): forma
# usual de los reles numericos. 7-oct: reemplaza el rectangulo del 1-oct (techo horizontal, lado
# izquierdo en R = 0, base en X = 0)
IZQ = 110.0                    # lado izquierdo: recta desde el origen a 110 grados
TECHO = -10.0                  # techo (alcance reactivo) inclinado -10 grados: no sobrealcanza con carga exportada
DIR_INF = -10.0                # base: direccional desde el origen a -10 grados (fallas resistivas cercanas)
# lado derecho (alcance resistivo): paralelo al angulo de la linea, corta el eje R en R_ALCANCE de cada zona


XC_SERIE = 42.58              # capacitor serie de Line 4-9 (en el extremo de Bus 9)
# R4-9: ajustar Z1/Z2 sobre la linea COMPENSADA (True) o sin compensar (False, ajuste
# convencional). Con True, R4-9 ve la falla a mitad de su propia linea (loc 7) solo en Z2;
# con False la ve en Z1 pero su Z1 alcanza mas alla de Bus 9 (sobrealcance por el
# capacitor, efecto real de la compensacion serie). Por defecto: convencional.
COMPENSAR_R49 = False


def zonas(linea, adyacente):
    # Line 4-9 vista desde Bus 4 incluye el capacitor serie: Z1/Z2 se ajustan sobre la
    # impedancia COMPENSADA (practica usual; si no, Z1 sobrealcanza mas alla de Bus 9)
    z1l = ZL[linea][0] - (1j * XC_SERIE if (linea == "4-9" and COMPENSAR_R49) else 0)
    ang = math.atan2(z1l.imag, z1l.real)
    xs = {1: 0.8 * abs(z1l) * math.sin(ang), 2: 1.2 * abs(z1l) * math.sin(ang),
          3: (abs(z1l) + 1.2 * abs(ZL[adyacente][0])) * math.sin(ang)}
    
    # Alcances resistivos: Z1 = 15 ohm sec (62.5 prim), Z2 = 25 ohm sec (104.2 prim), Z3 = 145 prim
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
        rr = xr * ca / sa                # punto de ajuste sobre el angulo de la linea: (rr, xr)
        # techo: X = xr + tan(TECHO) (R - rr) (pasa por el punto de ajuste) ; lado izquierdo:
        # t (cos IZQ, sin IZQ) ; lado derecho: (ri + u cos ang, u sin ang) ; base: R tan(DIR_INF)
        t = (xr - tt * rr) / (si - tt * ci)
        p_izq = (t * ci, t * si)
        u_top = (xr + tt * (ri - rr)) / (sa - tt * ca)
        u_bot = td * ri / (sa - td * ca)
        p_der_arr = (ri + u_top * ca, u_top * sa)
        p_der_abj = (ri + u_bot * ca, u_bot * sa)
        # vertices en sentido horario (dentro() lo requiere): origen, izq-arriba, der-arriba, der-abajo
        out[k] = np.array([(0.0, 0.0), p_izq, p_der_arr, p_der_abj])
    return out


def dentro(poly, z):
    """punto(s) z (complejos) dentro del poligono convexo"""
    r, x = np.real(z), np.imag(z)
    ok = np.ones_like(r, dtype=bool)
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        ok &= ((x1 - x0) * (x - y0) - (y1 - y0) * (r - x0)) <= 1e-9
    return ok


# ---------------------------------------------------------------- filtro
try:
    from scipy.signal import butter, lfilter
    _b, _a = butter(5, FC / (N_DATOS * F / 2.0))
    def filtrar(x):
        return lfilter(_b, _a, x)
    FILTRO = "Butterworth 5.o orden %.0f Hz (scipy)" % FC
except Exception:
    _h = np.sinc(2 * FC / (N_DATOS * F) * (np.arange(33) - 16)) * np.hamming(33)
    _h /= _h.sum()
    def filtrar(x):
        return np.convolve(x, _h)[:len(x)]
    FILTRO = "FIR 33 coef. %.0f Hz (sin scipy; retardo ~ igual al Butterworth)" % FC

A = np.exp(2j * np.pi / 3)
E = np.exp(-2j * np.pi * np.arange(N_RELE) / N_RELE)


def fasores(x):
    """fasor (valor eficaz) por DFT de un ciclo en cada muestra del rele"""
    y = filtrar(x)[::DEC]
    out = np.full(len(y), np.nan + 0j)
    for k in range(N_RELE, len(y) + 1):
        out[k - 1] = np.sqrt(2) / N_RELE * np.dot(y[k - N_RELE:k], E)
    return out


def memoria(x, k_f):
    """fasor de prefalla del mismo punto de rotacion: x[k - m*N] con la ventana antes de la falla"""
    out = np.full(len(x), np.nan + 0j)
    for k in range(k_f, len(x)):
        m = (k - (k_f - 1)) // N_RELE + 1
        if k - m * N_RELE >= N_RELE - 1:
            out[k] = x[k - m * N_RELE]
    return out


def impedancias(D, pref_v, pref_i, linea, k_f):
    """impedancia aparente de cada lazo y bandera 'hacia adelante' (direccional con memoria)"""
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
    """zona mas baja con N_CONS muestras seguidas dentro (y hacia adelante) durante la falla"""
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
        return "ve Z%d" % zona if zona else "no ve"
    if loc in (1, 2, 3):
        return "OK" if zona == 0 else "DISPARO INVERSO (Z%d)" % zona
    if loc in (4, 5):
        return "OK" if zona == 1 else ("SUBALCANCE (Z%d)" % zona if zona else "NO VE LA FALLA")
    return "SOBREALCANCE Z1" if zona == 1 else ("OK" if zona else "no ve (externa)")


# ---------------------------------------------------------------- principal
os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "rx_piloto.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


idx = pd.read_csv(os.path.join(CARPETA, "indice_piloto.csv")).drop_duplicates("id", keep="last")
P("R-X DEL PILOTO: %d casos en el indice ; carpeta %s" % (len(idx), CARPETA))
P("filtro: %s ; rele a %d muestras/ciclo ; entrada en zona con %d muestras seguidas" % (FILTRO, N_RELE, N_CONS))
POLYS = {r: zonas(v[2], v[3]) for r, v in RELES.items()}
for r, p in POLYS.items():
    P("  %-6s X de alcance (ohm prim.): Z1 %.1f  Z2 %.1f  Z3 %.1f" % (r, p[1][1:3, 1].max(), p[2][1:3, 1].max(),
                                                                     p[3][1:3, 1].max()))
filas, trayectorias = [], {}
for n, r in idx.iterrows():
    ruta = os.path.join(CARPETA, r["csv"])
    if not os.path.isfile(ruta):
        continue
    D = pd.read_csv(ruta)
    t_rel = D["t_ciclos"].values[::DEC]
    k_f = int(np.argmax(t_rel >= 0))
    for rele, (pv, pi, lin, ady) in RELES.items():
        z, adelante = impedancias(D, pv, pi, lin, k_f)
        propios = LAZOS[r["tipo"]]
        zona, el, t_ent = primera_zona({e: z[e] for e in propios}, adelante, POLYS[rele], t_rel)
        zc, elc, tc = primera_zona(z, adelante, POLYS[rele], t_rel)
        # tras el despeje (6 a 7,8 ciclos): las marcas de la Fig. 3 de Ber23 (t = 11,115 a
        # 11,14 s con falla de 11,0 a 11,1 s) caen en este tramo
        zd, eld, td = primera_zona({e: z[e] for e in propios}, adelante, POLYS[rele], t_rel,
                                   (CICLOS_FALLA, t_rel[-1] + 1))
        filas.append({"id": r["id"], "ubicacion": r["ubicacion"], "tipo": r["tipo"], "k": r["k"], "rele": rele,
                      "zona": zona, "elemento": el, "t_entrada_ms": round(t_ent, 1) if zona else "",
                      "zona_cualquier_lazo": zc, "lazo_cualquiera": elc,
                      "zona_tras_despeje": zd, "lazo_tras_despeje": eld,
                      "esperado": esperado(rele, r["ubicacion"]), "veredicto": veredicto(rele, r["ubicacion"], zona)})
        if rele == "DR2'9" and r["k"] == 0:
            trayectorias[(r["ubicacion"], r["tipo"])] = (t_rel, z)
    if (n + 1) % 50 == 0:
        print("  %d casos..." % (n + 1))
R = pd.DataFrame(filas)
R.to_csv(os.path.join(SALIDA, "rx_piloto_resumen.csv"), index=False)
grupo = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F"}
R["grupo"] = R.tipo.map(grupo)
pd.set_option("display.width", 200)
for rele in RELES:
    S = R[R.rele == rele]
    P("")
    P("=" * 78)
    P("%s : zona alcanzada (casos) por ubicacion" % rele)
    P(pd.crosstab(S.ubicacion, S.zona.map(lambda z: "Z%d" % z if z else "nada")).to_string())
    if rele == "DR2'9":
        P("")
        P("veredicto por ubicacion y grupo de falla (casos):")
        P(pd.crosstab([S.ubicacion, S.grupo], S.veredicto).to_string())
S = R[R.rele == "DR2'9"]
P("")
P("DR2'9 TRAS EL DESPEJE (6 a 7,8 ciclos; lo que marca la Fig. 3 de Ber23): zona por ubicacion")
P(pd.crosstab(S.ubicacion, S.zona_tras_despeje.map(lambda z: "Z%d" % z if z else "nada")).to_string())
P("")
P("Resumen DR2'9: " + ", ".join("%s %d" % (k, v) for k, v in R[R.rele == "DR2'9"].veredicto.value_counts().items()))

# ---------------------------------------------------------------- figuras
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def dibujar(ax, t_rel, z, elementos, titulo):
        for k, c in ((1, "#b22222"), (2, "#1f4e9c")):
            p = POLYS["DR2'9"][k] * K_SEC
            ax.fill(p[:, 0], p[:, 1], fill=False, ec="k", lw=1)
            ax.text(p[:, 0].mean(), p[:, 1].mean() * (0.6 if k == 1 else 1.25), "ZONA %d" % k, color=c,
                    ha="center", fontsize=9, weight="bold")
        m = (t_rel >= 0) & (t_rel <= CICLOS_FALLA + 1.5)
        for el, col in zip(elementos, ("r", "b")):
            zz = z[el][m] * K_SEC
            ax.plot(zz.real, zz.imag, col + "-", lw=1, label="elemento %s" % el)
            ax.plot(zz.real[0], zz.imag[0], col + "o", ms=3)
            tt = t_rel[m]
            for tm, mk in ((CICLOS_FALLA, "s"), (7.2, "^")):     # despeje ; 7,2 ciclos = 11,12 s de Bera
                j = int(np.argmin(abs(tt - tm)))
                ax.plot(zz.real[j], zz.imag[j], col + mk, ms=6, mfc="none")
        ax.axhline(0, color="0.6", lw=0.5)
        ax.axvline(0, color="0.6", lw=0.5)
        ax.set_xlim(-10, 35)
        ax.set_ylim(-10, 15)
        ax.set_xlabel("R (ohm sec.)")
        ax.set_ylabel("X (ohm sec.)")
        ax.set_title(titulo, fontsize=9)
        ax.legend(fontsize=7, loc="upper right", title="o falla  [] despeje  ^ 7,2 ciclos", title_fontsize=6)

    fig, axs = plt.subplots(1, 2, figsize=(11, 4.5))
    for ax, tipo in zip(axs, ("ag", "abcg")):
        if (7, tipo) in trayectorias:
            t_rel, z = trayectorias[(7, tipo)]
            dibujar(ax, t_rel, z, ("AG", "BC"), "Falla %s, 11 m/s, loc 7, YD, k = 0 (modelo)" % tipo)
    fig.suptitle("DR2'9 en CTw: trayectorias AG y BC (comparar con Ber23 Fig. 3 c y d)", fontsize=10)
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
                dibujar(ax, t_rel, z, ("AG", "BC"), "Falla %s, 11 m/s, loc %d, k = 0" % (tipo, loc))
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_rx_loc%d.png" % loc), dpi=110)
        plt.close(fig)
    P("figuras: fig_rx_loc7.png (tipo Ber23 Fig. 3) y fig_rx_loc1..8.png")
except Exception as exc:
    P("sin figuras (%s)" % exc)
P("Listo: %s" % SALIDA)
_f.close()

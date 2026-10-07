# -*- coding: utf-8 -*-
"""
analizar_matriz_z3_ninebus.py      (python normal: numpy, pandas ; scipy y matplotlib si estan)

Evalua la matriz de generar_matriz_z3_ninebus.py con reles de distancia CONVENCIONALES en los
dos extremos de las 7 lineas (14 reles), con temporizadores de zona y bloqueo por oscilacion
de potencia (PSB). NO usa PowerFactory: lee los CSV.gz y deja todo en rx_matriz_z3\\.

RELES (mismo procesamiento que rx_piloto_ninebus.py, del que importa zonas y lazos)
  DR2'9 (el de Ber23), R9-2' | R4-9, R9C-4 | R8-9, R9-8 | R4-5, R5-4 | R5-6, R6-5 | R6-7, R7-6 |
  R7-8, R8-7. "Rx-y" = rele en la barra x mirando hacia y. Butterworth 5.o 400 Hz, 32 muestras/
  ciclo, DFT de un ciclo, lazos AG/BG/CG (k0 de su linea) y AB/BC/CA.
  Zonas cuadrilaterales de rx_piloto: Z1 80 %, Z2 120 %, Z3 = linea + 120 % de la adyacente MAS
  LARGA en la barra remota (regla de rx_piloto aplicada a todos; ojo: rx_piloto usaba 2'-9 para
  R4-9 y la mas larga es 8-9 -> la X de Z3 de R4-9 pasa de 130 a 139 ohm).
  Temporizadores: Z1 instantanea, Z2 0,3 s (tipico), Z3 1,0 s (Ven21b; Puj25 0,8-1,2 s).
  PSB: dos cuadrilateros concentricos alrededor de Z3 (interno 1,1 x Z3, Bah23; externo 1,3 x el
  interno, como en el 39 barras); si la impedancia de secuencia positiva tarda >= 3 ciclos (60 ms,
  Had19c, Jal23) en pasar del externo al interno -> oscilacion -> bloquea Z1, Z2 y Z3 mientras
  siga dentro del externo. Sin desbloqueo por I0/I2 (PSB basico de la literatura).

VENTANAS (que lazos y que direccional se usan en cada tramo del caso)
  falla / falla_ini : lazos de la falla, direccional con tension de memoria de prefalla
  osc / estres / post : los 6 lazos, sin memoria (el cuadrilatero ya es direccional)
  Los temporizadores corren sobre el registro completo (una Z3 que arranca en la falla y sigue
  despues cuenta seguido).

QUE SE INFORMA
  A. VERIFICACION DE FASES de cada falla: fases falladas medidas (suma de las corrientes de los
     dos extremos de la linea fallada = corriente de falla; en fallas en barra, caida de tension de fase
     o colapso de la tension compuesta)
     contra la etiqueta (bc, acg, ...). abcg = abc (sin I0).
  B. SEGURIDAD (sin falla: oscilacion, estres, contingencia, maniobra, y despues del despeje):
     disparos por zona sin y con PSB, por familia y variante ; oscilaciones inestables aparte.
  C. FALLAS: zona alcanzada contra la zona GEOMETRICA (impedancia del camino hacia adelante, sin
     infeed ni Rf) -> OK / subalcance / sobrealcance / no ve, por rele y variante.
  D. ZONA 3 DE RESPALDO (F2 y F7, falla sostenida 1,2 s): disparo en Z3 cuando la falla esta solo
     en la Z3 geometrica del rele, DFIG vs SYNC_EQ vs SIN_PARQUE (efecto del infeed del parque).
  E. PSB: deteccion en las oscilaciones (F3) y fallas durante oscilacion (F4) bloqueadas.
  F. IMPREDECIBILIDAD de las trayectorias (6-oct): giro de la impedancia, largo relativo de la trayectoria,
     trayectorias que entran y salen de zona, dispersion entre vientos para la misma falla (DFIG vs SYNC_EQ) y
     velocidad de la oscilacion dentro del blinder del PSB. Columnas nuevas en ventanas.csv (correr con "todo").

SALIDAS (rx_matriz_z3\\ junto al script ; con "prueba": rx_matriz_z3\\_prueba\\)
  disparos.csv (caso x rele) ; ventanas.csv (caso x rele x ventana) ; fases.csv ;
  analizar_matriz_z3_ninebus.txt ; fig_osc_<id>.png (trayectorias de las oscilaciones)
  INCREMENTAL: un caso ya evaluado (mismo archivo y misma fecha) no se recalcula; "todo" rehace.

COMO SE EJECUTA
  python analizar_matriz_z3_ninebus.py            (matriz principal; se puede correr mientras
                                                   la matriz se genera: evalua lo que haya)
  python analizar_matriz_z3_ninebus.py prueba     (carpeta _prueba)
  python analizar_matriz_z3_ninebus.py todo       (rehace todo)
"""
import os, io, sys, math, time, heapq, re
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
ARGS = [a.lower() for a in sys.argv[1:]]
PRUEBA = "prueba" in ARGS
CARP = os.path.join(AQUI, "matriz_z3_ninebus", "_prueba" if PRUEBA else "")
SAL = os.path.join(AQUI, "rx_matriz_z3", "_prueba" if PRUEBA else "")
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")

# ----------------------------------------------------------------------------- ajustes
T_ZONA = {1: 0.0, 2: 0.3, 3: 1.0}          # s
PSB_INT, PSB_EXT = 1.1, 1.3                # interno = 1,1 x Z3 (Bah23) ; externo = 1,3 x interno
PSB_DT_CICLOS = 3.0                        # Had19c, Jal23
PSB_BLOQUEA = (1, 2, 3)
I_MIN_KA = 0.02                            # supervision de corriente (linea abierta -> no mide)
GUARDA_CICLOS = 1.5                        # tras cada despeje: la DFT de 1 ciclo (+ filtro) todavia contiene la
                                           # falla; esas muestras no se evaluan (1.a corrida: falsos Z1 "post")
SIN_REL_SIN_PARQUE = ["DR2'9"]             # sin parque, el rele de Bera queda sin fuente detras (no se evalua)
RELES_INTERES = ["DR2'9", "R9-2'", "R4-9", "R9C-4", "R8-9", "R9-8"]
FIG_IDS = ["F3_L45_50_c15_AL", "F3_L45_50_c09_AL", "F3_L45_50_c03_QF"]
# =============================================================================

if not os.path.isfile(FUENTE_RX):
    raise SystemExit("no encontre rx_piloto_ninebus.py junto a este script (de ahi salen zonas y lazos)")
_codigo = io.open(FUENTE_RX, encoding="utf-8").read()
_MARCA = "# ---------------------------------------------------------------- principal"
if _MARCA not in _codigo:
    raise SystemExit("no encontre la seccion de definiciones en rx_piloto_ninebus.py")
exec(compile(_codigo.split(_MARCA)[0], FUENTE_RX, "exec"))
# de ahi: F, N_RELE (32), N_CONS (8), ZL, R_ALCANCE, XC_SERIE, COMPENSAR_R49, zonas(), dentro(), LAZOS, A

# --- lineas que faltan en rx_piloto: WSCC 9 barras (Anderson) x 529 ohm (230 kV, 100 MVA), las mismas
#     que dan exactamente las de 4-9 y 8-9 de rx_piloto ; longitudes del ajuste de Z0 (x1 = 0,4497 ohm/km)
DZ0 = 0.3264 + 0.8172j                      # (Z0 - Z1) por km de la linea 2'-9 de Ber23
for _k, _z1, _km in (("4-5", 5.29 + 44.965j, 100.0), ("5-6", 8.993 + 48.668j, 108.22),
                     ("6-7", 20.631 + 89.93j, 199.98), ("7-8", 6.2951 + 53.3232j, 118.57)):
    ZL[_k] = (_z1, _z1 + DZ0 * _km)
Z_TWF = 1j * 0.03 * 230.0 ** 2 / 250.0      # T WF calibrado: uk 3 % en 250 MVA (vista desde 230 kV)
Z_CABLE = 0.19 + 0.24j
ZL["TWF"] = (Z_TWF, Z_TWF)

# linea: (barra a, barra b, V en a, V en b, I en a, I en b)  (corrientes medidas hacia la linea)
TOPO = {"2'-9": ("2'", "9", "V2p", "V9", "Iw", "Ig"),
        "4-9": ("4", "9C", "V4", "V9C", "I4_49", "I9C_49"),
        "8-9": ("8", "9", "V8", "V9", "I8_89", "I9_89"),
        "4-5": ("4", "5", "V4", "V5", "I45_4", "I45_5"),
        "5-6": ("5", "6", "V5", "V6", "I56_5", "I56_6"),
        "6-7": ("6", "7", "V6", "V7", "I67_6", "I67_7"),
        "7-8": ("7", "8", "V7", "V8", "I78_7", "I78_8")}
UNIDA = {"9C": "9", "9": "9"}                # 9 y 9C: misma barra para la regla de la adyacente


def lineas_en(barra):
    b = UNIDA.get(barra, barra)
    return [k for k, v in TOPO.items() if UNIDA.get(v[0], v[0]) == b or UNIDA.get(v[1], v[1]) == b]


RELES2 = {}                                  # nombre: (V, I, linea, adyacente, barra rele, barra remota)
for _ln, (_a, _b, _va, _vb, _ia, _ib) in TOPO.items():
    for (_x, _y, _v, _i) in ((_a, _b, _va, _ia), (_b, _a, _vb, _ib)):
        _ady = [l for l in lineas_en(_y) if l != _ln] or (["TWF"] if _y == "2'" else [])
        _ady = max(_ady, key=lambda l: abs(ZL[l][0]))
        _nom = "DR2'9" if (_ln == "2'-9" and _x == "2'") else ("R4-9" if (_ln == "4-9" and _x == "4") else "R%s-%s" % (_x, _y))
        RELES2[_nom] = (_v, _i, _ln, _ady, _x, _y)
POLY = {r: zonas(v[2], v[3]) for r, v in RELES2.items()}
POLY_INT = {r: p[3] * PSB_INT for r, p in POLY.items()}
POLY_EXT = {r: p[3] * PSB_INT * PSB_EXT for r, p in POLY.items()}

# --- grafo para la zona GEOMETRICA (impedancia del camino hacia adelante, sin infeed ni Rf)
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
    """falla = ("bus", barra) o ("lin", linea, fraccion desde la barra a de TOPO). None = detras/inalcanzable"""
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
        return np.nan          # detras del T WF Dyn11: los lazos del lado de 230 kV no son los de la falla
    z = z_camino(rele, falla)
    if z is None:
        return 0
    for k in (1, 2, 3):
        if dentro(POLY[rele][k], np.array([z]))[0]:
            return k
    return 0


def falla_de(linea_barra, pct, desde):
    """etiquetas del indice -> descriptor de falla para z_camino"""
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


# ----------------------------------------------------------------------------- procesamiento
_FILTROS = {}


def filtro(n_ciclo):
    if n_ciclo not in _FILTROS:
        try:
            from scipy.signal import butter, lfilter
            b, a = butter(5, FC / (n_ciclo * F / 2.0))
            _FILTROS[n_ciclo] = (lambda x, b=b, a=a: lfilter(b, a, x)), "Butterworth 5.o %.0f Hz" % FC
        except Exception:
            h = np.sinc(2 * FC / (n_ciclo * F) * (np.arange(33) - 16)) * np.hamming(33)
            h /= h.sum()
            _FILTROS[n_ciclo] = (lambda x, h=h: np.convolve(x, h)[:len(x)]), "FIR %.0f Hz (sin scipy)" % FC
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
    """lista de (inicio, fin exclusivo) de los tramos True"""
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
    """concentrico: devuelve (mascara de bloqueo, primer transito en ms o nan, detecto oscilacion)"""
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
        if np.isnan(transito) or tms > transito:          # el cruce mas lento del caso
            transito = tms
        if tr >= dt_muestras:
            blq[a + tr:b] = True
            detecta = True
    return blq, transito, detecta


def ventanas_de(r, t_fin):
    """[(nombre, t_ini ciclos, t_fin ciclos, lazos o None (= los 6), t memoria o None, falla)]"""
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
    """metricas de lo erratica que es la trayectoria (literatura: Ber23 Fig. 3, Yan25 giro de -180 a 180 grados,
    Raj24 impedancia variable, Bah23 oscilacion mas rapida). Ventanas de falla: ciclos 1 a 6 desde el inicio (el
    1.er ciclo es la transicion de la DFT y se excluye), lazos de la falla:
      giro_deg       suma de |delta angulo| de la impedancia (max sobre lazos)
      recorrido_rel  largo de la trayectoria / |Z| mediana (max sobre lazos)
      cambios_zona   veces que cambia la zona en que esta la impedancia (fuera/Z3/Z2/Z1; la mas baja de los lazos,
                     con el direccional de la ventana): 1 = entra y se queda ; >= 2 = entra y sale (erratica)
      zR_med, zX_med impedancia mediana del 1.er lazo de la falla entre los ciclos 2 y 5 (para la dispersion entre
                     vientos, que se calcula en el reporte)
    Ventanas de oscilacion: vel_osc_ohm_s = mediana de |dZ1/dt| mientras Z1 esta dentro del blinder externo del PSB
    (velocidad con que la oscilacion cruza la region de las zonas; Bah23)"""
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


def estabilidad_de(D):
    """maxima diferencia de angulo de rotor entre G1, G2 y G3 en todo el registro (c:firel, grados):
    > 180 = perdida de sincronismo (mismo criterio que generar_matriz para F3/F4/F8)"""
    cols = [c for c in ("G1_ang", "G2_ang", "G3_ang") if c in D.columns]
    if len(cols) < 2:
        return "", np.nan
    a = D[cols].values.astype(float)
    a = a[np.all(np.isfinite(a), axis=1)]
    if not len(a):
        return "", np.nan
    dmax = float(np.max(a.max(axis=1) - a.min(axis=1)))
    return ("inestable" if dmax > 180.0 else "estable"), round(dmax, 1)


# ----------------------------------------------------------------------------- verificacion de fases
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
        # suma de las corrientes de los dos extremos = corriente de falla ; tierra si 3I0 >= 10 % (con Z0 alta,
        # p. ej. 2'-9 junto al lado en triangulo del T WF, la 2F-T casi no lleva corriente a tierra)
        dX = {f: X[f][k1] - X[f][k0] for f in "abc"}
        mx = max(abs(v) for v in dX.values())
        if not np.isfinite(mx) or mx <= 0:
            return None, "sin senal"
        fs = "".join(f for f in "abc" if abs(dX[f]) >= 0.4 * mx)
        tierra = abs(dX["a"] + dX["b"] + dX["c"]) >= 0.1 * mx
    else:
        # falla en barra: fases con |V| < 0,6 de su prefalla ; tierra si |V0| >= 10 % de |V1| de prefalla
        # (la 1.a version usaba la variacion del fasor y marcaba fases sanas que solo cambian de angulo)
        v1p = abs(X["a"][k0] + A * X["b"][k0] + A * A * X["c"][k0]) / 3
        if not np.isfinite(v1p) or v1p <= 0:
            return None, "sin senal"
        fs = set(f for f in "abc" if abs(X[f][k1]) < 0.6 * abs(X[f][k0]))
        for f, g in (("a", "b"), ("b", "c"), ("c", "a")):        # falla entre fases: la tension compuesta colapsa
            if abs(X[f][k1] - X[g][k1]) < 0.4 * abs(X[f][k0] - X[g][k0]):   # aunque |V| de una fase quede > 0,6
                fs |= {f, g}
        fs = "".join(f for f in "abc" if f in fs)
        tierra = abs(X["a"][k1] + X["b"][k1] + X["c"][k1]) / 3 >= 0.1 * v1p
    return fs + ("g" if (tierra and len(fs) < 3) else ""), metodo


def normal(tipo):
    t = str(tipo)
    return "abc" if t in ("abcg", "abc") else t


# ----------------------------------------------------------------------------- principal
os.makedirs(SAL, exist_ok=True)
_f = io.open(os.path.join(SAL, "analizar_matriz_z3_ninebus.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


F_IDX = os.path.join(CARP, "indice_matriz.csv")
if not os.path.isfile(F_IDX):
    raise SystemExit("no encontre %s" % F_IDX)
idx = pd.read_csv(F_IDX, dtype=str, keep_default_na=False)
if not PRUEBA:
    idx = idx[idx.perfil != "PRUEBA"]
idx = idx.drop_duplicates("archivo", keep="last").reset_index(drop=True)
for c in ("n_ciclo",):
    idx[c] = pd.to_numeric(idx[c], errors="coerce")
P("ANALISIS DE LA MATRIZ Z3 / OSCILACIONES (%s) ; %s ; %d casos en el indice"
  % (time.strftime("%Y-%m-%d %H:%M"), CARP, len(idx)))
P("  reles: %s" % ", ".join(RELES2))
P("  zonas: Z1 80 %%, Z2 120 %%, Z3 linea + 120 %% adyacente mas larga ; T: Z2 %.1f s, Z3 %.1f s ; PSB %.0f ciclos, "
  "interno %.1f x Z3, externo %.2f x Z3" % (T_ZONA[2], T_ZONA[3], PSB_DT_CICLOS, PSB_INT, PSB_INT * PSB_EXT))
for r_, (v_, i_, ln_, ady_, x_, y_) in RELES2.items():
    P("    %-6s V %-4s I %-7s linea %-5s adyacente %-5s | X alcance Z1 %5.1f Z2 %5.1f Z3 %6.1f ohm prim."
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
    est_c, dang_c = estabilidad_de(D)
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
        print("  %d casos nuevos evaluados (%.0f s)..." % (n_new, time.time() - t0))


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
P("  evaluados ahora: %d casos (%.0f s) ; en total: %d casos x %d reles"
  % (n_new, time.time() - t0, Dd.archivo.nunique() if len(Dd) else 0, len(RELES2)))
if not len(Dd):
    raise SystemExit("nada que analizar")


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

# ---------------------------------------------------------------- A. fases
P("")
P("=" * 100)
P("A. VERIFICACION DE FASES (fases falladas medidas vs etiqueta; abcg = abc)")
if len(Df):
    ok_ = Df[Df.coincide.astype(str).isin(["0", "1", "0.0", "1.0"])]
    P("  verificadas %d fallas ; coinciden %d ; NO coinciden %d ; sin medida directa %d (Bus 1' y Bus T33, detras de T WF)"
      % (len(ok_), (ok_.coincide.astype(float) == 1).sum(), (ok_.coincide.astype(float) == 0).sum(), len(Df) - len(ok_)))
    tab = ok_.assign(ok=ok_.coincide.astype(float) == 1).groupby("etiqueta").ok.agg(["sum", "count"])
    P("  por tipo (coinciden / verificadas): " + " ; ".join("%s %d/%d" % (k, v["sum"], v["count"]) for k, v in tab.iterrows()))
    mal = ok_[ok_.coincide.astype(float) == 0]
    if len(mal):
        P("  las que NO coinciden, agrupadas (ubicacion | etiqueta -> medida | metodo : casos ; variantes):")
        g_ = mal.groupby(["falla_ubic", "etiqueta", "fases_medidas", "metodo"])
        for (u_, e_, m_, me_), h in sorted(g_, key=lambda kv: -len(kv[1]))[:30]:
            P("    %-28s %-5s -> %-5s | %-26s : %3d ; %s" % (u_, e_, m_, me_, len(h),
                                                           ",".join(sorted(set(h.variante.astype(str))))))

# ---------------------------------------------------------------- B. seguridad
P("")
P("=" * 100)
P("B. SEGURIDAD: disparos SIN falla (ventanas osc / estres / post), por familia y variante")
P("   (casos-rele que disparan ; sin PSB -> con PSB) ; casos INESTABLES aparte (diferencia de angulos de rotor > 180")
P("   grados en el registro: F3/F4/F8 del indice, el resto calculado de G1-G3_ang). En un caso inestable un disparo")
P("   'post' es el paso por el centro electrico de la perdida de sincronismo, no un disparo indebido por falla")
seg = Dd[Dd.ventana_disparo.isin(["osc", "estres", "post"]) | Dd.ventana_disparo_psb.isin(["osc", "estres", "post"])].copy()
if "estab_calc" not in Dd.columns:
    Dd["estab_calc"] = ""
Dd["estab"] = [x if isinstance(x, str) and x.strip() and x != "nan" else
               (y if isinstance(y, str) and y.strip() and y != "nan" else "-")
               for x, y in zip(Dd.osc_estado, Dd.estab_calc)]
for fam, g in Dd.groupby("familia"):
    filas = []
    for (ctx, est), h in g.groupby(["ctx", "estab"]):
        s0 = h[h.ventana_disparo.isin(["osc", "estres", "post"])]
        s1 = h[h.ventana_disparo_psb.isin(["osc", "estres", "post"])]
        cnt = lambda s, col: "/".join(str(int((s[col] == k).sum())) for k in (1, 2, 3))
        filas.append("%s%s: casos %d | Z1/Z2/Z3 sin PSB %s, con PSB %s" % (
            ctx, (" [%s]" % est) if est not in ("-",) else "", h.archivo.nunique(), cnt(s0, "zona_disparo"),
            cnt(s1, "zona_disparo_psb")))
    P("  %s" % fam)
    for x in filas:
        P("    " + x)
mal_seg = Dd[Dd.ventana_disparo.isin(["osc", "estres", "post"])]
if len(mal_seg):
    P("  reles que mas disparan sin falla (sin PSB): " + ", ".join(
        "%s %d" % (k, v) for k, v in mal_seg.rele.value_counts().head(8).items()))
z3c = Dv[Dv.ventana.isin(["osc", "estres"])]
if len(z3c):
    P("  tiempo maximo seguido dentro de Z3 sin falla (s; temporizador %.1f s), por familia y variante (max sobre reles):"
      % T_ZONA[3])
    P(z3c.pivot_table(index="familia", columns="ctx", values="t_max_Z3_s", aggfunc="max").round(2).to_string())

# ---------------------------------------------------------------- C. fallas
P("")
P("=" * 100)
P("C. FALLAS: zona alcanzada (arranque, lazos de la falla) vs zona GEOMETRICA (camino hacia adelante, sin infeed)")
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
        P("  %s (reles de interes; casos)" % fam)
        P(pd.crosstab([g.rele, g.zona_geom.map(zt)], [g.ctx, g.veredicto]).to_string())

# ---------------------------------------------------------------- D. Z3 de respaldo
P("")
P("=" * 100)
P("D. ZONA 3 DE RESPALDO (F2 y F7: falla sostenida 1,2 s ; fallas cuya zona geometrica es Z3)")
dd = Dd.merge(fv[["archivo", "rele", "zona_geom", "zona_arranque"]], on=["archivo", "rele"], how="inner") if len(fv) else Dd.iloc[:0]
d3 = dd[dd.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"]) & (dd.zona_geom == 3)]
if len(d3):
    d3 = d3.assign(res=d3.zona_disparo.map(lambda z: "dispara Z%d" % z if z else "NO dispara"),
                   res_psb=d3.zona_disparo_psb.map(lambda z: "dispara Z%d" % z if z else "NO dispara"))
    P("  sin PSB:")
    P(pd.crosstab(d3.rele, [d3.ctx, d3.res]).to_string())
    P("  con PSB:")
    P(pd.crosstab(d3.rele, [d3.ctx, d3.res_psb]).to_string())
    ne = d3[d3.estab == "inestable"].archivo.nunique()
    P("  casos inestables entre estas fallas: %d de %d (pierden el sincronismo antes o despues del despeje)"
      % (ne, d3.archivo.nunique()))
    if ne:
        P("  sin PSB, SOLO casos estables:")
        P(pd.crosstab(d3[d3.estab != "inestable"].rele, [d3[d3.estab != "inestable"].ctx,
                                                       d3[d3.estab != "inestable"].res]).to_string())
        P("  casos inestables por familia, variante y tipo de falla (todas las ubicaciones):")
        ii = Dd[Dd.familia.isin(["F2_Z3_SOSTENIDA", "F7_FALLA_EN_ESTRES"])].drop_duplicates("archivo")
        P(pd.crosstab([ii.familia, ii.falla_tipo], [ii.ctx, ii.estab]).to_string())
    P("  tiempo de disparo de Z3 (ms desde el evento), mediana por rele y variante:")
    P(d3[d3.zona_disparo == 3].pivot_table(index="rele", columns="ctx", values="t_disparo_ms", aggfunc="median").round(0).to_string())
else:
    P("  (sin casos F2/F7 con zona geometrica Z3 todavia)")

# ---------------------------------------------------------------- E. PSB
P("")
P("=" * 100)
P("E. PSB")
f3 = Dd[Dd.familia == "F3_OSCILACION"]
if len(f3):
    P("  F3: reles que detectan la oscilacion (transito externo -> interno >= %.0f ciclos), por variante y estado:" % PSB_DT_CICLOS)
    P(f3.groupby(["ctx", "estab"]).agg(casos=("archivo", "nunique"), reles_detectan=("psb_detecta", "sum"),
                                       transito_max_ms=("psb_transito_max_ms", lambda s: pd.to_numeric(s, errors="coerce").max()))
      .to_string())
f4 = Dd[(Dd.familia == "F4_FALLA_EN_OSC") & (Dd.ventana_disparo == "falla")]
if len(f4):
    blq = f4[f4.ventana_disparo_psb != "falla"]
    P("  F4: disparos durante la 2.a falla sin PSB %d ; de esos, el PSB los BLOQUEA %d (por variante: %s)" % (
        len(f4), len(blq), ", ".join("%s %d/%d" % (c, (blq.ctx == c).sum(), (f4.ctx == c).sum()) for c in sorted(f4.ctx.unique()))))

# ---------------------------------------------------------------- F. impredecibilidad
P("")
P("=" * 100)
P("F. IMPREDECIBILIDAD DE LAS TRAYECTORIAS (fallas: ciclos 1-6 de la falla, lazos de la falla ; DFIG vs SYNC_EQ vs SIN_PARQUE)")
P("   giro = suma de |delta angulo| de Z (grados) ; recorrido = largo de la trayectoria / |Z| ; erratica = la zona")
P("   cambia 2 o mas veces (entra y sale) ; solo reles con la falla dentro de su alcance geometrico (Z1-Z3)")
if "giro_deg" in Dv.columns:
    fw = Dv[(Dv.ventana == "falla") & Dv.zona_geom.isin([1, 2, 3, 1.0, 2.0, 3.0])].copy()
    for c in ("giro_deg", "recorrido_rel", "cambios_zona", "zR_med", "zX_med", "vel_osc_ohm_s"):
        Dv[c] = pd.to_numeric(Dv[c], errors="coerce")
        if c in fw.columns:
            fw[c] = pd.to_numeric(fw[c], errors="coerce")
    fw["grupo"] = np.where(fw.rele == "DR2'9", "DR2'9 (parque)", "otros reles")
    fw["zg"] = fw.zona_geom.map(zt)
    fw["erratica"] = (fw.cambios_zona >= 2).astype(float) * 100
    p90 = lambda x: np.nanpercentile(x, 90) if np.isfinite(x).any() else np.nan
    for fam in ("F1_FALLA", "F2_Z3_SOSTENIDA", "F4_FALLA_EN_OSC", "F7_FALLA_EN_ESTRES"):
        g = fw[fw.familia == fam]
        if not len(g):
            continue
        P("")
        P("  %s: casos-rele %d" % (fam, len(g)))
        for col, fn, tit in (("giro_deg", "median", "giro mediano (grados)"), ("giro_deg", p90, "giro percentil 90 (grados)"),
                             ("recorrido_rel", "median", "recorrido relativo mediano"),
                             ("erratica", "mean", "% de trayectorias erraticas (entra y sale de zona)")):
            T = g.pivot_table(index=["grupo", "zg"], columns="ctx", values=col, aggfunc=fn)
            P("   %s:" % tit)
            P(T.round(1).to_string())
    # dispersion entre vientos (misma falla, misma variante): CV de la impedancia mediana del 1.er lazo
    P("")
    P("  DISPERSION ENTRE VIENTOS (8/9/11 m/s) de la impedancia que ve el rele para LA MISMA falla:")
    P("   |desv. estandar compleja| / |media| de Z (ciclos 2-5), mediana sobre fallas ; DFIG vs SYNC_EQ (mismos P y Q)")
    dv = fw[fw.familia.isin(["F1_FALLA", "F2_Z3_SOSTENIDA"]) & fw.variante.isin(["DFIG", "SYNC_EQ"])].copy()
    dv["z"] = dv.zR_med + 1j * dv.zX_med
    filas_cv = []
    for (var, fam, rel, ub, ti, rf), h in dv.groupby(["variante", "familia", "rele", "falla_ubic", "falla_tipo", "falla_rf_ohm"]):
        zz = h.z.values[np.isfinite(h.z.values)]
        if len(zz) >= 2 and abs(zz.mean()) > 0:
            filas_cv.append({"variante": var, "familia": fam, "grupo": "DR2'9 (parque)" if rel == "DR2'9" else "otros reles",
                             "zg": h.zg.iloc[0], "cv": float(np.sqrt(np.mean(np.abs(zz - zz.mean()) ** 2)) / abs(zz.mean()))})
    if filas_cv:
        CV = pd.DataFrame(filas_cv)
        P(CV.pivot_table(index=["familia", "grupo", "zg"], columns="variante", values="cv", aggfunc="median").round(3).to_string())
    else:
        P("   (no hay fallas con mas de un viento todavia)")
    # oscilaciones: velocidad con que la impedancia cruza la region de las zonas
    os_ = Dv[(Dv.ventana == "osc") & (Dv.familia == "F3_OSCILACION")].copy()
    if len(os_):
        os_["estab"] = [x if isinstance(x, str) and x.strip() and x != "nan" else "-" for x in os_.osc_estado]
        P("")
        P("  F3: velocidad de la impedancia dentro del blinder externo del PSB (|dZ1/dt|, ohm prim./s; Bah23):")
        P(os_.groupby(["ctx", "estab"]).agg(casos_rele=("vel_osc_ohm_s", lambda x: int(np.isfinite(x).sum())),
                                            mediana=("vel_osc_ohm_s", "median"),
                                            p90=("vel_osc_ohm_s", p90)).round(0).to_string())
else:
    P("  (ventanas.csv sin las metricas nuevas: correr con 'todo')")

# ---------------------------------------------------------------- figuras de oscilaciones
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cols = {"DFIG": "#c8641e", "SYNC_EQ": "#2c6fb0", "SIN_PARQUE": "#3a8a3a"}

    def min_osc(k, rr):
        if rr not in trays[k]:                # SIN_PARQUE no evalua DR2'9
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
        # panel 1: el rele al que la oscilacion se acerca mas hacia adelante ; panel 2: DR2'9 (Ber23)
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
            ax.set_title("%s (despues del despeje)" % rr, fontsize=10)
            ax.legend(fontsize=8, loc="lower left")
        fig.suptitle("%s: impedancia de secuencia positiva; Z1-Z3 negro (Z1 continua, Z2 rayas, Z3 puntos), "
                     "blinders del PSB grises" % fid, fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SAL, "fig_osc_%s.png" % fid), dpi=120)
        plt.close(fig)
        P("figura: fig_osc_%s.png (reles %s y DR2'9)" % (fid, rel))
except Exception as exc:
    P("sin figuras (%s)" % exc)
P("")
P("Listo: %s" % SAL)
_f.close()

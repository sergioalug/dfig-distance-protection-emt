# -*- coding: utf-8 -*-
"""
comparar_crowbar8.py      (python normal: numpy, scipy, pandas, matplotlib ; NO usa PowerFactory)

Compara las variantes del crowbar a 8 m/s (probar_crowbar8_ninebus.py) con el dataset de Bera en CTw.

METRICA PRINCIPAL: la componente de la corriente a la velocidad del rotor, (1 - s) f0.
  Vector espacial de la corriente en CTw (i = 2/3 (ia + a ib + a2 ic), pasa-bajos 4 f0), ventana de
  0,5 a 6 ciclos tras la falla, ESPRIT con ordenes 6, 8 y 10 (se informa la mediana). Para cada caso:
  la componente mas fuerte con frecuencia positiva entre 0,74 y 0,95 f0 (Bera a 8 m/s: 0,77-0,78 f0 ;
  el modelo tiene s = 15,2 % a 8 m/s -> ~0,85 f0): frecuencia, amplitud (en |i| de prefalla) y
  constante de decaimiento (ciclos). Se excluye < 0,74 f0 para no confundirla con la resonancia
  serie del capacitor (~0,7 f0, loc 7).
TAMBIEN: errores I1/I2 por ciclo y rizo de |I1| (del indice) ; zona de DR2'9 durante la falla y GIRO
  de la impedancia de los lazos de la falla (suma de |delta angulo| entre 1 y 6 ciclos, grados): mide
  lo "erratica" que es la trayectoria (definiciones de rx_piloto_ninebus.py).

SALIDAS (crowbar8_ninebus\\)
  comparar_crowbar8.txt  tablas (pegamelo)
  comparar_crowbar8.csv  una fila por caso y variante
  fig_crowbar8_ondas.png corriente de fase a en CTw: Bera vs variantes (4 casos)
COMO SE EJECUTA
  python comparar_crowbar8.py     (en la carpeta Python\\3.9 de PowerFactory)
"""
import os, io, sys
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA = os.path.join(AQUI, "crowbar8_ninebus")
RAIZ_DATASET = r"D:\Dataset\wind farm data\wind farm data"
I_BASE = 200.0 / (np.sqrt(3) * 230.0)
BANDA = (0.74, 0.95)
ORDENES = (6, 8, 10)

idx_ruta = os.path.join(CARPETA, "indice_crowbar8.csv")
if not os.path.isfile(idx_ruta):
    raise SystemExit("no encontre %s: corre antes probar_crowbar8_ninebus.py" % idx_ruta)
IDX = pd.read_csv(idx_ruta).drop_duplicates(["id", "variante"], keep="last")
ORDEN = list(dict.fromkeys(IDX.variante))
_f = io.open(os.path.join(CARPETA, "comparar_crowbar8.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


try:
    from scipy.signal import butter, filtfilt
except Exception:
    raise SystemExit("hace falta scipy (pip install scipy)")

A = np.exp(2j * np.pi / 3)


def esprit(x, p):
    N = len(x)
    L = N // 2
    H = np.array([x[i:i + L] for i in range(N - L + 1)]).T
    U, s, Vh = np.linalg.svd(H, full_matrices=False)
    Us = U[:, :p]
    Phi = np.linalg.lstsq(Us[:-1], Us[1:], rcond=None)[0]
    z = np.linalg.eigvals(Phi)
    V = np.vander(z, N, increasing=True).T
    amp = np.linalg.lstsq(V, x, rcond=None)[0]
    return z, amp


def componentes(ia, ib, ic, n_ciclo, e, p, c0=0.5, c1=6.0, dec=4):
    sv = (2.0 / 3.0) * (ia + A * ib + A * A * ic)
    b, a = butter(4, 4.0 / (n_ciclo / 2.0))
    sv = filtfilt(b, a, sv.real) + 1j * filtfilt(b, a, sv.imag)
    pre = np.mean(np.abs(sv[e - n_ciclo:e]))
    x = sv[e + int(c0 * n_ciclo):e + int(c1 * n_ciclo)][::dec]
    z, amp = esprit(x, p)
    f = np.angle(z) / (2 * np.pi) * (n_ciclo / dec)
    with np.errstate(all="ignore"):
        tau = -1.0 / np.log(np.abs(z)) / (n_ciclo / dec)
    return [(fi, abs(ai) / pre, ti) for fi, ai, ti in zip(f, amp, tau)]


def rotor(ia, ib, ic, n_ciclo, e, c0=0.5):
    """mediana sobre ordenes de (frecuencia, amplitud, tau) de la componente mas fuerte en BANDA ;
    si en la mayoria de los ordenes no aparece, amplitud 0 y frecuencia/tau sin dato"""
    res = []
    for p in ORDENES:
        try:
            c = [x for x in componentes(ia, ib, ic, n_ciclo, e, p, c0=c0) if BANDA[0] <= x[0] <= BANDA[1]]
        except Exception:
            c = []
        res.append(max(c, key=lambda x: x[1]) if c else (np.nan, 0.0, np.nan))
    r = np.array(res, dtype=float)
    amp = np.median(r[:, 1])
    if amp <= 0:
        return np.nan, 0.0, np.nan
    ok = r[:, 1] > 0
    return np.median(r[ok, 0]), amp, np.median(r[ok, 2])


# --- R-X con las definiciones de rx_piloto (opcional)
RX = False
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")
_MARCA = "# ---------------------------------------------------------------- principal"
if os.path.isfile(FUENTE_RX):
    try:
        _g = {"__file__": FUENTE_RX}
        with io.open(FUENTE_RX, encoding="utf-8") as fh:
            _cod = fh.read()
        if _MARCA in _cod:
            exec(compile(_cod.split(_MARCA)[0], FUENTE_RX, "exec"), _g)
            RX = True
    except Exception as exc:
        print("sin R-X (%s)" % exc)


def rx_dr29(D, tipo):
    g = _g
    t_rel = D["t_ciclos"].values[::g["DEC"]]
    k_f = int(np.argmax(t_rel >= 0))
    pv, pi, lin, ady = g["RELES"]["DR2'9"]
    z, adelante = g["impedancias"](D, pv, pi, lin, k_f)
    polys = g["zonas"](lin, ady)
    propios = {e: z[e] for e in g["LAZOS"][tipo]}
    zona, el, t_ent = g["primera_zona"](propios, adelante, polys, t_rel)
    m = (t_rel >= 1.0) & (t_rel < 6.0)
    giro = []
    for e_, zz in propios.items():
        ang = np.unwrap(np.angle(zz[m][np.isfinite(zz[m])]))
        if len(ang) > 2:
            giro.append(np.degrees(np.abs(np.diff(ang)).sum()))
    return ("Z%d %s %.0f ms" % (zona, el, t_ent)) if zona else "nada", (max(giro) if giro else np.nan)


bera_cache = {}
filas = []
ondas = {}
for _, r in IDX.iterrows():
    ruta_m = os.path.join(CARPETA, r["csv"])
    if not os.path.isfile(ruta_m):
        P("  falta %s" % r["csv"])
        continue
    D = pd.read_csv(ruta_m)
    e = int(np.argmax(D.t_ciclos.values >= 0))
    ia, ib, ic = (D["Iw_%s" % f].values / I_BASE for f in "abc")
    fm, am, tm = rotor(ia, ib, ic, 128, e)
    am2 = rotor(ia, ib, ic, 128, e, c0=2.0)[1]
    clave = (r["archivo_bera"], r["t_evento_ms_bera"])
    if clave not in bera_cache:
        rb = os.path.join(RAIZ_DATASET, str(r["archivo_bera"]))
        if os.path.isfile(rb):
            d = np.loadtxt(rb, delimiter=",", usecols=(0, 1, 2))
            eb = int(round(float(r["t_evento_ms_bera"]) * 7.68))
            bera_cache[clave] = (rotor(d[:, 0], d[:, 1], d[:, 2], 128, eb),
                                 rotor(d[:, 0], d[:, 1], d[:, 2], 128, eb, c0=2.0)[1], d[:, 0], eb)
        else:
            bera_cache[clave] = ((np.nan, np.nan, np.nan), np.nan, None, None)
    (fb, ab, tb), ab2, da, eb = bera_cache[clave]
    zona, giro = rx_dr29(D, r["tipo"]) if RX else ("-", np.nan)
    caso = "loc%d %s" % (r["ubicacion"], r["tipo"])
    filas.append({"caso": caso, "variante": r["variante"], "f_bera": fb, "amp_bera": ab, "tau_bera": tb,
                  "f_mod": fm, "amp_mod": am, "tau_mod": tm,
                  "amp2_bera": ab2, "amp2_mod": am2, "err_I1": r["err_I1"], "err_I2": r["err_I2"],
                  "rizo_mod": r["rizo_I1_mod"], "rizo_bera": r["rizo_I1_bera"], "crowbar": r["crowbar"],
                  "irot_max": r["irot_max_pu"], "DR29": zona, "giro_deg": giro})
    if da is not None:
        pk = np.max(np.abs(da[eb - 128:eb]))
        ondas.setdefault(caso, {"bera": (np.arange(len(da)) - eb) / 128.0, "ia_bera": da / pk})
        pkm = np.max(np.abs(ia[e - 128:e]))
        ondas[caso][r["variante"]] = (D.t_ciclos.values, ia / pkm)
R = pd.DataFrame(filas)
R.to_csv(os.path.join(CARPETA, "comparar_crowbar8.csv"), index=False)
pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

P("COMPARACION DEL CROWBAR A 8 m/s CONTRA BERA (CTw)")
P("componente del rotor: banda %.2f-%.2f f0 ; ESPRIT ordenes %s (mediana) ; amplitud en |i| de prefalla ;"
  " tau en ciclos" % (BANDA[0], BANDA[1], ORDENES))
P("")
P("BERA por caso: f / amplitud / tau ; amp2 = amplitud medida solo entre 2 y 6 ciclos (persistencia)")
B = R.drop_duplicates("caso")[["caso", "f_bera", "amp_bera", "tau_bera", "amp2_bera", "rizo_bera"]]
P(B.round(2).to_string(index=False))
for campo, titulo in (("amp_mod", "amplitud de la componente del rotor (Bera en la primera columna)"),
                      ("amp2_mod", "amplitud entre 2 y 6 ciclos = PERSISTENCIA (Bera en la primera columna)"),
                      ("f_mod", "frecuencia de la componente del rotor (f0)"),
                      ("tau_mod", "decaimiento (ciclos)"),
                      ("err_I1", "error I1 por ciclo (%)"), ("err_I2", "error I2 por ciclo (%)"),
                      ("rizo_mod", "rizo de |I1| (Bera: rizo_bera arriba)"),
                      ("crowbar", "ventana del crowbar (ms desde la falla)"),
                      ("irot_max", "Irot maximo en la falla (pu)"),
                      ("DR29", "DR2'9: zona durante la falla (lazos de la falla)"),
                      ("giro_deg", "giro de la impedancia de los lazos de la falla, 1-6 ciclos (grados)")):
    T = R.pivot_table(index="caso", columns="variante", values=campo, aggfunc="first")
    T = T[[v for v in ORDEN if v in T.columns]]
    if campo in ("amp_mod", "amp2_mod"):
        T.insert(0, "BERA", R.drop_duplicates("caso").set_index("caso")[campo.replace("mod", "bera")])
    P("")
    P("=" * 100)
    P(titulo)
    P(T.round(2).to_string() if T.dtypes.apply(lambda d: d.kind in "fi").all() else T.to_string())

P("")
P("=" * 100)
P("RESUMEN por variante: |amp - amp Bera| medio (0,5-6 y 2-6 ciclos) ; casos con componente persistente"
  " (amp2 > 0,5) mod/Bera ; err I1 / I2 medio ; giro medio de Z")
for v in ORDEN:
    S = R[R.variante == v]
    P("  %-8s | dif. amp %.2f | dif. amp2 %.2f | persistente %d/%d (Bera %d) | err I1 %.0f %% I2 %.0f %% | giro %.0f grados"
      % (v, np.nanmean(np.abs(S.amp_mod - S.amp_bera)), np.nanmean(np.abs(S.amp2_mod - S.amp2_bera)),
         (S.amp2_mod > 0.5).sum(), len(S), (S.amp2_bera > 0.5).sum(), S.err_I1.mean(), S.err_I2.mean(),
         np.nanmean(S.giro_deg)))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    sel = [c for c in ("loc5 abcg", "loc7 bc", "loc8 abcg", "loc8 bc") if c in ondas]
    if sel:
        fig, axs = plt.subplots(len(sel), 1, figsize=(10, 2.6 * len(sel)), squeeze=False)
        for ax, c in zip(axs[:, 0], sel):
            o = ondas[c]
            ax.plot(o["bera"], o["ia_bera"], color="0.6", lw=2.5, label="Bera")
            for v in ORDEN:
                if v in o:
                    ax.plot(o[v][0], o[v][1], lw=0.9, label=v)
            ax.set_xlim(-1, 7.5)
            ax.axvline(0, color="k", lw=0.5)
            ax.axvline(6, color="k", lw=0.5, ls="--")
            ax.set_title("8 m/s %s: ia en CTw (en el pico de prefalla)" % c, fontsize=9)
            ax.tick_params(labelsize=7)
        axs[0, 0].legend(fontsize=7, ncol=6, loc="upper right")
        axs[-1, 0].set_xlabel("ciclos desde la falla")
        fig.tight_layout()
        fig.savefig(os.path.join(CARPETA, "fig_crowbar8_ondas.png"), dpi=120)
        plt.close(fig)
        P("")
        P("figura: fig_crowbar8_ondas.png")
except Exception as exc:
    P("sin figura (%s)" % exc)
P("Listo: %s" % CARPETA)
_f.close()

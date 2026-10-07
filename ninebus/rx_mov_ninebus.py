# -*- coding: utf-8 -*-
"""
rx_mov_ninebus.py      (python normal: numpy, pandas, matplotlib ; NO usa PowerFactory)

R-X de la sensibilidad del MOV (probar_mov_ninebus.py). Lee mov_ninebus\\indice_mov.csv
y los CSV de cada caso/variante; usa EXACTAMENTE las zonas, filtro, DFT, lazos y
direccional de rx_piloto_ninebus.py (importa su seccion de definiciones).

Para DR2'9 (rele de Bera, CTw), R4-9 y R8-9 informa, por caso y variante:
  zona alcanzada por los lazos de la falla DURANTE la falla (0-6 ciclos) y TRAS el
  despeje (6-7,8 ciclos), con el lazo y el tiempo de entrada.
Referencia Ber23 Fig. 3 (loc 7, 11 m/s): ag entra en Z1 de DR2'9 (paneles a, c);
abcg entra en Z1 (panel d, YD).

SALIDAS (carpeta rx_mov junto al script)
  rx_mov.txt            tablas (pegamelo)
  rx_mov_resumen.csv    una fila por caso, variante y rele
  fig_rx_mov_loc7.png   DR2'9: AG y BC de loc 7 ag y abcg, una columna por variante
COMO SE EJECUTA
  python rx_mov_ninebus.py      (en la carpeta Python\\3.9 de PowerFactory)
"""
import os, io, sys
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")
_MARCA = "# ---------------------------------------------------------------- principal"
if not os.path.isfile(FUENTE_RX):
    raise SystemExit("no encontre rx_piloto_ninebus.py junto a este script (de ahi salen zonas y lazos)")
with io.open(FUENTE_RX, encoding="utf-8") as fh:
    _codigo = fh.read()
if _MARCA not in _codigo:
    raise SystemExit("no encontre la seccion de definiciones en rx_piloto_ninebus.py")
exec(compile(_codigo.split(_MARCA)[0], FUENTE_RX, "exec"))
CARPETA = os.path.join(AQUI, "mov_ninebus")          # despues del exec (rx_piloto define las suyas)
SALIDA = os.path.join(AQUI, "rx_mov")

os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "rx_mov.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


ruta_idx = os.path.join(CARPETA, "indice_mov.csv")
if not os.path.isfile(ruta_idx):
    raise SystemExit("no encontre %s: corre antes probar_mov_ninebus.py" % ruta_idx)
idx = pd.read_csv(ruta_idx).drop_duplicates(["id", "variante"], keep="last")
ORDEN = list(dict.fromkeys(idx.variante))
P("R-X DE LA SENSIBILIDAD DEL MOV: %d corridas ; variantes %s" % (len(idx), ", ".join(ORDEN)))
P("filtro: %s ; rele a %d muestras/ciclo ; entrada en zona con %d muestras seguidas" % (FILTRO, N_RELE, N_CONS))
POLYS = {r: zonas(v[2], v[3]) for r, v in RELES.items()}


def txt_zona(z, el, t):
    return "Z%d %s %.0f ms" % (z, el, t) if z else "nada"


filas, tray = [], {}
for _, r in idx.iterrows():
    ruta = os.path.join(CARPETA, r["csv"])
    if not os.path.isfile(ruta):
        P("  falta %s" % r["csv"])
        continue
    D = pd.read_csv(ruta)
    t_rel = D["t_ciclos"].values[::DEC]
    k_f = int(np.argmax(t_rel >= 0))
    for rele, (pv, pi, lin, ady) in RELES.items():
        z, adelante = impedancias(D, pv, pi, lin, k_f)
        propios = {e: z[e] for e in LAZOS[r["tipo"]]}
        zf = primera_zona(propios, adelante, POLYS[rele], t_rel)
        zd = primera_zona(propios, adelante, POLYS[rele], t_rel, (CICLOS_FALLA, t_rel[-1] + 1))
        filas.append({"id": r["id"], "variante": r["variante"], "ubicacion": r["ubicacion"], "tipo": r["tipo"],
                      "rele": rele, "zona_falla": zf[0], "lazo_falla": zf[1],
                      "t_ms": round(zf[2], 1) if zf[0] else "", "zona_despeje": zd[0], "lazo_despeje": zd[1],
                      "txt": "%s | %s" % (txt_zona(*zf), ("Z%d" % zd[0]) if zd[0] else "-")})
        if rele == "DR2'9" and r["ubicacion"] == 7:
            tray[(r["tipo"], r["variante"])] = (t_rel, z)
R = pd.DataFrame(filas)
R.to_csv(os.path.join(SALIDA, "rx_mov_resumen.csv"), index=False)
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 40)
for rele in RELES:
    S = R[R.rele == rele].copy()
    if S.empty:
        continue
    S["caso"] = "loc" + S.ubicacion.astype(str) + " " + S.tipo
    T = S.pivot_table(index="caso", columns="variante", values="txt", aggfunc="first")
    T = T[[v for v in ORDEN if v in T.columns]]
    P("")
    P("=" * 100)
    P("%s : zona durante la falla (lazo, entrada) | zona tras el despeje" % rele)
    if rele == "DR2'9":
        P("  Ber23 Fig. 3 (11 m/s, loc 7): ag -> Z1 ; abcg (YD, panel d) -> Z1")
    P(T.to_string())

# ---------------------------------------------------------------- figura
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    tipos = [t for t in ("ag", "abcg", "bc") if any(k[0] == t for k in tray)]
    if tray:
        fig, axs = plt.subplots(len(tipos), len(ORDEN), figsize=(3.3 * len(ORDEN), 3.1 * len(tipos)),
                                squeeze=False)
        for i, tipo in enumerate(tipos):
            for j, var in enumerate(ORDEN):
                ax = axs[i][j]
                for k in (1, 2, 3):
                    p = POLYS["DR2'9"][k] * K_SEC
                    ax.fill(p[:, 0], p[:, 1], fill=False, ec=("k", "0.4", "0.7")[k - 1], lw=1)
                if (tipo, var) in tray:
                    t_rel, z = tray[(tipo, var)]
                    m = (t_rel >= 0) & (t_rel <= CICLOS_FALLA + 1.5)
                    for el, col in (("AG", "r"), ("BC", "b")):
                        zz = z[el][m] * K_SEC
                        ax.plot(zz.real, zz.imag, col + "-", lw=0.9, label=el)
                        jd = int(np.argmin(abs(t_rel[m] - CICLOS_FALLA)))
                        ax.plot(zz.real[jd], zz.imag[jd], col + "s", ms=5, mfc="none")
                ax.axhline(0, color="0.6", lw=0.5)
                ax.axvline(0, color="0.6", lw=0.5)
                ax.set_xlim(-20, 80)
                ax.set_ylim(-30, 50)
                ax.set_title("loc 7 %s - %s" % (tipo, var), fontsize=8)
                ax.tick_params(labelsize=7)
                if i == 0 and j == 0:
                    ax.legend(fontsize=6, loc="upper right", title="[] despeje", title_fontsize=6)
        fig.suptitle("DR2'9 (ohm sec.): trayectorias AG y BC por nivel del MOV", fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_rx_mov_loc7.png"), dpi=120)
        plt.close(fig)
        P("")
        P("figura: fig_rx_mov_loc7.png")
except Exception as exc:
    P("sin figura (%s)" % exc)
P("Listo: %s" % SALIDA)
_f.close()

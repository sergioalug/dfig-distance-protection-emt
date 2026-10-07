# -*- coding: utf-8 -*-
"""
analizar_ctrl_dfig.py      (python normal: numpy, pandas, matplotlib; scipy si esta)

Analiza probar_ctrl_dfig_ninebus.py: para cada variante del control del DFIG calcula las
zonas de DR2'9, R4-9 y R8-9 (mismo rele que rx_piloto_ninebus.py: importa sus
definiciones) y las compara con las zonas que da la CORRIENTE DE BERA reinyectada
(rx_reinyeccion\\validacion_zonas.csv, de rx_reinyeccion_ninebus.py validacion).

Criterio acordado: coincidencia exacta de zona >= 90 % (los 3 reles) sin romper los casos
que ya coincidian. Ademas: sobrealcances de Z1 de DR2'9 con la corriente de Bera (el
fenomeno de Ber23) que la variante reproduce, e |I2| del parque modelo/Bera.

ENTRADAS  ctrl_dfig_ninebus\\indice_ctrl.csv y <variante>\\<id>.csv ;
          rx_reinyeccion\\validacion_zonas.csv ; rx_piloto_ninebus.py (definiciones)
SALIDAS   analizar_ctrl_dfig.txt (junto al script) ; en ctrl_dfig_ninebus\\: resumen_ctrl.csv,
          zonas_ctrl.csv, fig_ctrl_dfig.png
COMO SE EJECUTA
  python analizar_ctrl_dfig.py
"""
import os, io, sys
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")
CARP = os.path.join(AQUI, "ctrl_dfig_ninebus")
F_REF = os.path.join(AQUI, "rx_reinyeccion", "validacion_zonas.csv")
codigo = io.open(FUENTE_RX, encoding="utf-8").read()
MARCA = "# ---------------------------------------------------------------- principal"
if MARCA not in codigo:
    raise SystemExit("no encontre la seccion de definiciones en rx_piloto_ninebus.py")
exec(compile(codigo.split(MARCA)[0], FUENTE_RX, "exec"))

_f = io.open(os.path.join(AQUI, "analizar_ctrl_dfig.txt"), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


for f_ in (os.path.join(CARP, "indice_ctrl.csv"), F_REF):
    if not os.path.isfile(f_):
        raise SystemExit("no encontre %s" % f_)
idx = pd.read_csv(os.path.join(CARP, "indice_ctrl.csv")).drop_duplicates(["variante", "id"], keep="last")
ref = pd.read_csv(F_REF)[["id", "rele", "zona_rep", "zona_mod"]].rename(columns={"zona_mod": "zona_piloto"})
POLYS = {r: zonas(v[2], v[3]) for r, v in RELES.items()}
GRUPO = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
         "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F", "abc": "3F"}


def z_de(D, rele, tipo):
    pv, pi, lin, ady = RELES[rele]
    t_rel = D["t_ciclos"].values[::DEC]
    k_f = int(np.argmax(t_rel >= 0))
    z, adelante = impedancias(D, pv, pi, lin, k_f)
    propios = {e: z[e] for e in LAZOS[tipo]}
    zf = primera_zona(propios, adelante, POLYS[rele], t_rel)
    zd = primera_zona(propios, adelante, POLYS[rele], t_rel, (CICLOS_FALLA, t_rel[-1] + 1))
    return zf[0], zd[0]


filas = []
for r in idx.itertuples():
    f_csv = os.path.join(CARP, r.csv)
    if not os.path.isfile(f_csv):
        continue
    D = pd.read_csv(f_csv)
    for rele in RELES:
        zf, zd = z_de(D, rele, r.tipo)
        filas.append({"variante": r.variante, "id": r.id, "viento": r.viento_ms, "ubicacion": r.ubicacion,
                      "tipo": r.tipo, "grupo": GRUPO.get(r.tipo, "?"), "rele": rele, "zona": zf, "zona_tras_despeje": zd})
Z = pd.DataFrame(filas).merge(ref, on=["id", "rele"], how="inner")
Z["igual"] = Z.zona == Z.zona_rep
Z["igual_Z1"] = (Z.zona == 1) == (Z.zona_rep == 1)
Z.to_csv(os.path.join(CARP, "zonas_ctrl.csv"), index=False)
orden = list(dict.fromkeys(idx.variante))

P("CONTROL DEL DFIG vs ZONAS CON LA CORRIENTE DE BERA (lazos de la falla) ; filtro %s" % FILTRO)
P("  casos por variante: %s" % ", ".join("%s %d" % (v, Z[Z.variante == v].id.nunique()) for v in orden))
b = Z[Z.variante == "base"]
if len(b):
    P("  control: la variante base repite la matriz reducida en %d/%d zonas (si no es el 100 %%, revisar)"
      % ((b.zona == b.zona_piloto).sum(), len(b)))
P("")
P("  %-10s | exacta %%: TODOS  DR2'9  R4-9  R8-9 | Z1 si/no DR2'9 | Z1 de Bera en loc 6-8 | arregla rompe | I2 mod/Bera  err I1  err I2"
  % "variante")
base_ok = set(map(tuple, b[b.igual][["id", "rele"]].values)) if len(b) else set()
tabla = []
for v in orden:
    g = Z[Z.variante == v]
    if not len(g):
        continue
    d = g[g.rele == "DR2'9"]
    sob = d[(d.zona_rep == 1) & d.ubicacion.isin([6, 7, 8])]
    ok = set(map(tuple, g[g.igual][["id", "rele"]].values))
    todos = set(map(tuple, g[["id", "rele"]].values))
    arregla = len(ok - base_ok) if v != "base" else 0
    rompe = len((base_ok & todos) - ok) if v != "base" else 0
    gi = idx[idx.variante == v]
    rI2 = (gi.I2_mod / gi.I2_bera.where(gi.I2_bera > 0.05)).mean()
    fila = {"variante": v, "exacta": 100 * g.igual.mean(), "DR2'9": 100 * d.igual.mean(),
            "R4-9": 100 * g[g.rele == "R4-9"].igual.mean(), "R8-9": 100 * g[g.rele == "R8-9"].igual.mean(),
            "Z1_DR29": 100 * d.igual_Z1.mean(), "sobrealc_Z1": "%d/%d" % ((sob.zona == 1).sum(), len(sob)),
            "arregla": arregla, "rompe": rompe, "I2_ratio": rI2, "errI1": gi.err_I1_pct.mean(), "errI2": gi.err_I2_pct.mean()}
    tabla.append(fila)
    P("  %-10s |          %5.1f  %5.1f %5.1f %5.1f |     %5.1f      |        %-6s         |  %3d    %3d  |    %.2f     %5.1f   %5.1f"
      % (v, fila["exacta"], fila["DR2'9"], fila["R4-9"], fila["R8-9"], fila["Z1_DR29"], fila["sobrealc_Z1"],
         arregla, rompe, rI2, fila["errI1"], fila["errI2"]))
T = pd.DataFrame(tabla)
T.to_csv(os.path.join(CARP, "resumen_ctrl.csv"), index=False)
P("")
P("  (piloto, de la validacion: exacta 81,6 %, DR2'9 55,3 % ; Z1 de Bera en loc 6-8: los que la reinyeccion dio en Z1)")
if len(T):
    mejor = T.sort_values(["exacta", "rompe"], ascending=[False, True]).iloc[0]
    P("")
    P("  MEJOR: %s -> exacta %.1f %% (DR2'9 %.1f %%), arregla %d, rompe %d ; %s"
      % (mejor.variante, mejor.exacta, mejor["DR2'9"], mejor.arregla, mejor.rompe,
         "CUMPLE el criterio (>= 90 %)" if mejor.exacta >= 90 else "NO llega al 90 %: queda el enlace DC / convertidor"))

P("")
P("  DR2'9 por variante y caso (zona con I de Bera / zona con la variante; * = coincide):")
d = Z[Z.rele == "DR2'9"]
ids = list(dict.fromkeys(d.sort_values(["viento", "ubicacion", "tipo"], ascending=[False, True, True]).id))
P("    %-20s %-6s " % ("caso", "Bera") + " ".join("%-9s" % v[:9] for v in orden))
for i in ids:
    g = d[d.id == i]
    zr = int(g.zona_rep.iloc[0])
    zt = lambda z: "Z%d" % z if z else "nada"
    P("    %-20s %-6s " % (i, zt(zr)) + " ".join("%-9s" % ((zt(int(g[g.variante == v].zona.iloc[0])) +
                                                          ("*" if int(g[g.variante == v].zona.iloc[0]) == zr else ""))
                                                         if (g.variante == v).any() else "-") for v in orden))
P("")
P("  coincidencia exacta por grupo de falla (%, 3 reles):")
P("    %-6s " % "grupo" + " ".join("%-9s" % v[:9] for v in orden))
for gr, g in Z.groupby("grupo"):
    P("    %-6s " % gr + " ".join("%-9s" % ("%.0f" % (100 * g[g.variante == v].igual.mean()) if (g.variante == v).any() else "-")
                                    for v in orden))
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
    x = np.arange(len(T))
    axs[0].bar(x - 0.2, T.exacta, 0.4, label="3 reles", color="#2c6fb0")
    axs[0].bar(x + 0.2, T["DR2'9"], 0.4, label="DR2'9", color="#c8641e")
    axs[0].axhline(90, color="k", ls="--", lw=0.8)
    axs[0].set_xticks(x)
    axs[0].set_xticklabels(T.variante, rotation=20)
    axs[0].set_ylabel("coincidencia exacta de zona (%)")
    axs[0].set_ylim(0, 105)
    axs[0].legend(fontsize=8)
    axs[0].set_title("Zona con la variante vs zona con la corriente de Bera", fontsize=9)
    axs[1].bar(x, T.I2_ratio, 0.5, color="#2c6fb0")
    axs[1].axhline(1, color="k", ls="--", lw=0.8)
    axs[1].set_xticks(x)
    axs[1].set_xticklabels(T.variante, rotation=20)
    axs[1].set_ylabel("|I2| del parque modelo / Bera (media)")
    axs[1].set_title("Corriente de secuencia negativa en CTw", fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(CARP, "fig_ctrl_dfig.png"), dpi=120)
    plt.close(fig)
    P("")
    P("figura: %s" % os.path.join(CARP, "fig_ctrl_dfig.png"))
except Exception as exc:
    P("sin figura (%s)" % exc)
_f.close()

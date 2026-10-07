# -*- coding: utf-8 -*-
"""
rx_reinyeccion_ninebus.py      (python normal: numpy, pandas, matplotlib; scipy si esta)

Trayectorias R-X con la CORRIENTE DE BERA reinyectada (reinyectar_bera_ninebus.py)
comparadas con las del modelo con DFIG (piloto). Usa el mismo rele que
rx_piloto_ninebus.py (filtro, DFT, zonas de Ber23 Fig. 3, direccional con
memoria): importa sus definiciones, asi que ese archivo tiene que estar en la
misma carpeta. No usa PowerFactory.

ENTRADAS  reinyeccion_ninebus\\indice_reinyeccion.csv y rep_<id>.csv
          piloto_ninebus\\<id>.csv (el mismo caso con el modelo del DFIG, si existe)
SALIDAS   carpeta rx_reinyeccion:
          rx_reinyeccion.txt       zonas por rele (lazos de la falla, cualquier lazo,
                                   tras el despeje) con reinyeccion y con el modelo
          fig_rx_reinyeccion.png   DR2'9 AG y BC: reinyeccion (linea llena) vs modelo
                                   (punteada), en ohm secundarios, como Ber23 Fig. 3
          fig_senales_reinyeccion.png  Iw (medida) vs Bera (referencia) y V2p
COMO SE EJECUTA
  python rx_reinyeccion_ninebus.py          (despeje quitando la falla)
  python rx_reinyeccion_ninebus.py abre     (despeje abriendo la linea: indice_reinyeccion_abre.csv)
  python rx_reinyeccion_ninebus.py barrido  (posicion de loc 7 y compensacion: indice_reinyeccion_barrido.csv)
  python rx_reinyeccion_ninebus.py validacion  (v6, 30-sep: ~40 casos de la matriz reducida; compara la ZONA
         con la corriente de Bera contra la zona del modelo con DFIG, caso por caso y rele por rele.
         Salidas extra: validacion_zonas.csv, fig_rx_validacion_v<viento>.png. Criterio: >= 90 % de
         coincidencia exacta de zona -> matriz completa ; si no -> convertidor del DFIG)
"""
import os, io, math
import numpy as np
import pandas as pd

AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")
CARP_REP = os.path.join(AQUI, "reinyeccion_ninebus")
CARP_MOD = os.path.join(AQUI, "piloto_ninebus")
codigo = io.open(FUENTE_RX, encoding="utf-8").read()
MARCA = "# ---------------------------------------------------------------- principal"
if MARCA not in codigo:
    raise SystemExit("no encontre la seccion de definiciones en rx_piloto_ninebus.py")
exec(compile(codigo.split(MARCA)[0], FUENTE_RX, "exec"))
SALIDA = os.path.join(AQUI, "rx_reinyeccion")          # (despues del exec, que define la suya)

os.makedirs(SALIDA, exist_ok=True)
_f = io.open(os.path.join(SALIDA, "rx_reinyeccion%s.txt" % ((("_" + __import__("sys").argv[1]) if len(__import__("sys").argv) > 1 else ""))), "w", encoding="utf-8")


def P(s=""):
    print(s)
    _f.write(s + "\n")


import sys
SUF = ("_" + sys.argv[1]) if len(sys.argv) > 1 else ""     # python rx_reinyeccion_ninebus.py [abre|barrido]
idx = pd.read_csv(os.path.join(CARP_REP, "indice_reinyeccion%s.csv" % SUF))
POLYS = {r: zonas(v[2], v[3]) for r, v in RELES.items()}
P("R-X CON LA CORRIENTE DE BERA REINYECTADA: %d casos ; filtro %s" % (len(idx), FILTRO))


def z_de(D, rele, tipo):
    pv, pi, lin, ady = RELES[rele]
    t_rel = D["t_ciclos"].values[::DEC]
    k_f = int(np.argmax(t_rel >= 0))
    z, adelante = impedancias(D, pv, pi, lin, k_f)
    propios = {e: z[e] for e in LAZOS[tipo]}
    zf = primera_zona(propios, adelante, POLYS[rele], t_rel)
    zc = primera_zona(z, adelante, POLYS[rele], t_rel)
    zd = primera_zona(propios, adelante, POLYS[rele], t_rel, (CICLOS_FALLA, t_rel[-1] + 1))
    return t_rel, z, zf, zc, zd


def txt(zr):
    zona, el, t = zr
    return "Z%d %s %.0f ms" % (zona, el, t) if zona else "nada"


filas, tray = [], {}
for _, r in idx.iterrows():
    Dr = pd.read_csv(os.path.join(CARP_REP, r["csv"]))
    import re as _re
    f_mod = os.path.join(CARP_MOD, "%s.csv" % _re.sub(r"(_k\d+).*$", r"\1", r["id"]))
    if "pos_loc7_pct" in r and not (r["pos_loc7_pct"] == 50 and r["comp_pct"] == 50):
        f_mod = ""                               # el modelo del piloto solo existe para 50 % / 50 %
    Dm = pd.read_csv(f_mod) if f_mod and os.path.isfile(f_mod) else None
    P("")
    P("=" * 78)
    P("%s  (seguimiento de la corriente de Bera: %.2f %% ; en la falla %.2f %%)"
      % (r["id"], r["err_seguimiento_pct"], r["err_falla_pct"]))
    P("  %-6s | %-34s | %-34s" % ("rele", "REINYECCION (I de Bera)", "MODELO (DFIG)"))
    for rele in RELES:
        a = z_de(Dr, rele, r["tipo"])
        b = z_de(Dm, rele, r["tipo"]) if Dm is not None else None
        for nom, j in (("lazos de la falla", 2), ("cualquier lazo", 3), ("tras el despeje", 4)):
            P("  %-6s | %-17s %-16s | %-34s" % (rele if j == 2 else "", nom, txt(a[j]), txt(b[j]) if b else "-"))
        filas.append({"id": r["id"], "rele": rele, "viento": r.get("viento_ms", ""), "ubicacion": r.get("ubicacion", ""),
                      "tipo": r["tipo"], "zona_rep": a[2][0], "lazo_rep": a[2][1],
                      "zona_tras_despeje_rep": a[4][0], "zona_mod": b[2][0] if b else "",
                      "lazo_mod": b[2][1] if b else "", "zona_tras_despeje_mod": b[4][0] if b else ""})
        if rele == "DR2'9":
            tray[r["id"]] = (r["tipo"], a[0], a[1], (b[0], b[1]) if b else None, Dr, Dm)
pd.DataFrame(filas).to_csv(os.path.join(SALIDA, "rx_reinyeccion_resumen%s.csv" % SUF), index=False)

VALID = SUF == "_validacion"
if VALID:
    GRUPO = {"ag": "1F-T", "bg": "1F-T", "cg": "1F-T", "ab": "2F", "bc": "2F", "ac": "2F",
             "abg": "2F-T", "bcg": "2F-T", "acg": "2F-T", "abcg": "3F", "abc": "3F"}
    V_ = pd.DataFrame(filas)
    V_ = V_[V_.zona_mod != ""].copy()
    n_sin_mod = len(pd.DataFrame(filas)) - len(V_)
    # casos donde la fuente NO pudo imponer la corriente de Bera en CTw (falla en la misma barra
    # de la fuente, loc 3: la corriente de la linea la pone la red, no la fuente) -> fuera de la cuenta
    TOL_VALIDO = 1.0
    malos = idx[idx.err_seguimiento_pct > TOL_VALIDO]
    if len(malos):
        P("")
        P("  EXCLUIDOS (seguimiento de la corriente de Bera > %.1f %%; la fuente no impone Iw): %s"
          % (TOL_VALIDO, ", ".join("%s (%.1f %%)" % (a, b) for a, b in zip(malos.id, malos.err_seguimiento_pct))))
        V_ = V_[~V_.id.isin(malos.id)].copy()
    for c in ("zona_rep", "zona_mod", "zona_tras_despeje_rep", "zona_tras_despeje_mod"):
        V_[c] = V_[c].astype(int)
    V_["grupo"] = V_.tipo.map(GRUPO)
    V_["igual"] = V_.zona_rep == V_.zona_mod
    V_["igual_Z1"] = (V_.zona_rep == 1) == (V_.zona_mod == 1)
    V_["igual_ve"] = (V_.zona_rep > 0) == (V_.zona_mod > 0)
    V_["igual_despeje"] = V_.zona_tras_despeje_rep == V_.zona_tras_despeje_mod
    V_.to_csv(os.path.join(SALIDA, "validacion_zonas.csv"), index=False)
    zt = lambda z: "Z%d" % z if z else "nada"
    P("")
    P("=" * 78)
    P("VALIDACION: ZONA CON LA CORRIENTE DE BERA vs ZONA CON EL DFIG DEL MODELO (lazos de la falla)")
    P("  %d casos x %d reles = %d comparaciones ; sin caso del modelo: %d"
      % (V_.id.nunique(), len(RELES), len(V_), n_sin_mod))
    P("")
    P("  coincidencia (%)         exacta   Z1 si/no   ve/no ve   tras despeje   (n)")
    for rel, g in list(V_.groupby("rele", sort=False)) + [("TODOS", V_)]:
        P("  %-22s %6.1f     %6.1f     %6.1f       %6.1f      %3d"
          % (rel, 100 * g.igual.mean(), 100 * g.igual_Z1.mean(), 100 * g.igual_ve.mean(),
             100 * g.igual_despeje.mean(), len(g)))
    tot = 100 * V_.igual.mean()
    P("")
    P("  CRITERIO (coincidencia exacta, los 3 reles): %.1f %% -> %s" % (
        tot, "MATRIZ COMPLETA con el modelo actual (>= 90 %)" if tot >= 90 else
        "el DFIG cambia la zona: conviene el convertidor antes de la matriz (< 90 %)"))
    P("")
    P("  DR2'9, coincidencia exacta por ubicacion y viento (casos iguales / total):")
    d = V_[V_.rele == "DR2'9"]
    for (loc, vv), g in d.groupby(["ubicacion", "viento"]):
        P("    loc %s  %2s m/s : %d/%d   [%s]" % (loc, vv, g.igual.sum(), len(g), " ; ".join(
            "%s %s/%s" % (x.tipo, zt(x.zona_rep), zt(x.zona_mod)) for x in g.itertuples())))
    P("    (formato: tipo zona con I de Bera / zona con el modelo)")
    P("")
    P("  coincidencia exacta por grupo de falla (%, los 3 reles):")
    for gr, g in V_.groupby("grupo"):
        P("    %-5s %5.1f %%  (%d)" % (gr, 100 * g.igual.mean(), len(g)))
    P("")
    P("  DISCREPANCIAS (rele: caso -> zona con I de Bera / zona con el modelo):")
    for x in V_[~V_.igual].itertuples():
        P("    %-6s %-20s %s / %s" % (x.rele, x.id, zt(x.zona_rep), zt(x.zona_mod)))
    P("")
    P("  sentido de la diferencia: con I de Bera la zona es MAS BAJA (alcanza mas) en %d, MAS ALTA en %d"
      % (((V_.zona_rep > 0) & ((V_.zona_mod == 0) | (V_.zona_rep < V_.zona_mod))).sum(),
         ((V_.zona_mod > 0) & ((V_.zona_rep == 0) | (V_.zona_mod < V_.zona_rep))).sum()))

if "pos_loc7_pct" in idx.columns:
    P("")
    P("=" * 78)
    P("BARRIDO (DR2'9, lazos de la falla): zona durante la falla / tras el despeje")
    P("  Ber23 Fig. 3: ag -> Z1 (paneles a, c) ; abcg -> Z1 (panel d)")
    R_ = pd.DataFrame(filas)
    R_ = R_[R_.rele == "DR2'9"].merge(idx[["id", "tipo", "pos_loc7_pct", "comp_pct"]], on="id")
    for (pc, cc), g in R_.groupby(["pos_loc7_pct", "comp_pct"]):
        txt_ = " ; ".join("%s: %s / %s" % (row.tipo, "Z%d" % row.zona_rep if row.zona_rep else "nada",
                                           "Z%d" % row.zona_tras_despeje_rep if row.zona_tras_despeje_rep else "nada")
                          for row in g.itertuples())
        ok_ = all(row.zona_rep == 1 or row.zona_tras_despeje_rep == 1 for row in g.itertuples())
        P("  loc 7 al %2d %%, compensacion %2d %% : %s%s" % (pc, cc, txt_, "   <- AMBAS EN Z1, como Bera" if ok_ else ""))

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def marco(ax):
        for k, c in ((1, "#b22222"), (2, "#1f4e9c")):
            p = POLYS["DR2'9"][k] * K_SEC
            ax.fill(p[:, 0], p[:, 1], fill=False, ec="k", lw=1)
            ax.text(p[:, 0].mean(), p[:, 1].mean() * (0.6 if k == 1 else 1.25), "ZONA %d" % k, color=c,
                    ha="center", fontsize=9, weight="bold")
        ax.axhline(0, color="0.6", lw=0.5)
        ax.axvline(0, color="0.6", lw=0.5)
        ax.set_xlim(-10, 35)
        ax.set_ylim(-10, 15)
        ax.set_xlabel("R (ohm sec.)")
        ax.set_ylabel("X (ohm sec.)")

    def curva(ax, t_rel, z, el, estilo, col, etiqueta):
        m = (t_rel >= 0) & (t_rel <= CICLOS_FALLA + 1.5)
        zz = z[el][m] * K_SEC
        ax.plot(zz.real, zz.imag, estilo, color=col, lw=1.2 if estilo == "-" else 0.9, label=etiqueta)
        tt = t_rel[m]
        for tm, mk in ((CICLOS_FALLA, "s"), (7.2, "^")):
            j = int(np.argmin(abs(tt - tm)))
            ax.plot(zz.real[j], zz.imag[j], mk, color=col, ms=6, mfc="none")

    if VALID:
        for vv in sorted(set(int(x) for x in idx.viento_ms)):
            ids = [i for i in tray if int(idx.loc[idx.id == i, "viento_ms"].iloc[0]) == vv]
            nc = 5
            nf = int(math.ceil(len(ids) / float(nc)))
            fig, axs = plt.subplots(nf, nc, figsize=(4.2 * nc, 3.6 * nf), squeeze=False)
            for ax in axs.flat[len(ids):]:
                ax.axis("off")
            for ax, i in zip(axs.flat, ids):
                tipo, t_rel, z, mod, _, _ = tray[i]
                el = LAZOS[tipo][0] if tipo != "abcg" else "BC"
                marco(ax)
                curva(ax, t_rel, z, el, "-", "r", "%s I de Bera" % el)
                if mod is not None:
                    curva(ax, mod[0], mod[1], el, ":", "k", "%s modelo DFIG" % el)
                fz = [f_ for f_ in filas if f_["id"] == i and f_["rele"] == "DR2'9"][0]
                ax.set_title("%s: Bera %s / modelo %s" % (i, "Z%d" % fz["zona_rep"] if fz["zona_rep"] else "nada",
                             "sin caso" if fz["zona_mod"] == "" else "Z%d" % fz["zona_mod"] if fz["zona_mod"] else "nada"), fontsize=8)
                ax.legend(fontsize=6, loc="upper right")
            fig.suptitle("DR2'9 a %d m/s: corriente de Bera reinyectada (roja) vs modelo con DFIG (negra punteada)" % vv,
                         fontsize=10)
            fig.tight_layout()
            fig.savefig(os.path.join(SALIDA, "fig_rx_validacion_v%02d.png" % vv), dpi=100)
            plt.close(fig)
    elif "pos_loc7_pct" not in idx.columns:
        ids = list(tray)
        fig, axs = plt.subplots(1, len(ids), figsize=(5.5 * len(ids), 4.8), squeeze=False)
        for ax, i in zip(axs[0], ids):
            tipo, t_rel, z, mod, _, _ = tray[i]
            marco(ax)
            for el, col in (("AG", "r"), ("BC", "b")):
                curva(ax, t_rel, z, el, "-", col, "%s reinyeccion" % el)
                if mod is not None:
                    curva(ax, mod[0], mod[1], el, ":", col, "%s modelo DFIG" % el)
            ax.set_title("%s: DR2'9, I de Bera + red del modelo" % i, fontsize=9)
            ax.legend(fontsize=7, loc="upper right", title="[] despeje  ^ 7,2 ciclos", title_fontsize=6)
        fig.suptitle("Trayectorias R-X con la corriente de Bera reinyectada (comparar con Ber23 Fig. 3)", fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_rx_reinyeccion%s.png" % SUF), dpi=130)
        plt.close(fig)

        fig, axs = plt.subplots(2, len(ids), figsize=(5.5 * len(ids), 6), squeeze=False)
        for j, i in enumerate(ids):
            _, _, _, _, Dr, Dm = tray[i]
            t = Dr["t_ciclos"].values
            ax = axs[0][j]
            for f_, col in zip("abc", ("r", "g", "b")):
                ax.plot(t, Dr["Iref_%s" % f_], "-", color=col, lw=2.2, alpha=0.35)
                ax.plot(t, Dr["Iw_%s" % f_], "-", color=col, lw=0.8)
            ax.set_title("%s: Iw medida (fina) sobre la de Bera (gruesa), kA" % i, fontsize=8)
            ax.axvline(0, color="0.5", lw=0.5)
            ax.axvline(CICLOS_FALLA, color="0.5", lw=0.5)
            ax = axs[1][j]
            ax.plot(t, Dr["V2p_a"], "r-", lw=0.9, label="V2p a reinyeccion")
            if Dm is not None:
                ax.plot(Dm["t_ciclos"], Dm["V2p_a"], "k:", lw=0.8, label="V2p a modelo DFIG")
            ax.set_xlabel("ciclos desde la falla")
            ax.set_title("tension en Bus 2', fase a (kV)", fontsize=8)
            ax.legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_senales_reinyeccion%s.png" % SUF), dpi=110)
        plt.close(fig)
    if "pos_loc7_pct" in idx.columns:
        fig, axs = plt.subplots(1, 2, figsize=(13, 5.2))
        cmap = plt.get_cmap("tab10")
        for ax, (tipo, el) in zip(axs, (("abcg", "BC"), ("ag", "AG"))):
            marco(ax)
            for j, r in enumerate(idx[idx.tipo == tipo].itertuples()):
                t_rel, z = tray[r.id][1], tray[r.id][2]
                curva(ax, t_rel, z, el, "-", cmap(j % 10), "loc7 %d %% / comp %d %%" % (r.pos_loc7_pct, r.comp_pct))
            ax.set_title("loc 7 %s: elemento %s de DR2'9 (I de Bera)" % (tipo, el), fontsize=9)
            ax.legend(fontsize=6, loc="upper right")
        fig.tight_layout()
        fig.savefig(os.path.join(SALIDA, "fig_rx_barrido.png"), dpi=130)
        plt.close(fig)
    P("")
    P("figuras en %s" % SALIDA)
except Exception as exc:
    P("sin figuras (%s)" % exc)
P("Listo: %s" % SALIDA)
_f.close()

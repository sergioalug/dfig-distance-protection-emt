# -*- coding: utf-8 -*-
"""
generar_comparativas_visuales.py

Genera dos figuras comparativas de alta resolución:
1. fig_comparativa_trayectorias_sin_zonas.png:
   Trayectorias de impedancia aparente en el plano R-X (sin cajas de zonas),
   enfocadas exclusivamente en la morfología comparativa Bera vs Modelo DFIG.
2. fig_comparativa_corrientes_dataset.png:
   Formas de onda de corriente (pu) en CTw (Bera Dataset vs Modelo DFIG),
   fase por fase y envolventes de secuencia.
"""

import os
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Cargar funciones de filtrado y fasores desde rx_piloto_ninebus.py
AQUI = os.path.dirname(os.path.abspath(__file__))
FUENTE_RX = os.path.join(AQUI, "rx_piloto_ninebus.py")
codigo = open(FUENTE_RX, encoding="utf-8").read()
MARCA = "# ---------------------------------------------------------------- principal"
exec(compile(codigo.split(MARCA)[0], FUENTE_RX, "exec"))

CARP_REP = os.path.join(AQUI, "reinyeccion_ninebus")
CARP_MOD = os.path.join(AQUI, "piloto_ninebus")
SALIDA = AQUI
I_BASE = 200.0 / (math.sqrt(3) * 230.0)  # 0.50204 kA

# ==============================================================================
# 1. GENERACIÓN DE COMPARATIVA DE TRAYECTORIAS R-X (SIN ZONAS)
# ==============================================================================
CASOS_TRAY = [
    ("v11_loc3_ag_k0", "ag", "AG", "Loc 3 (Barra 2') - 1F-T AG"),
    ("v11_loc3_abcg_k0", "abcg", "BC", "Loc 3 (Barra 2') - 3F ABCG"),
    ("v11_loc4_ab_k0", "ab", "AB", "Loc 4 (Línea 2'-9 50%) - 2F AB"),
    ("v11_loc4_abcg_k0", "abcg", "BC", "Loc 4 (Línea 2'-9 50%) - 3F ABCG"),
    ("v11_loc5_ab_k0", "ab", "AB", "Loc 5 (Línea 2'-9 100%) - 2F AB"),
    ("v11_loc5_abcg_k0", "abcg", "BC", "Loc 5 (Línea 2'-9 100%) - 3F ABCG"),
    ("v11_loc7_ag_k0", "ag", "AG", "Loc 7 (Línea 4-9 Fig. 3) - 1F-T AG"),
    ("v11_loc7_abcg_k0", "abcg", "BC", "Loc 7 (Línea 4-9 Fig. 3) - 3F ABCG"),
    ("v11_loc7_ab_k0", "ab", "AB", "Loc 7 (Línea 4-9) - 2F AB"),
    ("v11_loc7_bc_k0", "bc", "BC", "Loc 7 (Línea 4-9) - 2F BC"),
    ("v11_loc8_ag_k0", "ag", "AG", "Loc 8 (Línea 8-9) - 1F-T AG"),
    ("v11_loc8_bc_k0", "bc", "BC", "Loc 8 (Línea 8-9) - 2F BC")
]

fig, axs = plt.subplots(3, 4, figsize=(18, 13))
axs = axs.flatten()

for idx, (cid, tipo, lazo, titulo) in enumerate(CASOS_TRAY):
    ax = axs[idx]
    f_rep = os.path.join(CARP_REP, "rep_%s.csv" % cid)
    f_mod = os.path.join(CARP_MOD, "%s.csv" % cid)
    
    if not (os.path.isfile(f_rep) and os.path.isfile(f_mod)):
        ax.set_title("%s (sin datos)" % cid, fontsize=8)
        continue
    
    Dr = pd.read_csv(f_rep)
    Dm = pd.read_csv(f_mod)
    
    # Calcular impedancias
    t_r = Dr["t_ciclos"].values[::DEC]
    t_m = Dm["t_ciclos"].values[::DEC]
    k_fr = int(np.argmax(t_r >= 0))
    k_fm = int(np.argmax(t_m >= 0))
    
    zr, _ = impedancias(Dr, "V2p", "Iw", "2'-9", k_fr)
    zm, _ = impedancias(Dm, "V2p", "Iw", "2'-9", k_fm)
    
    # Rango de tiempo: desde prefalla hasta despeje + transitorio (t in [-1, 7.5] ciclos)
    mr = (t_r >= -1.0) & (t_r <= 7.5) & np.isfinite(zr[lazo])
    mm = (t_m >= -1.0) & (t_m <= 7.5) & np.isfinite(zm[lazo])
    
    zr_l = zr[lazo][mr] * K_SEC
    zm_l = zm[lazo][mm] * K_SEC
    tr_l = t_r[mr]
    tm_l = t_m[mm]
    
    # Graficar curvas
    ax.plot(zr_l.real, zr_l.imag, "-", color="#d92525", lw=1.8, label="Bera (Dataset reinyectado)", zorder=4)
    ax.plot(zm_l.real, zm_l.imag, "--", color="#1f4e9c", lw=1.6, label="Modelo DFIG (PowerFactory)", zorder=3)
    
    # Marcadores de eventos clave:
    # 1. Inception de falla (t = 0)
    j0_r = np.argmin(np.abs(tr_l - 0.0))
    j0_m = np.argmin(np.abs(tm_l - 0.0))
    ax.plot(zr_l.real[j0_r], zr_l.imag[j0_r], "o", color="#d92525", ms=5, mfc="white", mew=1.5, zorder=5)
    ax.plot(zm_l.real[j0_m], zm_l.imag[j0_m], "s", color="#1f4e9c", ms=5, mfc="white", mew=1.5, zorder=5)
    
    # 2. Despeje de falla (t = 6 ciclos)
    j6_r = np.argmin(np.abs(tr_l - 6.0))
    j6_m = np.argmin(np.abs(tm_l - 6.0))
    ax.plot(zr_l.real[j6_r], zr_l.imag[j6_r], "X", color="#d92525", ms=6, zorder=5)
    ax.plot(zm_l.real[j6_m], zm_l.imag[j6_m], "X", color="#1f4e9c", ms=6, zorder=5)
    
    # 3. Post-despeje (t = 7.2 ciclos, como Bera Fig. 3)
    j7_r = np.argmin(np.abs(tr_l - 7.2))
    j7_m = np.argmin(np.abs(tm_l - 7.2))
    ax.plot(zr_l.real[j7_r], zr_l.imag[j7_r], "^", color="#d92525", ms=6, zorder=5)
    ax.plot(zm_l.real[j7_m], zm_l.imag[j7_m], "^", color="#1f4e9c", ms=6, zorder=5)
    
    # Líneas de referencia de los ejes
    ax.axhline(0, color="gray", lw=0.6, ls=":")
    ax.axvline(0, color="gray", lw=0.6, ls=":")
    
    # Auto-escalado enfocado estrechamente en las curvas
    all_r = np.concatenate([zr_l.real, zm_l.real])
    all_x = np.concatenate([zr_l.imag, zm_l.imag])
    r_min, r_max = np.percentile(all_r, 2), np.percentile(all_r, 98)
    x_min, x_max = np.percentile(all_x, 2), np.percentile(all_x, 98)
    r_pad = max(2.0, 0.25 * (r_max - r_min))
    x_pad = max(2.0, 0.25 * (x_max - x_min))
    
    ax.set_xlim(r_min - r_pad, r_max + r_pad)
    ax.set_ylim(x_min - x_pad, x_max + x_pad)
    
    ax.set_title("%s [%s]" % (titulo, lazo), fontsize=9, fontweight="bold")
    ax.set_xlabel("R (ohm sec)", fontsize=8)
    ax.set_ylabel("X (ohm sec)", fontsize=8)
    ax.grid(True, ls=":", color="#e0e0e0", alpha=0.8)
    ax.tick_params(labelsize=8)
    if idx == 0:
        ax.legend(fontsize=7, loc="upper right", framealpha=0.9)

fig.suptitle("Comparativa de Trayectorias R-X sin Zonas (Relé DR2'9, Viento 11 m/s)\n"
             "Rojo: Corriente de Bera reinyectada | Azul: Modelo DFIG propio | (o/s: inicio t=0, X: despeje 6 cic, ^: t=7.2 cic)",
             fontsize=12, fontweight="bold")
fig.tight_layout()
f_tray_out = os.path.join(SALIDA, "fig_comparativa_trayectorias_sin_zonas.png")
fig.savefig(f_tray_out, dpi=140)
plt.close(fig)
print("[OK] Generada:", f_tray_out)


# ==============================================================================
# 2. GENERACIÓN DE COMPARATIVA DE FORMAS DE ONDA DE CORRIENTE (CONTRASTE DATASET)
# ==============================================================================
CASOS_ONDAS = [
    ("v11_loc3_abcg_k0", "Loc 3 (Barra 2') - Trifásica ABCG (11 m/s)"),
    ("v11_loc4_ab_k0", "Loc 4 (Línea 2'-9 50%) - Bifásica AB (11 m/s)"),
    ("v11_loc5_ab_k0", "Loc 5 (Línea 2'-9 100%) - Bifásica AB (11 m/s)"),
    ("v11_loc7_ag_k0", "Loc 7 (Línea 4-9) - Monofásica AG (11 m/s)"),
    ("v11_loc7_ab_k0", "Loc 7 (Línea 4-9) - Bifásica AB (11 m/s)"),
    ("v11_loc7_bc_k0", "Loc 7 (Línea 4-9) - Bifásica BC (11 m/s)"),
    ("v11_loc7_abg_k0", "Loc 7 (Línea 4-9) - Bifásica Tierra ABG (11 m/s)"),
    ("v11_loc7_abcg_k0", "Loc 7 (Línea 4-9) - Trifásica ABCG (11 m/s)"),
    ("v11_loc8_bc_k0", "Loc 8 (Línea 8-9) - Bifásica BC (11 m/s)")
]

fig2, axs2 = plt.subplots(len(CASOS_ONDAS), 2, figsize=(16, 2.8 * len(CASOS_ONDAS)))

cols_fases = {"a": "#d92525", "b": "#2e7d32", "c": "#1565c0"}
A = np.exp(2j * np.pi / 3)
E128 = np.exp(-2j * np.pi * np.arange(128) / 128)

def calc_sec(D_df):
    out_i1, out_i2, out_t = [], [], []
    xa = D_df["Iref_a" if "Iref_a" in D_df else "Iw_a"].values / I_BASE
    xb = D_df["Iref_b" if "Iref_b" in D_df else "Iw_b"].values / I_BASE
    xc = D_df["Iref_c" if "Iref_c" in D_df else "Iw_c"].values / I_BASE
    tt = D_df["t_ciclos"].values
    for k in range(128, len(tt), 4):
        fa = np.sqrt(2)/128 * np.dot(xa[k-128:k], E128)
        fb = np.sqrt(2)/128 * np.dot(xb[k-128:k], E128)
        fc = np.sqrt(2)/128 * np.dot(xc[k-128:k], E128)
        i1 = abs(fa + A*fb + A*A*fc)/3
        i2 = abs(fa + A*A*fb + A*fc)/3
        out_i1.append(i1)
        out_i2.append(i2)
        out_t.append(tt[k-1])
    return np.array(out_t), np.array(out_i1), np.array(out_i2)

for row, (cid, titulo) in enumerate(CASOS_ONDAS):
    f_rep = os.path.join(CARP_REP, "rep_%s.csv" % cid)
    f_mod = os.path.join(CARP_MOD, "%s.csv" % cid)
    
    if not (os.path.isfile(f_rep) and os.path.isfile(f_mod)):
        continue
    
    Dr = pd.read_csv(f_rep)
    Dm = pd.read_csv(f_mod)
    
    t = Dr["t_ciclos"].values
    m_t = (t >= -2.0) & (t <= 7.0)
    t_sub = t[m_t]
    
    ax_ondas = axs2[row, 0]
    ax_sec = axs2[row, 1]
    
    for f_ in ("a", "b", "c"):
        i_bera = Dr["Iref_%s" % f_].values[m_t] / I_BASE
        i_mod = Dm["Iw_%s" % f_].values[m_t] / I_BASE
        
        ax_ondas.plot(t_sub, i_bera, "-", color=cols_fases[f_], lw=2.4, alpha=0.35,
                      label="Bera %s" % f_.upper() if row == 0 else "")
        ax_ondas.plot(t_sub, i_mod, "-", color=cols_fases[f_], lw=1.1,
                      label="Modelo %s" % f_.upper() if row == 0 else "")
        
    ax_ondas.axvline(0, color="gray", lw=0.7, ls="--")
    ax_ondas.axvline(6, color="gray", lw=0.7, ls="--")
    ax_ondas.set_title("%s : Formas de Onda (pu)" % titulo, fontsize=9, fontweight="bold")
    ax_ondas.set_ylabel("Corriente (pu)", fontsize=8)
    ax_ondas.grid(True, ls=":", alpha=0.7)
    ax_ondas.tick_params(labelsize=8)
    if row == len(CASOS_ONDAS) - 1:
        ax_ondas.set_xlabel("Ciclos desde la falla", fontsize=9)
    if row == 0:
        ax_ondas.legend(fontsize=7, loc="upper right", ncol=3)
        
    tr_s, ir1, ir2 = calc_sec(Dr)
    tm_s, im1, im2 = calc_sec(Dm)
    
    mr_s = (tr_s >= -2.0) & (tr_s <= 7.0)
    mm_s = (tm_s >= -2.0) & (tm_s <= 7.0)
    
    ax_sec.plot(tr_s[mr_s], ir1[mr_s], "-", color="#b71c1c", lw=2.0, alpha=0.5, label="Bera |I1|" if row == 0 else "")
    ax_sec.plot(tm_s[mm_s], im1[mm_s], "--", color="#0d47a1", lw=1.5, label="Modelo |I1|" if row == 0 else "")
    ax_sec.plot(tr_s[mr_s], ir2[mr_s], ":", color="#e65100", lw=2.0, alpha=0.6, label="Bera |I2|" if row == 0 else "")
    ax_sec.plot(tm_s[mm_s], im2[mm_s], "-.", color="#00695c", lw=1.3, label="Modelo |I2|" if row == 0 else "")
    
    ax_sec.axvline(0, color="gray", lw=0.7, ls="--")
    ax_sec.axvline(6, color="gray", lw=0.7, ls="--")
    ax_sec.set_title("Magnitudes de Secuencia |I1| y |I2| (pu eficaz)", fontsize=9, fontweight="bold")
    ax_sec.set_ylabel("Magnitud (pu)", fontsize=8)
    ax_sec.grid(True, ls=":", alpha=0.7)
    ax_sec.tick_params(labelsize=8)
    if row == len(CASOS_ONDAS) - 1:
        ax_sec.set_xlabel("Ciclos desde la falla", fontsize=9)
    if row == 0:
        ax_sec.legend(fontsize=7, loc="upper right", ncol=2)

fig2.suptitle("Contraste de Corrientes en CTw: Dataset de Bera (Gruesa) vs Modelo DFIG Propio (Fina)\n"
              "Incluye todos los tipos de falla en Loc 7 (Línea 4-9 compensada en serie) y comparaciones clave",
              fontsize=12, fontweight="bold")
fig2.tight_layout(rect=[0, 0, 1, 0.975])
f_ondas_out = os.path.join(SALIDA, "fig_comparativa_corrientes_dataset.png")
fig2.savefig(f_ondas_out, dpi=140)
plt.close(fig2)
print("[OK] Generada:", f_ondas_out)


# ==============================================================================
# 3. FIGURA DEDICADA: ANÁLISIS COMPLETO DE LOC 7 (TRAYECTORIAS + ONDAS + SECUENCIAS)
# ==============================================================================
CASOS_LOC7 = [
    ("v11_loc7_ag_k0", "ag", "AG", "Loc 7: Monofásica AG"),
    ("v11_loc7_ab_k0", "ab", "AB", "Loc 7: Bifásica AB"),
    ("v11_loc7_bc_k0", "bc", "BC", "Loc 7: Bifásica BC"),
    ("v11_loc7_abg_k0", "abg", "AB", "Loc 7: Bifásica a Tierra ABG"),
    ("v11_loc7_abcg_k0", "abcg", "BC", "Loc 7: Trifásica ABCG")
]

fig3, axs3 = plt.subplots(len(CASOS_LOC7), 3, figsize=(18, 3.2 * len(CASOS_LOC7)))

for row, (cid, tipo, lazo, tit) in enumerate(CASOS_LOC7):
    f_rep = os.path.join(CARP_REP, "rep_%s.csv" % cid)
    f_mod = os.path.join(CARP_MOD, "%s.csv" % cid)
    
    if not (os.path.isfile(f_rep) and os.path.isfile(f_mod)):
        continue
        
    Dr = pd.read_csv(f_rep)
    Dm = pd.read_csv(f_mod)
    
    # Col 1: Trayectoria R-X
    ax_rx = axs3[row, 0]
    t_r = Dr["t_ciclos"].values[::DEC]
    t_m = Dm["t_ciclos"].values[::DEC]
    k_fr = int(np.argmax(t_r >= 0))
    k_fm = int(np.argmax(t_m >= 0))
    zr, _ = impedancias(Dr, "V2p", "Iw", "2'-9", k_fr)
    zm, _ = impedancias(Dm, "V2p", "Iw", "2'-9", k_fm)
    
    mr = (t_r >= -1.0) & (t_r <= 7.5) & np.isfinite(zr[lazo])
    mm = (t_m >= -1.0) & (t_m <= 7.5) & np.isfinite(zm[lazo])
    zr_l = zr[lazo][mr] * K_SEC
    zm_l = zm[lazo][mm] * K_SEC
    tr_l = t_r[mr]
    tm_l = t_m[mm]
    
    ax_rx.plot(zr_l.real, zr_l.imag, "-", color="#d92525", lw=1.8, label="Bera", zorder=4)
    ax_rx.plot(zm_l.real, zm_l.imag, "--", color="#1f4e9c", lw=1.6, label="Modelo DFIG", zorder=3)
    
    j0_r = np.argmin(np.abs(tr_l - 0.0))
    j0_m = np.argmin(np.abs(tm_l - 0.0))
    ax_rx.plot(zr_l.real[j0_r], zr_l.imag[j0_r], "o", color="#d92525", ms=5, mfc="white", mew=1.5, zorder=5)
    ax_rx.plot(zm_l.real[j0_m], zm_l.imag[j0_m], "s", color="#1f4e9c", ms=5, mfc="white", mew=1.5, zorder=5)
    
    j6_r = np.argmin(np.abs(tr_l - 6.0))
    j6_m = np.argmin(np.abs(tm_l - 6.0))
    ax_rx.plot(zr_l.real[j6_r], zr_l.imag[j6_r], "X", color="#d92525", ms=6, zorder=5)
    ax_rx.plot(zm_l.real[j6_m], zm_l.imag[j6_m], "X", color="#1f4e9c", ms=6, zorder=5)
    
    ax_rx.axhline(0, color="gray", lw=0.6, ls=":")
    ax_rx.axvline(0, color="gray", lw=0.6, ls=":")
    ax_rx.set_title("%s : Trayectoria R-X [%s]" % (tit, lazo), fontsize=9, fontweight="bold")
    ax_rx.set_xlabel("R (ohm sec)", fontsize=8)
    ax_rx.set_ylabel("X (ohm sec)", fontsize=8)
    ax_rx.grid(True, ls=":", alpha=0.7)
    ax_rx.tick_params(labelsize=8)
    if row == 0:
        ax_rx.legend(fontsize=7, loc="upper right")
        
    # Col 2: Formas de onda instantáneas
    ax_w = axs3[row, 1]
    t = Dr["t_ciclos"].values
    m_t = (t >= -2.0) & (t <= 7.0)
    t_sub = t[m_t]
    for f_ in ("a", "b", "c"):
        i_bera = Dr["Iref_%s" % f_].values[m_t] / I_BASE
        i_mod = Dm["Iw_%s" % f_].values[m_t] / I_BASE
        ax_w.plot(t_sub, i_bera, "-", color=cols_fases[f_], lw=2.4, alpha=0.35, label="Bera %s" % f_.upper() if row==0 else "")
        ax_w.plot(t_sub, i_mod, "-", color=cols_fases[f_], lw=1.1, label="Mod %s" % f_.upper() if row==0 else "")
    ax_w.axvline(0, color="gray", lw=0.7, ls="--")
    ax_w.axvline(6, color="gray", lw=0.7, ls="--")
    ax_w.set_title("%s : Formas de Onda (pu)" % tit, fontsize=9, fontweight="bold")
    ax_w.set_ylabel("Corriente (pu)", fontsize=8)
    ax_w.grid(True, ls=":", alpha=0.7)
    ax_w.tick_params(labelsize=8)
    if row == len(CASOS_LOC7) - 1:
        ax_w.set_xlabel("Ciclos desde la falla", fontsize=9)
    if row == 0:
        ax_w.legend(fontsize=7, loc="upper right", ncol=3)
        
    # Col 3: Envolventes de Secuencia
    ax_s = axs3[row, 2]
    tr_s, ir1, ir2 = calc_sec(Dr)
    tm_s, im1, im2 = calc_sec(Dm)
    mr_s = (tr_s >= -2.0) & (tr_s <= 7.0)
    mm_s = (tm_s >= -2.0) & (tm_s <= 7.0)
    
    ax_s.plot(tr_s[mr_s], ir1[mr_s], "-", color="#b71c1c", lw=2.0, alpha=0.5, label="Bera |I1|" if row==0 else "")
    ax_s.plot(tm_s[mm_s], im1[mm_s], "--", color="#0d47a1", lw=1.5, label="Modelo |I1|" if row==0 else "")
    ax_s.plot(tr_s[mr_s], ir2[mr_s], ":", color="#e65100", lw=2.0, alpha=0.6, label="Bera |I2|" if row==0 else "")
    ax_s.plot(tm_s[mm_s], im2[mm_s], "-.", color="#00695c", lw=1.3, label="Modelo |I2|" if row==0 else "")
    ax_s.axvline(0, color="gray", lw=0.7, ls="--")
    ax_s.axvline(6, color="gray", lw=0.7, ls="--")
    ax_s.set_title("Secuencias |I1| e |I2| (pu eficaz)", fontsize=9, fontweight="bold")
    ax_s.set_ylabel("Magnitud (pu)", fontsize=8)
    ax_s.grid(True, ls=":", alpha=0.7)
    ax_s.tick_params(labelsize=8)
    if row == len(CASOS_LOC7) - 1:
        ax_s.set_xlabel("Ciclos desde la falla", fontsize=9)
    if row == 0:
        ax_s.legend(fontsize=7, loc="upper right", ncol=2)

fig3.suptitle("Auditoría Exhaustiva de Loc 7 (Línea 4-9 con Compensación Serie, Viento 11 m/s)\n"
              "Contraste Directo Bera vs Modelo DFIG Propio: R-X, Ondas Instantáneas y Magnitudes de Secuencia",
              fontsize=13, fontweight="bold")
fig3.tight_layout(rect=[0, 0, 1, 0.975])
f_loc7_out = os.path.join(SALIDA, "fig_comparativa_loc7_completo.png")
fig3.savefig(f_loc7_out, dpi=140)
plt.close(fig3)
print("[OK] Generada:", f_loc7_out)


from pathlib import Path
import argparse,json
import numpy as np
import pandas as pd


def table(df):
    # No optional tabulate dependency.
    lines=['| '+' | '.join(map(str,df.columns))+' |','| '+' | '.join(['---']*len(df.columns))+' |']
    return '\n'.join(lines+['| '+' | '.join(map(str,row))+' |' for row in df.itertuples(index=False,name=None)])


def main():
    ap=argparse.ArgumentParser();ap.add_argument('out',type=Path);a=ap.parse_args()
    checks=json.loads((a.out/'comprobacion.json').read_text())
    T=pd.read_csv(a.out/'comparacion_z3.csv');Z=pd.read_csv(a.out/'zona3.csv.gz')
    subset=T[(T.rele=="DR2'9")&(T.psb=='plain')&~T.solo_ambos_estables]
    tab=subset[['red','mode','timer','pares','DFIG','SYNC_EQ','discordantes']]
    stable=T[(T.rele=="DR2'9")&(T.psb=='plain')&T.solo_ambos_estables&(T.timer=='loop')][['red','mode','pares','DFIG','SYNC_EQ','discordantes']]
    # These are element expiries, and no aggregation across relays is called independent evidence.
    no=Z[Z.ventana.isin(['osc','estres','post'])].copy()
    security=no.groupby(['red','familia','ventana','variante','mode'],dropna=False).agg(
        casos_rele=('archivo','size'),vence_comun=('plain_union_vence','sum'),
        vence_lazo=('plain_loop_vence','sum'),vence_lazo_psb=('psb_loop_vence','sum')).reset_index()
    security.to_csv(a.out/'seguridad_z3_por_ventana.csv',index=False)
    swings=security[(security.familia=='F3_OSCILACION')&(security.ventana=='osc')&security.variante.isin(['DFIG','SYNC_EQ'])]
    boundary=Z[(Z.plain_union_vence==1)&(Z.plain_loop_vence==0)]
    boundary[['red','archivo','rele','ventana','mode','plain_union_max_s','plain_loop_max_s']].to_csv(a.out/'union_sin_lazo.csv',index=False)
    text=f'''# Instrumented relay and reprocessed campaigns

Date: 14 October 2026.

## Work completed

Tests and an independent analyzer were added to the repository, in `relay_validation/`. The original models and results were preserved. No new PowerFactory simulations were run.

Coverage: {checks['cases']}. Total element rows: {checks['rows']:,}. Each row identifies network, case, relay, window, direction policy and zone. The 14 terminals were processed; DR2'9 is still excluded in SIN_PARQUE, as in the original.

The 15 controlled tests cover loops, known impedances, residual compensation, direction, frequency deviation, insufficient voltage, continuous timing, loop changes and PSB. This validates those behaviors of the code, not a commercial model nor the full fidelity of the DFIG.

## Parity with the historical processing

{checks['parity_rows']:,} original Zone 2/Zone 3 dwell times per window were compared. Missing historical records: {checks['missing_old']}. Maximum absolute difference: {checks['max_abs_error_s']:.9f} s. Cases outside the rounding tolerance of 0.000501 s: {checks['outside_rounding']}.

The first global trip order is stored separately in `primera_orden_global.csv.gz`. The instrumented processing resets the evaluation at the start of each window; equivalence should not be expected with a historical timer that carries pickup across contiguous windows. The next table measures Zone 3 expiries during the fault, even if another zone expired earlier. They are not first-order rates nor breaker-opening rates.

## Zone 3 backup: DR2'9, exact DFIG/SYNC_EQ pairs

F2/F7, fault geometrically in Zone 3, without PSB. `union` times the OR of the loops; `loop` requires continuity in one loop. The DFIG/SYNC_EQ columns are numbers of cases with expiry, over the same column of pairs.

{table(tab)}

Subpopulation with both members stable according to the existing indicator; per-loop timer, without PSB:

{table(stable)}

## Security during the F3 swing

The following counts are case-relay pairs, not independent physical observations. The initiating fault is excluded and the `osc` window defined by the analyzer is kept, including its guard of 1.5 cycles after clearing.

{table(swings)}

## Interpretation of the alternatives

- `legacy`: original direction, pre-fault memory repeated during the fault.
- `bounded`: memory during three cycles and then the present voltage; requires a polarizing voltage of at least 10% of the pre-fault reference and sufficient current.
- `instant`: present voltage with the same supervision.

The last two are diagnostic sensitivities. The threshold and the duration do not come from the validation of a commercial device. An increase in the number of expiries does not prove an improvement: it may change security or block faults with depressed voltage. The basic PSB is kept without specific fault unblocking during swings, and fault-loop selection still uses the true scenario label.

There are {len(boundary):,} case-relay-window-policy rows with a Zone 3 expiry of the common timer but no expiry in an individual loop. They are not unique cases; the detail is in `union_sin_lazo.csv`. That difference must be resolved with a relay specification, not by choosing the criterion that produces the expected result.

## Physical example and manuscript

`diagnostico_trayectoria.png`, in the parent folder, shows the BC fault at 50% of L8–9, BASE grid, 11 m/s. The same signals produce different timing when the polarization changes. In those two records, keeping the angle of the infeed factor reduces the median residual from 62.70 to 0.70 ohm (DFIG) and from 74.43 to 1.11 ohm (SYNC_EQ). It is a verifiable example, not a validation of all topologies, fault resistances or ground loops.

`D:/Dataset/conference_paper_herramienta_v2_revision.tex` was created, keeping v1. It corrects the complex infeed equation, the scope of the calibration, the causal attribution and several export details. The RMS figures and the figures without regenerated evidence remain explicitly pending. The application compiler confirmed a correct build; that does not replace scientific validation nor confirm the final conference format.

## Reproducibility and remaining steps

`manifiesto.json` records parameters, versions and hashes; `huellas_entradas.csv` identifies each signal; `codigo/` keeps the exact implementation that was run. The four independent batches were checked and merged without duplicated signals. The interrupted serial attempt `reprocesado_v1` is not the final result and must not be used.

Before adopting a relay modification: define an implementable polarization and loop selector, run tests of near-zero voltage, frequency and reverse faults with the chosen reference model, and validate PSB unblocking. Then design a few boundary and infeed tests with documented controls. The 7006 simulations do not need to be regenerated to settle these processing decisions first.
'''
    (a.out/'RESULTADOS.md').write_text(text,encoding='utf-8')
    print('Created',a.out/'RESULTADOS.md')


if __name__=='__main__':main()

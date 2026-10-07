# Dataset Bera consolidado (IEEE 9 barras, parque tipo 3)

Origen: P. K. Bera et al., "Transients in transmission lines connected with DFIG based Wind Farms", IEEE DataPort,
doi 10.21227/a8wa-zw47. Articulo: Bera et al., IEEE TPWRD 39(1), 2024.

## Como leerlo
    import numpy as np, pandas as pd
    E = pd.read_csv("etiquetas.csv")
    X = np.load("senales_limpio.npy", mmap_mode="r")      # (casos, 1766, 3) = ia, ib, ic
    caso = E[(E.conjunto == "limpio") & (E.clase == "falla") & ~E.excluir].iloc[0]
    i_abc = X[caso.fila]                                   # (1766, 3)

## Senales
- Corrientes de fase a, b, c en el CT del lado del parque (CTw). Unidades probables: kA. No hay tensiones.
- 1766 muestras, fs = 7680 Hz (128 por ciclo de 60 Hz), de 10,9 s a 11,13 s. Muestra n -> t = 10,9 s + n / 7680.
- Evento: t_evento_ms = milisegundos desde 10,9 s (fallas: 100 + k*3,333; maniobras: 100 + angulo_pos*0,694, nominal). Vacio en los 144 excluidos del grupo anomalo.
- Para Excel en espanol usar etiquetas_excel.csv (separador ; y coma decimal); etiquetas.csv usa punto decimal.

## Etiquetas (etiquetas.csv)
- conjunto: limpio / ruido20 / ruido30 (fila = posicion en senales_<conjunto>.npy).
- clase: falla / maniobra. evento: falla / cap / load.
- Fallas: tipo (ag, bg, cg, ab, ac, bc, abg, acg, bcg, abcg), tierra, rf_ohm (0,01 / 1 / 10), k (0-5),
  t_evento_ms = 100 + k*3,333, angulo_readme_deg (0-300, etiqueta nominal del README), angulo_real_deg
  (punto de onda real a 60 Hz: 0, 72, 144, 216, 288; k = 5 es 0 grados un ciclo despues), viento_ms (8/9/11/22),
  conexion (YY / YD), ubicacion (1-8), region (inversa 1-3 / interna 4-5 / directa 6-8).
- Maniobras: barra_nombre (6/8/9 en los nombres; el README dice 5/8/9), viento_ms (11/22),
  gen_bus2 (conectado / abierto), grupo_potencia (1/2), potencia_nivel (0 = transitorio mayor, 1),
  angulo_pos (0-24; angulo de maniobra = 15 * angulo_pos grados a 60 Hz; 0 y 24 = mismo punto un ciclo aparte).
- excluir / motivo_exclusion: grupo anomalo 9bus_8ms_loc61 (malla incompleta) y 2 archivos de ruido con nombre roto.
- problema_lectura: vacio si el archivo se leyo con forma 1766 x 3.

## Advertencias
- Las etiquetas de angulo de las FALLAS en el README (0-300 grados) no son angulos a 60 Hz: el paso real es
  3,333 ms (20 ms / 6). Usar angulo_real_deg o t_evento_ms.
- El tipo visto en CTw puede diferir del tipo de falla (desfase del transformador YD).
- Fallas : maniobras = 4,7 : 1 en cada conjunto.
- Escenarios especiales y 39 barras: aun no incluidos (etapas 2 y 3).

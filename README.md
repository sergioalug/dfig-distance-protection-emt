# Protección de distancia con parque DFIG — IEEE 9 barras EMT calibrado contra Ber23

Scripts del trabajo de tesis de magíster *"Distance protection strategy for power transmission lines based on data
analytics"* (Sergio): un sistema IEEE 9 barras con un parque eólico DFIG en PowerFactory 2021 SP2 (EMT, 50 Hz),
calibrado contra el dataset público de Bera et al. (Ber23), y una matriz de casos para evaluar las zonas 1, 2 y 3 y el
bloqueo por oscilación de potencia (PSB) con relés de distancia convencionales.

> Este repositorio contiene **solo código**. No incluye el proyecto de PowerFactory, el dataset de Bera ni los
> resultados (CSV, CSV.gz, PNG, NPY): ver [Datos](#datos-que-no-están-en-el-repositorio).

---

## Modelo

| Elemento | Valor |
|---|---|
| Red | "Nine-bus System" de PowerFactory llevado a 50 Hz y a la numeración de la Fig. 1 de Ber23 (Bus 2', Line 2'-9, capacitor serie en Line 4-9 entre Bus 9 y Bus 9C) |
| Parque | DFIG 100 × 2 MW (template de PowerFactory, PQ Control), T WF 230/33 kV Dyn11 con uk = uk0 = 3 % |
| Calibración (1-oct) | T2 uk0 156,1 % ; MOV en el capacitor C (Xc 42,58 Ω, 2,3 pu: 138,5 kV a 10 kA) ; crowbar por deslizamiento (MaxIrotor 2,5 / tbypass 0,07 s con s < 0, es decir 9, 11 y 22 m/s; bloqueado a 8 m/s) |
| Vientos | 8 / 9 / 11 m/s (22 m/s = 11 m/s en potencia, solo en el piloto). Parque ≈ 54 / 116 / 194 MW ; s = +0,15 / −0,11 / −0,20 |
| Variantes de la matriz | `DFIG` (8, 9, 11 m/s), `SYNC_EQ` (máquina síncrona equivalente con el mismo P y Q), `SIN_PARQUE` |
| Relés | 14 relés en los dos extremos de las 7 líneas (DR2'9 = el relé de Ber23 en CTw). Cuadriláteros (lado izquierdo 110°, techo −10° por el punto de ajuste, blinder resistivo paralelo a la línea con R 62,5 / 104 Ω prim. en Z1 / Z2, direccional −10°), Z1 80 %, Z2 120 %, Z3 = línea + 120 % de la adyacente más larga; Z2 0,3 s, Z3 1,0 s; PSB concéntrico de 3 ciclos |
| Procesamiento | Butterworth 5.º orden 400 Hz, 32 muestras/ciclo, DFT de un ciclo, lazos AG/BG/CG (k0) y AB/BC/CA, direccional con tensión de memoria |

## Estructura

```
proteccion_distancia_dfig_ninebus/
├── README.md
├── requirements.txt           paquetes del Python normal (análisis)
├── .gitignore                 excluye datos y salidas
├── ninebus/                   todos los scripts del Nine-bus (se ejecutan JUNTOS en una misma carpeta)
├── dataset_bera/              exploración y consolidación del dataset de Ber23
└── notebook_revision/         cuaderno de revisión de resultados (Jupyter)
```

`ninebus/` es plano a propósito: varios scripts importan la sección de definiciones de otro que debe estar en la misma
carpeta (`analizar_matriz_z3_ninebus.py`, `rx_mov_ninebus.py`, `rx_reinyeccion_ninebus.py`, `analizar_ctrl_dfig.py` y
`comparar_crowbar8.py` toman zonas, filtro y lazos de `rx_piloto_ninebus.py`) y todos escriben sus resultados en
subcarpetas junto al script. En el PC de trabajo esa carpeta es
`D:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\`.

## Intérpretes

| Marca en el encabezado | Cómo se corre | Notas |
|---|---|---|
| `py -3.9` | `py -3.9 script.py` con **PowerFactory CERRADO** | usa el módulo `powerfactory` de la instalación (Python 3.9 de DIgSILENT); no se instala con pip |
| `python normal` | `python script.py` | numpy, pandas, matplotlib, scipy (`pip install -r requirements.txt`) |

Convenciones de los scripts que escriben en PowerFactory: `DRY_RUN = True` solo lee y muestra el plan; con `False` guardan
antes un respaldo `respaldo_*.json` y `RESTAURAR = True` lo repone. **Ojo**: `ajustar_ninebus_50hz_bera.py`,
`ajustar_ninebus_z0_longitudes.py`, `aplicar_calibracion_ninebus.py`, `probar_mov_ninebus.py` y
`probar_crowbar8_ninebus.py` están versionados con `DRY_RUN = False` (como se corrieron la última vez). Los tres primeros
ya se aplicaron al proyecto: pon `DRY_RUN = True` antes de volver a correrlos.

## Pipeline (orden de ejecución)

### 1. Dataset de Ber23 — `dataset_bera/` (python normal)

| Script | Qué hace |
|---|---|
| `explorar_windfarm_dataset.py` | primer recorrido del dataset (carpetas, formato, 1766 muestras a 7680 Hz) |
| `Explorar_Dataset_WindFarm_Bera_v5.ipynb` | exploración visual por carpeta y tipo de evento |
| `Indice_Maestro_Etapa1.ipynb` | índice maestro de archivos y etiquetas |
| `Consolidar_Dataset_Bera_v2.ipynb` | genera `bera_consolidado\` (etiquetas.csv + senales_*.npy) |
| `Analisis_Dataset_Bera.ipynb` | análisis del dataset consolidado |
| `LEEME_bera_consolidado.md` | formato del dataset consolidado |

### 2. Montaje y validación del Nine-bus — `ninebus/` (py -3.9)

| Orden | Script | Qué hace |
|---|---|---|
| 2.1 | `inventario_9barras_emt.py` | solo lectura: busca proyectos, ejemplos de 9 barras y templates DFIG |
| 2.2 | `ajustar_ninebus_50hz_bera.py` | pasa el "Nine-bus System" a 50 Hz y a la numeración de Ber23 |
| 2.3 | `ajustar_ninebus_z0_longitudes.py` | longitudes y secuencia cero de las líneas (criterio de Ber23) |
| 2.4 | `validar_parque_ninebus.py` | valida el parque DFIG y el capacitor serie montados a mano |
| 2.5 | `validar_ninebus_emt.py` | portones de simulación EMT (objetos temporales, se borran al final) |
| 2.6 | `calibrar_potencia_bera.py` *(python normal)* | potencia por máquina del DFIG para igualar la corriente de prefalla de Bera |
| 2.7 | `escenario_red_ninebus.py` | escenario de red débil / fuerte de Ber23 y SCR en Bus 9 y Bus 2' |

### 3. Calibración contra Ber23 — `ninebus/`

| Orden | Script | Intérprete | Qué hace |
|---|---|---|---|
| 3.1 | `fallas_bera_ninebus.py` (v9) | py -3.9 | fallas equivalentes a casos del dataset y comparación por ciclo (I1, I2, I0) |
| 3.2 | `probar_crowbar_unico_ninebus.py` | py -3.9 | una sola lógica de crowbar para todos los vientos |
| 3.3 | `aplicar_calibracion_ninebus.py` | py -3.9 | deja permanente la calibración (tipos de T WF y T2) |
| 3.4 | `sondear_fuentes_emt.py`, `sondear_dfig_bloques.py` | py -3.9 | solo lectura: fuentes controladas en EMT y bloques DSL del DFIG |
| 3.5 | `probar_loc7_ninebus.py` | py -3.9 | palancas para loc 7 (posición, corriente del parque) |
| 3.6 | `reinyectar_bera_ninebus.py` → `rx_reinyeccion_ninebus.py` | py -3.9 → python | **diagnóstico**: corriente de Bera reinyectada en CTw y su R-X |
| 3.7 | `probar_ctrl_dfig_ninebus.py` → `analizar_ctrl_dfig.py` | py -3.9 → python | variantes del control del DFIG vs zonas con la corriente de Bera |
| 3.8 | `probar_mov_ninebus.py` → `rx_mov_ninebus.py` | py -3.9 → python | sensibilidad del nivel de protección del MOV (se mantiene 2,3 pu) |
| 3.9 | `probar_crowbar8_ninebus.py` → `comparar_crowbar8.py` | py -3.9 → python | crowbar a 8 m/s; componente (1 − s) f0 por ESPRIT contra Bera |

### 4. Piloto calibrado — `ninebus/`

| Orden | Script | Intérprete | Qué hace |
|---|---|---|---|
| 4.1 | `generar_piloto_ninebus.py` | py -3.9 | 8 ubicaciones × 10 tipos × 5 puntos de onda por viento → `piloto_ninebus\` |
| 4.2 | `comparar_matriz_bera.py` | python | errores I1 / I2 / I0 / pico contra Bera → `comparacion_bera\` |
| 4.3 | `rx_piloto_ninebus.py` | python | trayectorias R-X y zonas de DR2'9, R4-9, R8-9 → `rx_piloto\` |
| 4.4 | `generar_comparativas_visuales.py` | python | figuras comparativas modelo vs Bera (trayectorias y corrientes) |

### 5. Matriz Z3 / oscilaciones — `ninebus/`

| Orden | Script | Intérprete | Qué hace |
|---|---|---|---|
| 5.1 | `generar_matriz_z3_ninebus.py` | py -3.9 | ≈ 4700 casos: F1 fallas, F2 Z3 sostenida, F3 oscilación, F4 falla en oscilación, F5-F9 carga, tensión, falla en estrés, contingencia, maniobra; DFIG / SYNC_EQ / SIN_PARQUE → `matriz_z3_ninebus\` |
| 5.2 | `analizar_matriz_z3_ninebus.py` | python | 14 relés, temporizadores y PSB; fases, seguridad, fallas, Z3 de respaldo, PSB, impredecibilidad y estabilidad → `rx_matriz_z3\` (`python analizar_matriz_z3_ninebus.py todo` rehace todo) |

### 6. Revisión — `notebook_revision/` (python normal + Jupyter)

`Revision_NineBus_vs_Ber23.ipynb`: escenarios de viento; mapas de calor de errores contra Ber23; corrientes en CTw
modelo vs Bera (ondas, |I1|, |I2|, I2/I1); R-X del piloto y de la matriz (DFIG vs SYNC_EQ vs SIN_PARQUE); efecto infeed
(K medido vs K aparente); efecto I1/I2; mapas de zonas, Z3 de respaldo, seguridad y estabilidad; impredecibilidad;
oscilaciones y PSB; crowbar a 8 m/s y MOV; comparación cuadrilateral vs mho (mismos alcances); comparación porcentual DFIG vs SYNC_EQ vs SIN_PARQUE (tamaño del efecto pareado); EMD y WST; caracterización del infeed (K complejo, punto de operación, alcance vs carga), Z3 con impedancia compensada y cuantificación temporal del infeed en un caso (corrientes, tensiones, K(t), X aparente vs techo de Z3, temporizador). Abre con una sección **Métodos de cálculo** (fasores, lazos, direccional, geometría de las zonas, zona geométrica, factor de infeed, métricas, EMD/WST). Lee las salidas de los pasos 4 y 5. Ajusta `BASE` y `RAIZ_DATASET` en la
celda de configuración o con las variables de entorno `NB9_BASE` y `NB9_DATASET`. La primera ejecución crea
`revision_cache\` (rasgos por caso, varios minutos). `construir_notebook_revision.py` regenera el cuaderno.

## Documentación

`docs/matriz_fallas_ninebus.html`: la matriz de fallas (familias, ubicaciones, cómo se arman las fallas en PowerFactory), el modelo calibrado, los relés y zonas, la validación con Ber23, los hallazgos, el infeed y los pendientes. Se abre en el navegador.

## Datos que no están en el repositorio

| Qué | Dónde está en el PC de trabajo |
|---|---|
| Dataset de Bera et al., *Transients in transmission lines connected with DFIG based wind farms*, IEEE DataPort, doi [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47) | `D:\Dataset\wind farm data\wind farm data\` |
| Dataset consolidado | `D:\Dataset\bera_consolidado\` |
| Proyecto de PowerFactory "Nine-bus System" calibrado | base de datos de PowerFactory |
| Resultados (`piloto_ninebus\`, `matriz_z3_ninebus\`, `rx_*\`, `comparacion_bera\`, `crowbar8_ninebus\`, `mov_ninebus\`, ...) | junto a los scripts en `Python\3.9\` |

Rutas fijas en el código que hay que cambiar en otro equipo: `PF_DIR` (instalación de PowerFactory), `PROYECTO`
("Nine-bus System"), `RAIZ_DATASET` / `ETIQUETAS` (`D:\Dataset\...`).

## Limitaciones conocidas del modelo

* |I1| del parque en falla 20-40 % menor que en Bera en fallas directas (control del convertidor no publicado en Ber23).
* Loc 7 (Line 4-9, junto al capacitor serie): el MOV supuesto (Bera no lo publica) amortigua la oscilación subsíncrona.
* A 8 m/s Bera muestra una componente persistente a (1 − s) f0 (crowbar sostenido por su convertidor) que el template no
  reproduce: en el modelo decae en menos de un ciclo con cualquier variante del crowbar.

## Fuera de este repositorio

Los scripts del sistema IEEE 39 barras (`dataset_39bus_*.py`, `rele_clasico.py`, `extraer_lazos*.py`, notebooks
`Validacion_Senales_39Bus*` y relacionados) son de la etapa anterior y no forman parte de este pipeline.

## Referencia

P. K. Bera et al., "Transients in transmission lines connected with DFIG based wind farms", dataset, IEEE DataPort,
doi 10.21227/a8wa-zw47; artículo asociado: Bera et al., IEEE Trans. Power Delivery 39(1), 2024 (Ber23 en los scripts).

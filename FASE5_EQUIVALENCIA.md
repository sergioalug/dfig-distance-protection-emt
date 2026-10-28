# Guía de Ejecución: Pruebas de Equivalencia v1.1 (Fase 5)

Este documento contiene los comandos exactos de PowerShell (`py -3.14` y `py -3.9`) para ejecutar la prueba de equivalencia del paso a **v1.1** (etiquetas en inglés con alias de lectura hacia atrás).

---

## 1. Respaldo y Despliegue del Código v1.1

> [!IMPORTANT]
> Haga un respaldo de los scripts `.py` en la carpeta activa de PowerFactory antes de copiar la versión nueva.

```powershell
# 1. Crear carpeta de respaldo para la versión v1.0
New-Item -ItemType Directory -Force "D:\Dataset\pipeline_backup_v1.0"

# 2. Respaldar los archivos .py actuales de PowerFactory
Copy-Item "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\*.py" "D:\Dataset\pipeline_backup_v1.0\"

# 3. Copiar los scripts de pipeline v1.1 (incluyendo labels.py) a la carpeta de PowerFactory
Copy-Item "D:\Dataset\msc_dapds_push\pipeline\*.py" "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\"
```

---

## 2. Migración del Dataset (`migrate_dataset.py`)

Crea la estructura v1.1 en inglés mediante enlaces duros (**hard links**). No consume espacio adicional en disco y preserva intactos los SHA-256 de las ondas del 14-octubre.

```powershell
Set-Location "D:\Dataset\msc_dapds_push"

# Ejecutar migración con verificación de hashes
py -3.14 tools\migrate_dataset.py `
    --src "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9" `
    --dst "D:\Dataset\dataset_v1.1_en" `
    --vocab tools\vocabulary.json `
    --reference "D:\Dataset\bera_consolidado" `
    --mode link `
    --hash
```

**Criterio de aceptación:**
- Debe terminar con `0 problems`.
- Se genera `D:\Dataset\dataset_v1.1_en\migration_map.csv`.

---

## 3. Análisis sobre el Formato Nuevo y Comparación (`compare_outputs.py`)

Ejecuta el analizador sobre la nueva estructura en inglés y compara las salidas contra la línea base v1.0 en español.

```powershell
Set-Location "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9"

# A. Análisis de la campaña base
py -3.14 analyze_event_matrix.py all folder="D:\Dataset\dataset_v1.1_en\campaign_base"

# B. Análisis de las redes variantes
py -3.14 analyze_event_matrix.py all folder="D:\Dataset\dataset_v1.1_en\campaign_networks\WEAK_GRID"
py -3.14 analyze_event_matrix.py all folder="D:\Dataset\dataset_v1.1_en\campaign_networks\G1_DISPLACED"

# C. Comparación tabla a tabla contra la línea base v1.0
Set-Location "D:\Dataset\msc_dapds_push"

py -3.14 tools\compare_outputs.py --dir `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\rx_matriz_z3" `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\relay_results_base" `
    --vocab tools\vocabulary.json

py -3.14 tools\compare_outputs.py --dir `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\rx_matriz_z3_ninebus_red\RED_DEBIL" `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\relay_results_networks\WEAK_GRID" `
    --vocab tools\vocabulary.json

py -3.14 tools\compare_outputs.py --dir `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\rx_matriz_z3_ninebus_red\DESPLAZA" `
    "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9\relay_results_networks\G1_DISPLACED" `
    --vocab tools\vocabulary.json
```

**Criterio de aceptación:**
- Cada archivo CSV comparado (`trips.csv` vs `disparos.csv`, `windows.csv` vs `ventanas.csv`, `phases.csv` vs `fases.csv`) debe dar estado `IDENTICAL`.

---

## 4. Prueba de Alias (Lectura de Datos en Formato Viejo)

Verifica que el código v1.1 lee correctamente carpetas y archivos con nombres en español gracias a `pipeline/labels.py`.

```powershell
Set-Location "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9"

# Ejecutar analizador sobre la carpeta vieja con argumentos en español o inglés
py -3.14 analyze_event_matrix.py all carpeta="matriz_z3_ninebus_red\RED_DEBIL"
```

**Criterio de aceptación:**
- Ejecuta sin errores, detecta `indice_matriz.csv`, lee las ondas con `t_ciclos` y escribe `trips.csv`, `windows.csv`, `phases.csv` normalizados en inglés.

---

## 5. Reprocesado Integral y Comparación de Elementos (`elements.csv.gz`)

Reprocesa en 4 shards y compara con la auditoría de referencia (`D:\Dataset\auditoria_z3_2026-10-14\reprocesado_integral_v1`).

```powershell
Set-Location "D:\Dataset\msc_dapds_push\relay_validation"

# 1. Ejecución en 4 lotes (shards)
py -3.14 reprocess.py --base "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9" --out "D:\Dataset\reproceso_v1.1\shard0" --shard 0 --shards 4
py -3.14 reprocess.py --base "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9" --out "D:\Dataset\reproceso_v1.1\shard1" --shard 1 --shards 4
py -3.14 reprocess.py --base "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9" --out "D:\Dataset\reproceso_v1.1\shard2" --shard 2 --shards 4
py -3.14 reprocess.py --base "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9" --out "D:\Dataset\reproceso_v1.1\shard3" --shard 3 --shards 4

# 2. Unir lotes
py -3.14 merge_batches.py D:\Dataset\reproceso_v1.1\shard* --out D:\Dataset\reproceso_v1.1_completo

# 3. Comparación numérica con el integral original
Set-Location "D:\Dataset\msc_dapds_push"

py -3.14 tools\compare_outputs.py `
    "D:\Dataset\auditoria_z3_2026-10-14\reprocesado_integral_v1\elementos.csv.gz" `
    "D:\Dataset\reproceso_v1.1_completo\elements.csv.gz" `
    --vocab tools\vocabulary.json `
    --keys network_variant,file,relay,window_id,mode,zone
```

**Criterio de aceptación:**
- La comparación de `elements.csv.gz` contra `elementos.csv.gz` da `IDENTICAL` (con tolerancia numérica por defecto).

---

## 6. Verificación Completa del Dataset (G1–G11)

Ejecuta el paquete de verificación v2.0 (criterios certificados v2.0 con umbrales idénticos a v1.10).

```powershell
Set-Location "D:\Dataset\msc_dapds_push\verification"

# 1. Pruebas unitarias de verificación (83 tests)
py -3.14 -m unittest discover -v

# 2. Ejecutar notebook de verificación
jupyter nbconvert --to notebook --execute Verification_Dataset_NineBus.ipynb
```

**Criterio de aceptación:**
- Todos los estados de puertas G1 a G11 dan exactamente el mismo veredicto (`PASSED`, etc.) y el estado global coincide con la línea base v1.x (traducido a `CONFORMING_FOR_SCOPE`).

---

## 7. Prueba en PowerFactory del Generador (Modo TEST)

Confirma que el generador escribe los nuevos nombres de columnas y carpetas (`campaign_base`, `case_index.csv`).

```powershell
Set-Location "d:\Archivos de programa\DigSILENT\PowerFactory 2021 SP2\Python\3.9"

# Verificación de sintaxis estática (sin instanciar PowerFactory ni iniciar el generador)
py -3.9 -m py_compile generate_event_matrix.py
```

Si desea correr una muestra corta de prueba en PowerFactory:
1. En `generate_event_matrix.py`, configure temporalmente `PERFIL = "TEST"`.
2. Ejecute: `py -3.9 generate_event_matrix.py`
3. Verifique que escribe en `campaign_base\_test\` con `case_index.csv` y encabezados en inglés.
4. Borre la carpeta de prueba al finalizar: `Remove-Item -Recurse -Force "campaign_base\_test"` y restaure `PERFIL = "COMPLETO"`.

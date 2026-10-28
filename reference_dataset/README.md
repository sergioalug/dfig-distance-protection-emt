# Reference dataset of Bera et al.

Scripts that explore, label and consolidate the public dataset *"Transients in transmission lines connected with
DFIG based wind farms"* (IEEE DataPort, doi [10.21227/a8wa-zw47](https://doi.org/10.21227/a8wa-zw47)), used as the
published reference for fitting the model and for the agreement checks of the paper. Only the type-3 (DFIG) farm of
the IEEE 9-bus system is used. All files are read only on the original dataset.

| Order | File | Output |
|---|---|---|
| 1 | `explore_reference_dataset.py` | first pass: folders, format, onset detection, MD5 matching (log and CSV) |
| 2 | `label_reference_dataset.ipynb` | `inventario.csv`, `etiquetas_tipo.csv`, `etiquetas_completas_9bus_tipo3.csv` (fault type by content, Rf and inception order) |
| 3 | `build_master_index.ipynb` | `indice_maestro_etapa1.csv` (faults, switching events, noise sets) |
| 4 | `consolidate_reference_dataset.ipynb` | `bera_consolidado/`: `etiquetas.csv`, `senales_limpio.npy`, `senales_ruido20.npy`, `senales_ruido30.npy`, `README.md` |

Set `RAIZ` (unzipped dataset), `SALIDAS` (outputs of steps 1-3) and `DESTINO` (consolidated set) in the first cell of
each notebook. Output file and column names are kept in Spanish because the pipeline reads them;
`docs/data_dictionary.md` gives their meaning. The notebooks are published without outputs.

Main findings used later in the pipeline:

- 1766 samples per record at 7680 Hz (128 per 60 Hz cycle), from 10.9 to 11.13 s; currents at CTw only.
- The fault-type labels come from the authors' classification folder by identical content (MD5).
- The inception step between the six "angles" is 20 ms / 6 = 3.333 ms, not the 2.778 ms implied by the README;
  `angulo_real_deg` and `t_evento_ms` give the actual point on wave.
- A group of 144 runs (`9bus_8ms_loc61`) has an incomplete grid and is flagged `excluir = True`.

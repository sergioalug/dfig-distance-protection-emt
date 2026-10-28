# Provenance of the English version

The scripts were written and run in Spanish; the paper results were produced with those files. For this release they
were translated with a tool that edits only comments, docstrings, messages and file-name literals, using exact
source spans, and then checks that the syntax tree of each English file is identical to that of the original once
string constants are blanked (module renames in `import` lines allowed).

- `translation_map.json`: one entry per file with the original name and path (branch `archive/es-2026-10`), the
  English path and the SHA-256 of both.
- `tools/check_translation.py --original <checkout of archive/es-2026-10>` repeats the check.

What was **not** translated, because the code or the records depend on it: data file and folder names
(`matriz_z3_ninebus`, `indice_matriz.csv`, ...), index columns and categorical values (`F1_FALLA`, `SIN_PARQUE`,
`falla`, ...), PowerFactory object names, settings keywords (`PERFIL`, `DRY_RUN`, `RESTAURAR`, `PRUEBA`, `COMPLETO`),
command-line keywords (`todo`, `carpeta=`), relay verdicts, gate state codes and the pre-registered verification
criteria (`verification/criterios_certificacion.json` and its history). Internal identifiers (variable and function
names) were kept. `docs/data_dictionary.md` gives the English meaning of the data labels.

## Deliberate code changes

Two files differ from the original beyond the translation; both changes are needed to run the verification with the
English file names and do not alter any result or criterion:

1. `verification/checks.py` (v1.10): gate G8 compares the sources recorded in the manifest of the integral
   reprocessing (14 October 2026) with the files on disk. It now accepts, for each source, either the original file or
   its English translation recorded in `translation_map.json` (functions `mapa_traduccion`, `fuente_equivalente`,
   `huellas_canonicas`), and compares the hashes of a new reprocessing after mapping English hashes back to the
   originals. The package paths of the criteria were renamed accordingly (criteria v1.10, no threshold changes).
2. `verification/generate_validation_runs.py` (v1.10): `SHA_GENERADOR` accepts both the original campaign generator
   (`generar_matriz_z3_ninebus.py`, SHA-256 `27bff7f1…`) and its English translation (`generate_event_matrix.py`).

## Other notes

- The notebooks of `reference_dataset/` are published without outputs; their code cells are checked like the scripts.
- `consolidate_reference_dataset.ipynb` writes the dataset description as `README.md` (originally `LEEME.md`, in
  Spanish).
- Log and output file names of the setup scripts follow the English script names (for example
  `fit_crowbar_rule.txt`); backup files were renamed (`wind_farm_backup.json` instead of
  `respaldo_validar_parque.json`). The campaign outputs keep their original names.
- `verification/PACKAGE_MANIFEST.json` was regenerated for the English package (v1.10).

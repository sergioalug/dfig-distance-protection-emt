# PowerFactory project

`Nine-bus System.pfd` is the DIgSILENT PowerFactory 2021 SP2 project used to generate the records published at
doi [10.5281/zenodo.23867933](https://doi.org/10.5281/zenodo.23867933). It contains the adapted nine-bus system
(50 Hz), the 100 × 2 MW DFIG farm on line 2'-9, the series capacitor with MOV on line 4-9 and the fitted parameters.

**Import:** in PowerFactory, *File → Import → Data (\*.pfd; \*.dz; \*.dzs)*. The scripts in `pipeline/` activate the
project by its name, `PROYECTO = "Nine-bus System"`; change that constant if the project is renamed.

**Source contexts:** the project holds the DFIG case. The synchronous equivalent (`SYNC_EQ`) and the case without the
farm (`NO_FARM`) are built by `pipeline/generate_event_matrix.py` and `pipeline/generate_network_variants.py` at run
time, and the project is restored at the end of each run.

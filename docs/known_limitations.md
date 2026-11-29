# Known limitations

These boundaries govern how the records and the reference relay should be interpreted. Items 1-4 and the note on the 2-s
records are stated in the paper; items 5-8 come from the quality control carried out after the campaign.

1. **Crowbar rule is a fitted assumption.** The converter controls of the reference model are not published. The
   crowbar acts for 70 ms in supersynchronous operation only (9 and 11 m/s), with a raised threshold in subsynchronous
   operation (8 m/s); this rule was fitted to the reference dataset (`pipeline/fit_crowbar_rule.py`) and is declared as an
   assumption.
2. **Agreement with the reference is not independent validation.** The reference dataset also informed the fitting
   (`compare_faults_with_reference.py`, `fit_crowbar_rule.py`), so the comparison calibrates the model but does not
   validate the unpublished converter controls. The correlations of the paper use the 236 pilot cases at 8, 9 and
   11 m/s; the pilot also holds the 22 m/s cases, which repeat the 11 m/s operating point. All pilot cases are
   re-simulations aligned with the point on wave of the reference records.
3. **Label-based loop selection.** The reference relay selects the fault loops and windows from the event label. An
   autonomous strategy must also detect the event onset and the faulted phases before an end-to-end comparison.
4. **Memory polarization.** The directional element is polarized with the pre-fault memory voltage. During 1.2-s
   faults the voltage of the synchronous generator drifts by up to 160° from that memory, so Zone-3 coverage is
   assessed from the apparent impedance rather than from operating times.
5. **Fixed inception instant per operating point.** In the campaign the fault starts at a fixed instant per wind
   speed (F1: 0.3114-0.3121 s), about 66-75° of Ia later than in the reference records. The magnitude of the
   positive-sequence current of three-phase faults does not depend on it; for unbalanced faults near the farm with
   crowbar operation the per-cycle magnitudes can differ by up to about 20 percentage points from a run aligned with
   the reference.
6. **Three-phase faults near the farm.** In the first cycle of three-phase faults close to the farm, |I1| is about
   1.7 times the reference, because the aperiodic component decays in 20-25 ms in the model against about 100 ms in
   the reference. A recalibration of the crowbar resistance improved these faults but degraded unbalanced faults and
   was not adopted.
7. **Slip of the operating points.** The model slips (+0.15, −0.11, −0.20 at 8, 9 and 11 m/s) differ from those
   reported for the reference (+0.2, ≈0, −0.2).
8. **Frequency.** The model runs at 50 Hz and the reference at 60 Hz; comparisons with the reference are made per
   cycle.

Other scope limits:

- Bera *et al.* do not publish the MOV of the series capacitor; a typical characteristic (protection level 2.3 p.u.)
  was assumed.
- The 2-s records hold only two or three swing cycles, too few to characterize the swing-mode shift reported with
  DFIG integration.
- The verification package checks the published records and their processing; it does not validate the physical
  model of the grid, DFIG and crowbar, nor protection performance against a defined obligation.
- The Zone-3 backup population depends on the backup obligation: faults two lines away never enter Zone 3 with
  either source, faults on line 4-9 beyond the series capacitor rarely do, and the adjacent line 8-9 is the case
  discussed in the paper.

## Findings of the dataset verification (v1.1.1 run, 28 Oct 2026)

The criteria of the gates in `verification/` were fixed before the run. The cases that fall outside a criterion, and
their causes, are listed below.

- **G3, 60 of 7006 records.** These are no-farm cases with the fault at loc1/loc2, on the farm side of line 2'-9. Without
  the farm these faults carry no current, so the label describes an event with no effect. This is a design defect:
  the cases must be excluded or relabeled before data-driven use. G11 confirms the absence of current by KCL.
- **G4a, 16 of 240 cases at DR2'9, with errors up to 49 %.** All occur in DFIG operation with the crowbar (9 and 11 m/s).
  The 50 Hz DFT meets the rotor-speed current, as in item 1. Grid-fed terminals stay within 1.99 %.
- **G4b, 5 of 84 infeed cases, with errors up to 5.9 %.** All are synchronous-generator F2 faults. The error grows
  with time because of frequency drift during the 1.2 s fault, as in item 4.
- **G5, convergence with respect to the EMT step.** The apparent impedance at the farm-line relays (DR2'9, R9-2') with
  the DFIG is not converged to 1 % at the production step, nor between /2 and /4. The differences reach 5.6 % of the
  Zone-3 reach. Zone decisions and pickup are the same in all comparisons, and the synchronous generator converges.
  The sensitivity comes from the DFIG model: control, crowbar and threshold detection.
- **G10b, 23 of 7378 fault locations above 3 %, with a maximum of 7.1 %.** The two-ended estimator does not fit two
  regimes:
  - 14 cases are faults during swings in the weak grid with the synchronous generator, at off-nominal frequency;
  - 9 cases are F2 faults on line 4-9 with R_f of 10 and 50 Ω, where the line shunt is neglected.

  None of these errors is of the size a labeling error would produce.

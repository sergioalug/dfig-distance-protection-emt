# Known limitations

These boundaries govern how the records and the reference relay should be interpreted. Items 1-4 are stated in the
paper; items 5-8 come from the quality control carried out after the campaign.

1. **Crowbar rule is a fitted assumption.** The converter controls of the reference model are not published. The
   crowbar acts for 70 ms in supersynchronous operation (9 and 11 m/s) and does not fire in subsynchronous operation
   (8 m/s); this rule was fitted to the reference dataset (`pipeline/fit_crowbar_rule.py`) and is declared as an
   assumption.
2. **Agreement with the reference is not independent validation.** The reference dataset also informed the fitting
   (`compare_faults_with_reference.py`, `fit_crowbar_rule.py`). The 316 pilot cases used for the correlations are
   re-simulations aligned with the point on wave of the reference records.
3. **Label-based loop selection.** The reference relay selects the fault loops and windows from the event label. An
   autonomous strategy must also detect the event onset and the faulted phases before an end-to-end comparison.
4. **Memory polarization.** The directional element is polarized with the pre-fault memory voltage. During 1.2-s
   faults the voltage of the synchronous equivalent drifts by up to 160° from that memory, so Zone-3 coverage is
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
- The 2-s records hold only two to three swing cycles, so the faster DFIG swing mode reported in the literature is
  inconclusive.
- The verification package checks the published records and their processing; it does not validate the physical
  model of the grid, DFIG and crowbar, nor protection performance against a defined obligation.
- The Zone-3 backup population depends on the backup obligation: faults two lines away never enter Zone 3 with
  either source, faults on line 4-9 beyond the series capacitor rarely do, and the adjacent line 8-9 is the case
  discussed in the paper.

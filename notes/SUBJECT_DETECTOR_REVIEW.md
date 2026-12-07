# Subject detector review — December 7, 2026

Reviewed the release commits `39926ce`, `b327662`, `a2e47db` and `753eb88`,
training/generation/evaluation tools, and upstream bird AF at full commit
`4219f346ab150dad02ee51d987ccdcd9a607865f`.

## Findings and implemented improvements

The fixed-point work is a useful foundation. Rebuilt upstream's C inference
locally and compared each released drop-in header against NumPy and float64
PyTorch on 64 synthetic frames with varied tile origins. All output cells and
picks matched for birds, people and animals. Header round trips matched too;
the float32 training twin also had zero differing cells on these fixtures.
This verifies arithmetic on those inputs, not detection accuracy or camera speed.

Evaluation was CUDA-only, including unconditional CUDA initialization before
argument parsing. Training/evaluation, replay, final export and the exactness
check now select CPU when CUDA is absent, with an explicit device override.

Model-selection and test independence was not enforced: `gen.py val` reused the
same photo pool regardless of crop seed. The research note explicitly describes
different crops/scales, which alone do not establish photo-disjoint evaluation.
The historical generation manifests/data are not in this checkout, so this
review cannot establish the overlap in the published experiment or replace its
reported accuracy. Added deterministic photo partitions, including backgrounds,
source manifests and a final-export overlap check. Retraining/re-evaluation is
needed before making new accuracy claims.

Calibration had duplicated threshold code and either failed obscurely or used
a fallback gate when no negatives were available. A shared integer-score helper
now rejects missing calibration negatives and invalid rates, handles the 100%
endpoint, and tests tied scores against the inclusive camera comparison. Normal
interior-rate behavior is preserved.

Generation now refuses nonempty output directories to protect previous samples.
Tests exercise source partitions across roots, background overlap, actual
synthetic generation, overwrite protection, CPU inference for all three models,
and replay's first-lock and gate behavior.

## Next training experiment

1. Inventory the V100 server's existing datasets, checkpoints and PyTorch/CUDA
   build without disturbing other jobs. Check V100 (sm_70) support and available
   GPU memory before changing the existing 11% memory cap or batch size.
2. Audit source-photo overlap across training/validation/selection/test,
   including backgrounds and duplicate content. Keep a final source-disjoint
   test set untouched while choosing checkpoints and gates. Different crops of
   one photo are correlated; uncertainty should be grouped by source photo.
3. Re-evaluate current released weights at selection-calibrated gates. Preserve
   the test-calibrated curve as a separate diagnostic and save raw predictions,
   manifests, configuration and checkpoint hashes with each result.
4. Compare the same-size baseline against hard-negative mining and teacher
   distillation from the wider model, with multiple seeds and the same data
   budget. These are proposed experiments, not measured improvements. Start
   with birds; isolate animal subgroups rather than assuming one score captures
   all 54 species equally well.
5. Collect original-Z7 face frames and time inference before choosing a wider
   model or AF integration. Static synthetic replay does not measure motion,
   occlusion, temporal false locks, autofocus behavior or the domain gap.

No weights or published accuracy tables were changed. No camera operations or
server training jobs were performed in this review.

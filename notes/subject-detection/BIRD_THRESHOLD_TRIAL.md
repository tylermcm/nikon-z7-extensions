# Direct bird threshold trial

The white rectangles in the visual review are provisional reference annotations,
not detector predictions. Amber dashed boxes are diagnostic model candidates
that did not pass the gate; cyan boxes are accepted predictions. A no-lock frame
can contain a correctly localized rejected candidate or an off-head candidate.
The user's initial impression that all no-lock frames were correct was clarified
as a color-legend misunderstanding; it is not annotation acceptance or evidence
of 100% localization accuracy.

Replayed all saved direct-model tile candidates against the same frozen labels,
including the 45 visually reviewed bird-free frames. This is an exposed
**development** sweep, not independent calibration/test validation.

| Gate | Correct / 46 | Wrong / 46 | No accepted lock / 46 | False locks / 45 |
| --- | ---: | ---: | ---: | ---: |
| −250, released | 17 | 2 | 27 | 1 |
| −275 | 18 | 2 | 26 | 1 |
| −300, trial | 20 | 1 | 25 | 1 |
| −350 | 21 | 2 | 23 | 4 |
| −450 | 25 | 4 | 17 | 7 |
| −500 | 27 | 3 | 16 | 10 |
| −800 | 23 | 20 | 3 | 30 |

At −300, newly correct frames are #4 (previously a wrong wing lock), #115 and
#128 (previously no accepted lock). No previously correct lock is lost. The
existing ant false lock remains. The first passing tile wins, so lowering the
gate can change which candidate wins; correct counts need not increase
monotonically. Very low gates accept earlier off-head candidates and background.

A trial header at `.private/bird-gate-trial-300-01/bird_gate_-300.h` preserves
all numeric weights and layer declarations exactly and changes the gate/comment
only. Released headers remain unchanged. Artifacts in that directory include
`report.json`, `all-boundaries.json`, updated `predictions.jsonl`, and a new
`review/review.html` and comparison PDF. Upstream and hybrid predictions retain
their original gates in this direct-only trial. The trial header is not camera
validated or independently validated on fresh photos.

Reproduce with `tools/z7det/threshold_sweep.py --predictions
 tools/z7det/review/larger-spike-predictions.jsonl --data
 .private/bird-spike-corpus-01/frames --weights tools/z7det/models/bird_dropin.h
 --out NEW_DIR --gate -300` (join the arguments into one command).

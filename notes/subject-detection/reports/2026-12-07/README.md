# Portable bird AF evidence

Start with the [consolidated report](../../AF_RESEARCH_REPORT.md).

- [Training comparison PDF](training-comparison.pdf): all 11 user-reviewed photos,
  original/selected confidence-only/full-network control, fixed gate −250.
- [Initial three-model PDF](initial-three-model-comparison.pdf): 58 positive/false-lock cases.
- [Original offline gallery](initial-review.html) and [−300 trial gallery](threshold-minus300-review.html): download HTML and open locally; images are embedded.
- [Images](images/), [machine-readable metrics/reviews](metrics/), [logs](logs/),
  and [experimental model headers](models/).

White boxes are provisional reference labels. Amber dashed boxes are rejected
model candidates. Cyan boxes are accepted detections. User visual judgments are
separate from the frozen annotation/tolerance metrics. Every training candidate
is experimental; released headers are unchanged.

Photos in these artifacts come from the freshly checked CC0 iNaturalist collection.
See the [source/credit manifest](../../../../tools/z7det/review/larger-spike-manifest.jsonl)
and [API photo-license evidence](metrics/photo-license-evidence.jsonl). Metadata
compilation credit: Bird Human Picks / Ivan (flychicken067), CC BY 4.0. Overlay and
training-script licenses do not replace source-photo or trained-model data terms.

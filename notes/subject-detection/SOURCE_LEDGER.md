# Source ledger and collection status

## Downloaded protocol examples

[Manifest](../../tools/z7det/review/local-pilot.jsonl): four source images, all
recorded as CC0 in scikit-image v0.25.2's dataset documentation. Local image
bytes match the published SHA-256 registry. Images are kept under the ignored
`.private/z7det-review/images/`; they are not added to Git.

| Source | Documented credit | Evidence | Role |
| --- | --- | --- | --- |
| Golden eagle | Dayane Machado | scikit-image `eagle()` documents photographer's CC0 dedication; exact data object pinned below | One provisional oblique head annotation; captive setting visible |
| Grass | linolafett | scikit-image `grass()` links the source and CC0 terms | Texture negative, single primary inspection |
| Gravel | CC0Textures / ambientCG | scikit-image `gravel()` links the source and CC0 terms | Texture negative, single primary inspection |
| Brick | CC0Textures / ambientCG | scikit-image `brick()` links the source and CC0 terms | Texture negative, single primary inspection |

Evidence:

- [scikit-image source documentation, v0.25.2](https://github.com/scikit-image/scikit-image/blob/v0.25.2/skimage/data/_fetchers.py)
- [Published file-hash registry](https://github.com/scikit-image/scikit-image/blob/v0.25.2/skimage/data/_registry.py)
- [Pinned eagle image](https://gitlab.com/scikit-image/data/-/raw/1e4f62ac31ba4553d176d4473a5967ad1b076d62/eagle.png)

The starter's `rights_status` is `documented_upstream`, not the stronger
`verified` promotion state. Its head-neck boundary needs independent review.
It is exposed calibration material and must remain outside the final blind test.
Three textures do not represent operational bird-negative scenes.

## Pending candidate catalogue

[143 CC0-recorded candidates](../../tools/z7det/review/bird-candidates.jsonl),
54 families. The upstream index has 1,049 species total; we selected only its
143 entries whose photo license field says `CC0`.

- Source: [Bird Human Picks by Ivan / flychicken067](https://github.com/flychicken067/bird-human-picks).
- Pinned revision: `906ab2b9764bd538650afa53707e9e998aa01f69`.
- [Pinned metadata](https://github.com/flychicken067/bird-human-picks/blob/906ab2b9764bd538650afa53707e9e998aa01f69/data/species.json).
- Metadata bytes SHA-256: `f77cb5235b0a9fd0a2467b8009a64208bc1e2e7aad772c7eb8b4d213ea09bbfc`.
- Compilation attribution: Bird Human Picks / Ivan (flychicken067), CC BY 4.0.
  Each photo retains its own license; the project code's MIT license is separate.
- Original iNaturalist photo and observation links and photographer profiles are
  retained per candidate. The index reports species-identification evidence;
  that is not evidence of head-label quality.
- Important upstream caveat: its data README says it did not check individual
  original pages to verify versions for non-CC0 license URLs. Those entries were
  not selected for this first catalogue.
- None of these 143 photo files has been downloaded here. None has local head
  annotations, original-source rights verification, independent reviews or
  training-overlap clearance. All remain `review_only` candidates.

Direct image/API retrieval was denied by the managed outbound policy. A saved
configuration draft adds `api.inaturalist.org`, `www.inaturalist.org`, and
`inaturalist-open-data.s3.amazonaws.com`. Saving a draft does not apply access.
Apply/review the settings and retry before claiming the image source works.
Publish after review if these changes should persist to future environments.

## Other sources researched, not imported

- [NABirds face-label derivative](https://github.com/Rice-Field/NABirds): its
  README describes geometry-derived face boxes and about 334 corrected labels,
  with more errors potentially remaining. This is useful corroboration that
  keypoint-to-head conversion needs auditing, not a clean independent source of
  manually drawn head ground truth. Original photo terms and overlap need checks.
- [VLM4Bio](https://github.com/Imageomics/VLM4Bio): its bird paths and research
  documentation show CUB-style images. Do not treat repackaging as new,
  independent bird imagery. No photos imported.
- Wikimedia Commons and the iNaturalist API were attempted, but the network
  route denied access. No unverified scraped gallery or repository code license
  was used to fill missing photo rights.

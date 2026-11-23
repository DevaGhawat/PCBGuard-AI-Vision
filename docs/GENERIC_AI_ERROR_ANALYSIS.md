# Where generic AI suggestions need human review

**Recommendation: add non-destructive conflict warnings.** Two pairs of nearly identical boxes carried competing labels. Each pair contained one correct proposal and one false positive against the saved labels. Higher confidence picked the correct Cat in one pair and the incorrect Cup in the other. Showing both gives the annotator a decision to make. Automatically discarding the lower-confidence proposal lost a correctly localized Bottle.

This is an exploratory, post-hoc analysis of the 15-image pilot. It evaluates a possible review policy offline. Human review time, warning burden in ordinary use and performance on independent projects remain unmeasured.

## Baseline and exploratory comparison

Replaying all 33 saved predictions against all 25 annotations in the three original COCO ZIPs reproduced every TP, FP, matched GT ID, match IoU and missed ID. The scorer uses decreasing confidence, same-class one-to-one matching to the highest remaining IoU ≥ 0.50, and the pilot's original tie handling. All proposals passed the original confidence cutoff of 0.25. No new inference was needed. [Frozen pilot protocol and input hashes](OPEN_VOCABULARY_PILOT.md)

Both exploratory policies use just the predictions within one image. A conflict is a pair with different predicted category IDs and **proposal-to-proposal IoU ≥ 0.85**. This cutoff describes nearly coincident extents. It was chosen after inspecting the pilot, without a threshold sweep. The warning marks both members. Suppression processes proposals in descending confidence (earlier saved proposal rank wins a tie) and drops a proposal only if it conflicts with an already retained proposal. Filtered proposals are then matched afresh against the original labels.

| Policy | Proposals | TP | FP | FN | Precision | Recall | Micro-F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Frozen suggestions | 33 | 22 | 11 | 3 | 0.6667 | 0.8800 | 0.7586 |
| A · Flag both labels | 33 | 22 | 11 | 3 | 0.6667 | 0.8800 | 0.7586 |
| B · Suppress lower confidence | 31 | 21 | 10 | 4 | 0.6774 | 0.8400 | 0.7500 |

Of 45 within-image proposal pairs, two triggered warnings. Both contained a scored error (2/2 pairs). Four proposals were flagged (2 TP and 2 FP), covering 2/11 FPs. The detector itself behaved identically under A. B removed Animals 2 P3 (Dog FP, confidence 0.5523, versus Cat TP at 0.6029) and Indoor 5 P2 (Bottle TP, 0.3503, versus Cup FP at 0.4376). B missed the labeled bottle even though its proposal overlapped that GT at 0.991 IoU. These two examples give little basis for estimating a future warning's precision or time savings.

## Review of all 11 false positives

FP is the frozen score relative to the archive. The primary categories below are exclusive. Apply these rules **in order**, then retain alternative interpretations in the review notes.

1. **Same-class duplicate** if maximum same-class GT IoU ≥ 0.50. For a frozen FP, any such target was already claimed.
2. **Conflicting class** if the proposal belongs to a cross-class warning pair as defined above.
3. **Localization** if maximum same-class GT IoU is in [0.25, 0.50). This descriptive geometry band alone cannot establish which physical instance a proposal depicts.
4. **Possible missing/ambiguous GT** if inspection of the remaining crop and its surroundings shows a plausible unboxed instance or an ambiguous group of instances of the proposed class. Five explicit proposal IDs and their observations are recorded in the script. This is a visual judgment, reproducible as a recorded adjudication; it does not establish five missing objects.
5. **Unmatched background** for a remaining reviewed crop without an identifiable instance of the proposed class.

P numbers are one-based ranks in the saved per-image prediction list. “Same” and “Other” are maximum IoUs against any GT of the predicted class or any different class, respectively. A zero includes the case where there are no candidates. The CSV retains full precision and the corresponding IDs for positive overlaps.

| Image / proposal | Label | Confidence | Same | Other | Primary category and visual finding |
|---|---|---:|---:|---:|---|
| Animals 2 / P3 | Dog | .5523 | .0000 | .7780 | **Conflict.** Covers the black cat. IoU with the matched Cat proposal is .9930. The dog is elsewhere. |
| Animals 3 / P2 | Dog | .5386 | .0000 | .0000 | **Possible omission.** Brown dog at the curb, away from the single labeled foreground dog. |
| Animals 3 / P3 | Dog | .3504 | .0000 | .0000 | **Background.** Seated person's legs and shoes. No distinct dog is identifiable in this region. |
| Animals 3 / P4 | Dog | .2523 | .0000 | .0000 | **Possible omission/grouping.** Spans two curbside dogs. IoU .4297 with P2; treating both as clean single-object boxes would be misleading. |
| Indoor 5 / P1 | Cup | .4376 | .0000 | .9807 | **Conflict.** The same handled vessel is labeled Bottle. IoU with the Bottle proposal is .9894. Class convention matters here. |
| Street 2 / P3 | Car | .2754 | .4003 | .0000 | **Localization.** Partial overlap with the claimed foreground car. A light vehicle behind the blue pickup also makes instance identity ambiguous. |
| Street 3 / P2 | Car | .5790 | .0075 | .0000 | **Possible omission.** Separate light-colored vehicle behind the labeled foreground car. |
| Street 3 / P3 | Car | .2906 | .0000 | .0000 | **Possible omission.** A vehicle is visible behind the tree and foliage. |
| Street 4 / P2 | Person | .6463 | .6619 | .1008 | **Duplicate.** Another box on the cyclist already matched by P1. Their proposal IoU is .6659. |
| Street 4 / P7 | Car | .2771 | .0000 | .0000 | **Possible omission/ambiguity.** Distant vehicle-like front. Blur limits identification. |
| Street 4 / P8 | Person | .2519 | .3963 | .0000 | **Localization.** Shifted relative to the claimed G13 box. Overlaps P6 at .5116. An adjacent figure could also explain this proposal. |

Totals are **1 duplicate, 2 conflicts, 2 localization cases, 1 background case and 5 possible omissions or ambiguities**. None of the visual judgments entered the policy or changed the original labels.

## The three missed objects

All three are cars in the background queue of Street 4, a 1920 × 1280 image. The approximate dimensions at model scale use the 640/1920 resize ratio, before padding. Areas and IoUs below use original pixels.

| GT ID | Width × height (px) | Area (px²) | At model scale (px) | Best same-class proposal IoU | Likely explanation |
|---|---:|---:|---:|---:|---|
| G9 | 48.13 × 45.47 | 2188.64 | 16.04 × 15.16 | .0676 with P5 | Dark/red car next to G8. P5 principally covers G8, with only slight overlap into G9. |
| G10 | 57.49 × 54.84 | 3152.43 | 19.16 × 18.28 | .0000 | Light car partly obscured in the queue. No saved proposal intersects its GT. |
| G11 | 45.46 × 40.12 | 1823.87 | 15.15 × 13.37 | .0000 | Smallest of the three, near a yellow obstruction. No saved proposal intersects its GT. |

No different-class proposal overlapped any of these three boxes. Small apparent size, blur and crowding are plausible contributors. Saved post-NMS results cannot distinguish failure to generate a candidate from removal by the confidence cutoff or NMS. Neither review strategy can supply these missing boxes; the annotator still needs manual drawing.

## Reproduction and private evidence

From the repository root, using the existing training Python environment and a **new** output directory:

```powershell
.\.venv\training\Scripts\python.exe scripts/analyze_world_errors.py --exports 'C:/Users/Deva/Documents/PCBGuard-Evaluation-Private/exports' --out reports/world-error-analysis/review-01
.\.venv\training\Scripts\python.exe -m pytest -q tests/test_world_errors.py tests/test_world_pilot.py tests/test_evaluation.py
```

The script checks the run-01 JSON SHA-256 (`b68d75e155e1933449b5ac5b784c9fa76c1e3958fe98d2632413d761b0b81398`) and all three ZIP hashes, validates the archives, and replays the baseline before creating output. The generated files stay under the ignored `reports/` directory.

| File | Contents |
|---|---|
| `errors.csv` | All 11 FP and three FN, original coordinates, classes, best same/different-class overlaps, policy decisions, individual notes and overlay filenames. FN rows use GT class and proposal overlaps; prediction confidence and GT proximity are inapplicable. |
| `boxes.csv` | The same ledger including all 22 TP for context. |
| `proposal-pairs.csv` | All 45 unordered within-image pairs, both class names, baseline outcomes, exact IoU and warning indicator. |
| `summary.json` | Provenance, baseline replay, error counts and both policy comparisons. |
| `<domain>-<image>-<P/G id>.jpg` | Fourteen contextual crops. Separate panels keep coincident outlines legible. The reviewed target is yellow. Examples include `animals-2-P3.jpg`, `indoor-5-P1.jpg` and `street-4-G9.jpg` through `street-4-G11.jpg`. |

The next evidence needed for a warning is prospective human review on independent images, including legitimate overlapping objects of different classes. This audit introduced no editor feature or filtering change.

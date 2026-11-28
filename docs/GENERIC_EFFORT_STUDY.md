# Generic annotation effort pilot

## Design

One annotator completed 12 distinct images across animal, indoor and street domains, with six approximately matched pairs and counterbalanced manual/AI-assisted order. Each arm contains two images per domain. Within a domain the same label vocabulary was used in both conditions. Reference annotations were obtained from COCO and the street dataset used in the pilot. Only target categories were scored. Images were not repeated between arms. Matching is same-class, one-to-one, maximizing the number of matches above the threshold before IoU. Metrics compare final saved boxes, not unreviewed detector output.

## Timing endpoint and deviations

All generic durations are derived from browser HAR timestamps: a selected image/annotation GET request start to final annotation PUT response completion. They include intervening activity and waiting; they are neither independent stopwatch measurements nor the PCB study's active-session clock. Trial 02 was retried after a missing capture and uses the last annotation GET before prediction. Trial 03 uses the tested-image GET because the usual annotation GET was absent. Trial 08 was assigned manual but saved in the AI-assisted project; its HAR records no prediction request and three saved boxes. That evidence does not establish that the assistant was disabled. The original assignment is retained, with a paired-exclusion sensitivity check. Source image identity was resolved using image SHA-256 plus the HAR image UUID rather than filenames alone.

## Recorded results

| Condition | Images | GT | Saved | TP | FP | FN | Precision | Recall | F1@0.50 | F1@0.75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Manual | 6 | 54 | 44 | 36 | 8 | 18 | 0.8182 | 0.6667 | 0.7347 | 0.4082 |
| AI-assisted | 6 | 55 | 40 | 37 | 3 | 18 | 0.9250 | 0.6727 | 0.7789 | 0.7158 |

| Condition | Total proxy (s) | Mean (s) | Median (s) | Sample SD (s) |
|---|---:|---:|---:|---:|
| Manual | 280.629 | 46.772 | 27.127 | 36.285 |
| AI-assisted | 162.690 | 27.115 | 27.235 | 14.759 |

The pooled request-interval reduction is 42.03%. The median is effectively unchanged. Pooled mean IoU among matched boxes at IoU 0.50 is 0.7646 manual and 0.8562 assisted; it excludes unmatched objects. These are descriptive results only.

| Domain | Manual proxy (s) | Assisted proxy (s) | Manual F1 | Assisted F1 |
|---|---:|---:|---:|---:|
| Animals | 39.965 | 32.234 | 1.0000 | 1.0000 |
| Indoor | 54.253 | 52.829 | 0.8750 | 0.7143 |
| Street | 186.411 | 77.627 | 0.6667 | 0.7463 |

The largest timing difference occurs in street scenes. Indoor recall was lower with AI assistance. The raw proposal audit records 45 proposals, of which 39 match saved boxes exactly, and one additional saved box. An exact match does not establish correctness relative to ground truth.

## Sensitivity

Excluding the pair containing Trial 08 (07–08) gives five images per arm, F1 0.7174 manual and 0.7529 assisted; the timing proxy reduction remains approximately 46.76%. Excluding pairs 01–02 and 03–04 gives four images per arm, F1 0.7059 and 0.7711, with approximately 49.57% lower pooled timing proxy. These are post-hoc checks, not replacement primary analyses.

## Reproduction and data access

`evaluation/generic_effort_trials.csv` contains derived trial-level metrics with source filenames, hashes, export names, application UUIDs and timestamps removed. Run `python scripts/summarize_generic_effort.py` from the repository root to reproduce pooled and domain summaries and paired-exclusion sensitivity. Python standard library only.

The original scoring script is retained as `scripts/reproduce_generic_effort.py`. It requires NumPy, SciPy, the authorized original candidate archives, annotation exports, reference annotations and HAR files with their original names. Run `python scripts/reproduce_generic_effort.py --input-dir PATH_TO_AUTHORIZED_INPUTS --output-dir reports/generic-effort`. The script is supplied for methodological transparency, but the original study files are not included in the public repository. This distinction limits independent raw-data reproduction; public aggregate reproduction does not re-establish the original matches or HAR intervals.

## Limitations

One annotator, small samples, disjoint images with approximate rather than exact difficulty matching, possible prior familiarity, protocol deviations and reference annotation conventions limit the comparison. The observations do not establish causal time savings or generalization to other annotators or domains. The separate public electronics dataset is a demonstration dataset, not the evaluation input set.

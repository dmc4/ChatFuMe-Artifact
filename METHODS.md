# Methods and limits

## Model-construction study

The model was `gpt-4o-mini-2024-07-18`. Collection used Python 3.14.5 and OpenAI Python 1.97.1. The replay code uses only the Python standard library for the model study.

- Inputs were user-supplied candidate labels. The MQTT, Modbus and DAAP lists contained 15, 8 and 17 entries. Their selection sizes were 5, 3 and 5 respectively.
- One summary per protocol was frozen at temperature 0.5 and seed 42. Within each of ten randomized blocks we evaluated each protocol at temperatures 0, 0.5 and 1 with requested seed 42. A tenth condition omitted the seed on MQTT at temperature 0.5. The order seed was 42.
- Each trial had a selection, an outline and a model-generation step. There were 3 summary, 100 selection, 100 outline and 101 model replies. One Modbus trial failed the response-format check twice. The retry belongs to the same trial.
- `study.py` contains the schedule, renderer and parser. `records.py` rebuilds each request from `data/study.json` and earlier replies, then checks its SHA-256 digest against the recorded request digest. The digest uses sorted JSON keys, compact separators, literal Unicode and UTF-8. The cache keeps the full assistant text, finish reason, stage, attempt and parse status for each response. Matching uses trial, stage and attempt because identical prompts can have different outputs.
- `data/models.json.gz` holds the selected labels, graph status and canonical script digest for each trial. The exact generated script is the `code` field parsed from a successful model reply. A script digest hashes the canonical JSON string, including its quotes. The separate feedback CSV uses SHA-256 of the original file bytes.

### Interpreting the graphs

`fsm.py` examines the syntax tree for explicit transition tables or supported conditional branches. It never imports a generated file. We obtained 99 scripts, with 33 recoverable graphs and 66 unresolved topologies. The 90 fixed-seed trials yielded 89 scripts and 25 resolved graphs. The 10 seed-omission trials yielded 10 scripts and 8 resolved graphs. A blank edge statistic means insufficient recoverable graphs.

`metrics.py` computes the mean pairwise Jaccard similarity of selected label sets and, separately, of recovered directed edge sets. Its jackknife leaves out one trial at a time. At MQTT temperature 0 and seed 42, the ten selections agreed on the label set. The ten recovered graphs had four topologies. Edge sets differed in 35 of 45 pairs, with a mean edge Jaccard of 0.773. These are declared, unweighted transitions. They do not measure traversal probabilities or target behavior. No DAAP topology was recovered by this extractor.

## Vocabulary checks

The crosswalk in [reference_labels.json](data/reference_labels.json) uses the sources in [references.bib](data/references.bib).

| Vocabulary | Scope of the crosscheck |
| --- | --- |
| MQTT | Fifteen non-reserved MQTT 5.0 control packet types in OASIS Table 2-1 |
| Modbus | Eight public functions with codes 1–6, 15 and 16 in Application Protocol V1.1b3 |
| DAAP/DMAP | Seventeen tags matched to OwnTone 28.12's field registry. This is an implementation reference with a limited scope. |

The archived MQTT input had a trailing double quote on `AUTH`. The study used the corrected list. The original spelling and repair are recorded in `study.json`. `state_vocabulary.py` checks duplicate labels, stray boundary quotes and minimum list size. It does not infer meanings.

Across the 100 first selection responses, all 440 label occurrences were supported. There were no invalid natural selections from which to estimate a false-negative rate. Each selection needed one attempt. The only retry in the study occurred later during model generation.

The controlled test places one candidate in the first slot and fills the remaining slots with distinct valid names. It tests 40 valid controls, 80 foreign-protocol labels and 40 labels with an appended quote. The false-negative rate here is accepted invalid selections divided by all 120 deliberately invalid selections. With the historical list the membership rule accepted 1/120 invalid and 39/40 valid controls. The same rule with the repaired list accepted 0/120 invalid and 40/40 valid controls. The study parser also checks cardinality, uniqueness and required fields. Full control outcomes are rebuilt under `build/label_controls.json`.

These checks test name admissibility. For example, all 30 DAAP selections gave playback-related reasons for `abro`, which the registry maps to `daap.databasebrowse`. Such explanations can pass the name check. The controlled error rate does not cover semantic mistakes, omitted states, protocol conformance or transition correctness.

## Historical feedback

[Campaign inventory](data/campaign_index.csv) lists the retained model blocks. [Compressed blocks](data/campaigns.json.gz) map each campaign to an ordered array of `[marker, text]` pairs. The release standardizes the generator and result-summary marker names. A block is a logging event. Block counts cannot be interpreted as API-call counts. The archive contains 888 RQ2 generator files checked against archived source and 48 printed RQ3 program blocks. [Feedback templates](data/feedback_templates.json) retain placeholders for the variables in the original prompt functions. State lists are newline-delimited. Per-call service metadata, original feedback histograms and complete historical API envelopes are unavailable here.

In `rq2_B01`, the first version had five labels and eight declared edges. Adding `SUBACK` produced six labels and twelve edges. Adding `PUBACK` produced seven labels and ten edges. The first addition followed the controller's small-set rule. The second followed a logged model recommendation. The first three novelty scores were 8, 8 and 6. Scores count new response signatures. They are distinct from the RQ1 fault observations.

The trace records changes to the selected labels and synthesized sequence generator. The dispatcher itself was not rebuilt. Of 54 versions, 53 reached a score and the last ended mid-window. An unavailable score or an unresolved edge count remains blank. The trace documents changes during execution without attributing performance gains to them.

## Paper data and checks

The run tables preserve the analysis inputs at their reported precision. The primary calculations use the paper's inclusion decisions. [Sensitivity results](results/sensitivity.csv) show alternative subsets separately. Blank metadata means unknown or inapplicable.

### RQ1

The counts are a transcription of the descriptive table. One five-hour campaign per implementation yields 25 planned campaign hours. The statuses are those reported for the study. These observations include error-handling anomalies and do not establish independent confirmed defects or a comparative detection rate.

### RQ2

Both MQTT strategies used a common payload generator. The comparison is conditional on that generator. In `data/rq2.csv`, `batch_run` links the ChatFuMe rows to `rq2_` plus the row ID in the campaign inventory. `table_run` is the published analysis index. Independent tool runs sharing an index are not matched pairs. `seed` is the runner seed, distinct from the supplementary study's model seed.

| Batch | Source and interpretation |
| --- | --- |
| A | Five preliminary throughput runs per tool, before correction of the baseline. Descriptive only. |
| B | Ten corrected throughput runs per tool on Mosquitto. Timing begins with the first successful send. The 3,600-second budgets include one interrupted ChatFuMe observation of 3,504.27 seconds. The completed-only check uses 9 and 10 runs. |
| C, D | Three and seven time-to-first-crash observations per tool on Aedes. Every event occurred within the configured 1,800-second budget. |
| E, F | One and five coverage runs per tool on Aedes. All coverage windows ended early, are marked invalid for full-window comparison and had a 1,800-second budget. The paper uses E01, F01, F03, F04 and F05. F02 is retained with an empty table index. The original reason for its exclusion could not be established. |

Counts are total observed cases and distinct full payload byte strings within a run. Average length is payload bytes divided by total cases. Coverage percentages follow the archived reporter's two-decimal truncation. The five observations per tool describe partial snapshots at unequal durations. The coverage comparison cannot support a fixed-duration claim. The sensitivity table also includes all six available snapshots per tool.

### RQ3

The analysis uses ten reported call counts and token totals per tool on OwnTone. `unique_counts` means one retained summary matched the tool, call count and known token count. This is a numerical link. The original run identities are not all available. ChatFuMe table row 4 has no matching summary. Some matched runs ended early or have missing usage entries. The reported tokens can therefore understate usage. No missing counts were imputed. The complete-accounting subset includes six ChatFuMe and four ChatAFL observations and is descriptive.

### RQ4

The ten rows are paired blocks from the analysis table. Each block ran all states first and the selected subset second for one hour each on Mosquitto. Counts refer to `new state found` log events. They need not correspond to unique protocol states. Fixed execution order leaves a potential order effect. The full per-event streams and model calls are not available for this release.

### Statistical conventions

- RQ2 and RQ3 use two-sided Mann–Whitney tests with exact label permutations and midranks for ties. Holm adjustment is separate for the five RQ2 and two RQ3 outcomes. Effect size `A` counts favorable cross-tool comparisons plus half of ties. The direction column gives the orientation.
- RQ2 differences are ChatFuMe minus FUME. A coverage difference is in percentage points. RQ3 reductions are `100 × (1 − mean ChatFuMe / mean ChatAFL)`. The sensitivity CSV consistently reports relative change, which is negative for a reduction.
- RQ4 uses selected minus all states and an exact two-sided sign test over nonzero paired differences. Bootstrap intervals resample paired blocks in RQ4 and independent runs within each tool in RQ2 and RQ3.
- Optional percentile intervals use 100,000 resamples with NumPy's default generator. The seeds are 20261217 for generation, 20261227 for coverage, 20261237 for time to first crash, 20261206 for usage and 20261205 for paired differences. These integers are random-number seeds.

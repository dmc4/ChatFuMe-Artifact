# ChatFuMe · Reproducibility artifact

This archive supports offline verification of the state-abstraction study, a feedback trace and the paper's run-level analyses. It contains the prompt renderer, response parser, static FSM extractor, label checks, statistical analysis and compact evidence. The default commands require no network, containers, API account or targets.

## Start here

Use Python 3.10 or later. The release was checked with CPython 3.14.5. Run these commands from the repository root.

```sh
python reproduce.py
python test_offline.py
```

The first command verifies the file checksums, reconstructs and hashes each study request, parses cached replies, re-extracts graphs and compares the results to [the reference tables](results/). Recomputed files go into `build/`. Only the bootstrap intervals are skipped by default. The second command runs seven offline tests, including a mock check of the optional API client.

To recompute the 95% bootstrap intervals too, use a separate environment with NumPy. The dependency file pins the tested version. The standard-library path above works without installing anything.

```sh
python -m pip install -r requirements.txt
python reproduce.py --intervals
```

## Evidence map

| Question | Inputs | What to check |
| --- | --- | --- |
| Does feedback change the generated FSM? | [54 recorded versions](data/feedback.csv) | [First three graphs](results/feedback_example.json) and [version changes](results/feedback.csv) |
| Does the model vary at a fixed seed or temperature? | [Design and prompts](data/study.json), [cached replies](data/responses.json.gz), [models](data/models.json.gz) | [Ten conditions](results/variance.csv) |
| What can label validation catch? | [Reference labels](data/reference_labels.json), [sources](data/references.bib), [candidate lists](data/labels/) | [Natural responses and controlled errors](results/label_audit.json) |
| RQ1 · Observations | [Five descriptive campaigns](data/rq1.csv) | Twelve reported observations across five implementations |
| RQ2 · MQTT strategy comparison | [Run measurements](data/rq2.csv) | [Five outcomes](results/rq2.csv) and [sensitivity checks](results/sensitivity.csv) |
| RQ3 · Model usage | [Calls and reported tokens](data/rq3.csv) | [Usage comparison](results/rq3.csv) and [accounting sensitivity](results/sensitivity.csv) |
| RQ4 · State selection | [Ten paired blocks](data/rq4.csv) | [Within-block differences](results/rq4.csv) |

**Scope matters.** The 100-trial model study has a complete text cache of 304 replies, including both unsuccessful responses. Older campaigns have partial model records. The five RQ2 coverage observations per tool are partial windows. Some RQ3 rows have incomplete accounting. See [methods and limitations](METHODS.md) before using these numbers.

## Inspect the prompts, replies and scripts

The compact archives are UTF-8 JSON compressed with gzip. To expand the data into individual files for inspection, run the following optional command.

```sh
python reproduce.py --export
```

- `build/study/mqtt_t0.5_fixed_r01/` contains reconstructed request/reply pairs, a graph record and the generated source text. Summary calls live under `build/study/summary_mqtt/` and the corresponding directories for the other protocols.
- `build/study/modbus_t1.0_fixed_r06/` preserves both invalid model attempts. No program was recovered for this trial.
- `build/campaigns/rq2_B01/` contains the recorded feedback blocks and all 54 versions in the example campaign. The [inventory](data/campaign_index.csv) covers 40 ChatFuMe records.
- Generated label-sequence programs are stored as `.py.txt` on export. They are parsed as text and never executed. The source texts are already in the compressed archives. Expanded copies are excluded from Git.

## Optional OpenAI check

```sh
python openai_selection.py
python openai_selection.py --live --trial mqtt_t0.5_fixed_r01
```

The first line reads a cached selection. The second sends **one potentially billable request** to the [OpenAI Chat Completions API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) at `https://api.openai.com/v1/chat/completions` using [`gpt-4o-mini-2024-07-18`](https://developers.openai.com/api/docs/models/gpt-4o-mini). It uses the archived summary, the selected trial's temperature and the seed when present. The HTTPS client uses a fixed host, requests `store=false` and follows no redirects. It reads `OPENAI_API_KEY` from the process or asks for hidden input in a terminal. Keep credentials outside the repository.

This optional check depends on model availability and account access. It does not overwrite the cache. New replies can differ from archived ones. The public client describes how to make a new request. The historical service route and request identifiers are excluded.

## Boundaries

This is a compact analysis and model-replay release. It does not run live protocol campaigns. Target drivers, traffic, failure-triggering inputs, host logs, private configuration and credentials are excluded. RQ1 and RQ4 lack complete historical prompt/reply archives. The RQ2 and RQ3 campaign extracts contain only the marked model text available in the retained records. The release cannot establish complete end-to-end replication of every historical run.

# Multi-Model Trust Orchestration Submission

This repository is an assessment submission for multi-model trust orchestration. The prototype routes one prompt to multiple mocked models, normalizes outputs into claim objects, marks agreement and disagreement, attaches per-claim evidence, validates the merged structured output before display, and evaluates disagreement detection plus citation correctness.

## Reviewer Path

If you only review four things, use this order:

1. [multi-model-trust-orchestration-blueprint.md](./multi-model-trust-orchestration-blueprint.md) for the design.
2. [samples/case-1-merged-output.json](./samples/case-1-merged-output.json) for one concrete routed result.
3. [eval_harness.py](./eval_harness.py) and [trust_orchestrator.py](./trust_orchestrator.py) for the implementation.
4. The commands in this README to see the passing pipeline, the failing bad-change demo, and the tests.

## What Is Included

- [multi-model-trust-orchestration-blueprint.md](./multi-model-trust-orchestration-blueprint.md): the design blueprint that answers the assessment prompt.
- [trust_orchestrator.py](./trust_orchestrator.py): a minimal reference implementation of the orchestration pipeline.
- [eval_harness.py](./eval_harness.py): an executable eval harness.
- [fixtures/eval_cases.json](./fixtures/eval_cases.json): mocked model outputs, source snippets, and gold labels.
- [samples/case-1-merged-output.json](./samples/case-1-merged-output.json): one expected merged output example.
- [tests/test_trust_orchestrator.py](./tests/test_trust_orchestrator.py): unit tests.
- [AI_USE_DISCLOSURE.md](./AI_USE_DISCLOSURE.md): the required disclosure paragraph.

## How To Run

This prototype uses the Python standard library only.

Run the passing reference pipeline:

```bash
python3 eval_harness.py
```

Expected outcome:

```text
disagreement_detection_accuracy=1.0
conflict_precision=1.0
conflict_recall=1.0
citation_correctness_rate=1.0
schema_pass_rate=1.0
passed=True
```

Run the simulated bad change:

```bash
python3 eval_harness.py --simulate-bad-change
```

Expected outcome:

- the process exits non-zero,
- `passed=False`,
- disagreement detection drops because exact-text matching fails to group paraphrases.

Run the unit tests:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

## Assessment Coverage

- Multi-model routing: each fixture prompt is sent to at least two mocked models.
- Agreement and disagreement detection: claims are grouped and labeled as `agreed`, `partially_agreed`, `conflicted`, `unique_to_model`, or `unsupported`.
- Per-claim citations: each merged claim carries source evidence with `source_id`, `snippet`, `locator`, and `support_level`.
- Structured validation before display: the merged payload is validated before `display_ready=True`.
- Eval harness: the harness measures disagreement detection accuracy, conflict precision, conflict recall, citation correctness rate, and schema pass rate.
- Failure demo: `--simulate-bad-change` intentionally breaks paraphrase grouping so the harness fails.

## Repository Structure

```text
.
├── AI_USE_DISCLOSURE.md
├── README.md
├── eval_harness.py
├── fixtures/
│   └── eval_cases.json
├── multi-model-trust-orchestration-blueprint.md
├── samples/
│   └── case-1-merged-output.json
├── tests/
│   └── test_trust_orchestrator.py
└── trust_orchestrator.py
```

## Limitations

- The model outputs are mocked rather than generated live.
- Claim comparison is heuristic, not learned.
- Citation matching is simplified for an assessment-sized prototype.
- The current implementation focuses on grounded factual claims, not broad open-ended generation.

## Submission Notes

This repo is optimized for fast review. The intended path is: design document, sample merged output, passing eval harness, failing bad-change demo, and unit tests.

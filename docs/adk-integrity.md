# ADK evaluation coverage gate

A passing aggregate score can hide a judge failure. In [google/adk-python#8838](https://github.com/google/adk-python/issues/8838), a two-invocation case receives one valid judgment and one judge error. ADK 2.17.1 reports 1.0 because only the first judgment enters the mean. The upstream issue has proposed fixes in review; this check is an independent release-policy mitigation, not a replacement for those fixes.

## Use it in CI

Install Observatory, then export the `EvaluationResult` from ADK's `FinalResponseMatchV2Evaluator` with `result.model_dump_json()` to a local file. Supply the number of invocations in your pre-existing test plan (not the result count) and the metric's threshold.

```bash
pip install .
observatory-adk-check result.json --expected-count 20 --threshold 0.8
```

Exit 0 means all planned invocations were scored and the independently recomputed mean meets the threshold. Exit 1 blocks a quality failure or incomplete evidence. Exit 2 blocks malformed or inconsistent reports. The command only outputs counts, numeric scores and fixed reason messages: prompts, responses, rationales and identifiers are not copied into the gate output.

## Try it without ADK or credentials

```bash
observatory-adk-check examples/adk-integrity/complete-pass.json --expected-count 2 --threshold 0.8
observatory-adk-check examples/adk-integrity/quality-fail.json --expected-count 2 --threshold 0.8
observatory-adk-check examples/adk-integrity/judge-failure.json --expected-count 2 --threshold 0.8
```

| Case | Upstream score | Coverage | Gate |
| --- | ---: | ---: | --- |
| Both legitimate passes | 1.0 | 2/2 | pass |
| Valid negative judgment | 0.5 | 2/2 | block |
| Judge failed on one invocation | 1.0 | 1/2 | block |

These are sanitized fixture fields. The same three outcomes were checked using the actual ADK evaluator with an offline judge on upstream commit `60566084d3e4a5c0986db6168740709e6cdb8c9f`. No production model, API or customer data was used.

### Reproduce against upstream ADK

For the actual SDK test rather than the saved fixtures, use a clean Python 3.12 environment. The script substitutes an offline judge, then passes the serialized SDK result to Observatory and checks the command exit code.

```bash
pip install -e .
pip install 'google-adk[test] @ git+https://github.com/google/adk-python.git@60566084d3e4a5c0986db6168740709e6cdb8c9f'
python examples/adk-integrity/reproduce.py
```

The simulated judge failure is intentional and may emit an ADK warning. The script prints only the scenario label and scoring evidence.

### Scope

This command supports only the binary, per-invocation `final_response_match_v2` metric. Do not apply it to multi-turn metrics that intentionally leave early turns unscored or informational metrics. The count must be independently supplied; it cannot detect replacement of one case with another, or verify the quality of the evaluator itself. It is not a general report authenticity system. Retain the original report privately if needed for debugging.

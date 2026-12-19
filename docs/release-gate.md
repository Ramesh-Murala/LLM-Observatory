# Gate a release with saved evals

LLM Observatory compares reports that already exist. It never invokes a model, calls an
evaluator, or needs an API key. Use the existing workbench separately when you need to run
evaluations. The saved-report checker does not use workbench run exports as its interchange
format in this release.

## Report format: Observatory v1

Write a UTF-8 JSON object with a string `schema_version` of `"1"` and a nonempty `cases` array:

```json
{
  "schema_version": "1",
  "cases": [
    {"id": "citation-source", "passed": true, "score": 1, "critical": true}
  ]
}
```

Each ID must be unique within a file and stable across baseline and candidate. Use a public,
opaque ID (1–96 ASCII letters, digits, dots, underscores, colons, or hyphens, starting with a
letter or digit). Scores must be finite JSON numbers in [0, 1]; verdict and optional
`critical` must be JSON booleans. `critical` defaults to false. Extra fields are ignored;
duplicate JSON keys, bad encoding, and files larger than 20 MiB are rejected.

| Outcome | Policy | Exit |
|---|---|---|
| Pass | No blocking changes | 0 |
| Blocked | Any baseline case is missing, or a passing baseline critical case now fails | 1 |
| Invalid | Unreadable, malformed, unsupported or ambiguous report, or evidence write failure | 2 |

Only baseline critical flags determine regression policy. A candidate cannot downgrade them.
New cases, existing failures, score-only changes, and noncritical verdict changes are visible but
do not block. To gate citations or JSON Schema independently, record each contract as its own case.
Mean scores cover all rows in each report and are informational, including when the case sets differ.

## Adapter: Promptfoo JSON export

Use the saved JSON from [Promptfoo's JSON export](https://www.promptfoo.dev/docs/configuration/outputs/#json-output)
with `--format promptfoo` or action input `format: promptfoo`. The adapter reads version 3
`results.results` rows, their aggregate `success` and normalized `score`, and stable case
metadata. Set these fields in the Promptfoo test definition before generating reports:

```yaml
tests:
  - vars:
      topic: travel policy
    metadata:
      observatory_id: citation-source
      observatory_critical: true
    assert:
      - type: contains
        value: travel policy
```

Use one result row per marked case per export (for example, one provider and one prompt per run).
Multiple rows sharing an ID, missing ID metadata, and provider-error rows are rejected. The adapter
does not infer identities from row order, prompts, or provider names and does not compare individual
assertions within a row. Split critical assertions into separately identified tests. Compare like
for like: keep the dataset and grading policy fixed and review deliberate baseline changes.

## Install and try

Use Python 3.11 or newer. From this repository checkout:

```bash
python -m pip install .
observatory-check --baseline examples/release-gate/baseline.json \
  --candidate examples/release-gate/passing.json --html passing.html
observatory-check --baseline examples/release-gate/baseline.json \
  --candidate examples/release-gate/failing.json --html failing.html
```

The first command after install exits 0; the second exits 1 even though both means are 50%.
Open either HTML file locally. For a dependency-free check from a checkout, replace
`observatory-check` with `python -m observatory.release_gate`.

In another repository, check out your files and invoke this composite action on a Linux hosted
runner. Replace `<reviewed-commit-sha>` with the full SHA of the version you reviewed.

```yaml
permissions:
  contents: read
jobs:
  saved-evals:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Ramesh-Murala/LLM-Observatory@<reviewed-commit-sha>
        with:
          baseline: eval/baseline.json
          candidate: eval/candidate.json
```

Keep the baseline and workflow policy under trusted review. In PR CI, source the baseline from a
trusted base ref or trusted artifact rather than letting candidate changes replace it. The action
fails the job by default; don't use `continue-on-error` for your release check. It writes the GitHub
job summary and uploads an HTML artifact even when the comparison blocks. Use distinct
`artifact-name` values when invoking the action more than once in a run.

Reports include case IDs, scores and verdicts. Raw prompts, outputs, evaluator reasons, paths, and
metadata are not rendered. Review case IDs before sharing any artifact and avoid publishing the
original input reports if they contain sensitive material.

## Try it in a fork and give feedback

Open a PR in your fork or run **Saved eval release gate** from Actions once the workflow is on your
default branch. The example matrix asserts the passing action succeeds and the failing action
returns exactly 1; it tolerates that expected failure so the verification run stays green.
For a deliberately red example job, dispatch with **Let the failing fixture turn the workflow red**.
Download the two demo artifacts from the run summary and open `report.html` in a browser.

To report an integration problem, [open an issue](https://github.com/Ramesh-Murala/LLM-Observatory/issues/new)
with the CLI or action revision, evaluator version, expected verdict, and a tiny sanitized export.
Keep raw prompts and proprietary data out of issues. These checked-in fixtures are synthetic demos,
not evidence of outside adoption. No Codex for Open Source eligibility is claimed.

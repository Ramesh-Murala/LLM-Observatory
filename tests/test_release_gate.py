import json
from pathlib import Path

import pytest

from observatory.release_gate import main

FIXTURES = Path(__file__).parents[1] / "examples" / "release-gate"


def run(tmp_path, monkeypatch, baseline, candidate, fmt="observatory"):
    report, summary = tmp_path / "report.html", tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    status = main([
        "--baseline", str(baseline), "--candidate", str(candidate), "--format", fmt,
        "--html", str(report),
    ])
    return status, report.read_text(), summary.read_text()


@pytest.mark.parametrize(("fixture", "expected"), [("passing", 0), ("failing", 1)])
def test_saved_examples(tmp_path, monkeypatch, fixture, expected):
    status, page, summary = run(
        tmp_path, monkeypatch, FIXTURES / "baseline.json", FIXTURES / f"{fixture}.json"
    )
    assert status == expected
    if expected:
        assert "50.00% → 50.00%" in summary
        assert "Critical pass → fail" in page
        assert "citation-source" in summary


def test_missing_case_blocks(tmp_path, monkeypatch):
    candidate = tmp_path / "candidate.json"
    candidate.write_text('{"schema_version":"1","cases":[{"id":"citation-source",'
                         '"passed":true,"score":1}]}')
    status, _, summary = run(tmp_path, monkeypatch, FIXTURES / "baseline.json", candidate)
    assert status == 1
    assert "answer-style" in summary and "Missing from candidate" in summary


@pytest.mark.parametrize("payload", [
    '{',
    '{"schema_version":"1","cases":[]}',
    '{"schema_version":"1","cases":[{"id":"x","passed":true,"score":NaN}]}',
    '{"schema_version":"1","cases":[{"id":"x","passed":true,"score":true}]}',
    '{"schema_version":"1","cases":[{"id":"x","passed":"false","score":0}]}',
    '{"schema_version":"1","cases":[{"id":"x","passed":true,"score":1},'
    '{"id":"x","passed":true,"score":1}]}',
    '{"schema_version":"1","schema_version":"2","cases":[]}',
    '{"schema_version":"1","cases":[{"id":"<script>private</script>","passed":true,"score":1}]}',
])
def test_invalid_input_fails_closed(tmp_path, monkeypatch, payload):
    candidate = tmp_path / "candidate.json"
    candidate.write_text(payload)
    status, page, summary = run(tmp_path, monkeypatch, FIXTURES / "baseline.json", candidate)
    assert status == 2
    assert "INVALID" in summary
    assert "<script>" not in page and "private" not in summary


def test_promptfoo_reads_metadata_and_never_copies_raw_evidence(tmp_path, monkeypatch, capsys):
    def export(path, passed, critical):
        row = {
            "testCase": {"metadata": {"observatory_id": "citations",
                                      "observatory_critical": critical}},
            "success": passed,
            "score": int(passed),
            "prompt": {"raw": "PRIVATE_PROMPT"},
            "response": {"output": "PRIVATE_OUTPUT"},
            "gradingResult": {"reason": "PRIVATE_REASON"},
        }
        path.write_text(json.dumps({"results": {"version": 3, "results": [row]}}))
    baseline, candidate = tmp_path / "old.json", tmp_path / "new.json"
    export(baseline, True, True)
    export(candidate, False, False)
    code, page, summary = run(tmp_path, monkeypatch, baseline, candidate, "promptfoo")
    assert code == 1
    assert "citations" in summary
    for output in (page, summary, capsys.readouterr().out):
        assert "PRIVATE_" not in output

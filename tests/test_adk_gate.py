import json

import pytest

from observatory.adk_gate import main


def run(tmp_path, capsys, rows, overall, status, expected=2, threshold=0.8):
    report = tmp_path / "adk.json"
    report.write_text(
        json.dumps(
            {
                "overall_score": overall,
                "overall_eval_status": status,
                "per_invocation_results": [
                    {
                        "score": score,
                        "eval_status": verdict,
                        "rationale": "PRIVATE_REASON",
                        "actual_invocation": {"final_response": "PRIVATE_ANSWER"},
                    }
                    for score, verdict in rows
                ],
            }
        )
    )
    code = main([str(report), "--expected-count", str(expected), "--threshold", str(threshold)])
    out = capsys.readouterr().out
    assert "PRIVATE_" not in out
    return code, json.loads(out)


@pytest.mark.parametrize(
    "rows,overall,status,expected,code",
    [
        ([(1, 1), (1, 1)], 1, 1, 2, 0),
        ([(1, 1), (0, 2)], 0.5, 2, 2, 1),
        ([(1, 1), (None, 3)], 1, 1, 2, 1),
        ([(1, 1)], 1, 1, 2, 1),
        ([(None, 3), (None, 3)], None, 3, 2, 1),
        ([(1, 1), (1, 1)], 0.5, 2, 2, 2),
        ([(1, 2), (1, 1)], 1, 1, 2, 2),
        ([(1, 1), (0.7, 2)], 0.85, 1, 2, 2),
        ([(1, 1), (True, 1)], 1, 1, 2, 2),
        ([(1, 1), (1, 1)], 1, True, 2, 2),
        ([(1, 1), (1, 1)], 1, 1, 0, 2),
    ],
)
def test_expected_coverage(tmp_path, capsys, rows, overall, status, expected, code):
    actual, result = run(tmp_path, capsys, rows, overall, status, expected)
    assert actual == code
    assert result["decision"] == {0: "PASS", 1: "BLOCKED", 2: "INVALID"}[code]
    if rows == [(1, 1), (None, 3)]:
        assert result["evaluated_invocations"] == 1
        assert result["upstream_score"] == 1
        assert result["recomputed_score"] is None


@pytest.mark.parametrize("payload", ["{", '{"overall_score":NaN}', '{"x":1,"x":2}'])
def test_invalid_json(tmp_path, capsys, payload):
    report = tmp_path / "adk.json"
    report.write_text(payload)
    assert main([str(report), "--expected-count", "2", "--threshold", ".8"]) == 2
    assert json.loads(capsys.readouterr().out)["decision"] == "INVALID"

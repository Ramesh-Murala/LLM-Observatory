"""Check coverage and verdicts in saved ADK final_response_match_v2 results."""

import argparse
import json
import math
from pathlib import Path

from .release_gate import MAX_BYTES, InvalidReport, reject_constant, unique_keys

PASSED, FAILED, NOT_EVALUATED = 1, 2, 3


def read_result(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidReport("Report exceeds 20 MiB.")
    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=reject_constant
    )


def valid_score(score):
    return type(score) in (int, float) and 0 <= score <= 1 and math.isfinite(score)


def check(result, expected_count, threshold):
    """Check a binary, per-invocation metric against an independently planned count."""
    if type(expected_count) is not int or expected_count < 1 or not valid_score(threshold):
        raise InvalidReport("Expected a positive invocation count and threshold in [0, 1].")
    if not isinstance(result, dict) or not isinstance(result.get("per_invocation_results"), list):
        raise InvalidReport("Expected a serialized ADK EvaluationResult.")
    rows = result["per_invocation_results"]
    status = result.get("overall_eval_status")
    overall = result.get("overall_score")
    if type(status) is not int or status not in (PASSED, FAILED, NOT_EVALUATED):
        raise InvalidReport("Unsupported overall evaluation status.")
    if (overall is None) != (status == NOT_EVALUATED) or (
        overall is not None and not valid_score(overall)
    ):
        raise InvalidReport("Invalid overall score or status.")

    scores = []
    for row in rows:
        if not isinstance(row, dict) or "score" not in row:
            raise InvalidReport("Malformed invocation result.")
        verdict = row.get("eval_status")
        score = row["score"]
        if type(verdict) is not int:
            raise InvalidReport("Invalid invocation status.")
        if verdict == NOT_EVALUATED and score is None:
            continue
        if verdict not in (PASSED, FAILED) or not valid_score(score) or score not in (0, 1):
            raise InvalidReport("Invalid invocation score or status for a binary metric.")
        if (verdict == PASSED) != (score >= threshold):
            raise InvalidReport("Invocation status disagrees with the supplied threshold.")
        scores.append(score)

    reasons = []
    if len(rows) != expected_count:
        reasons.append("Reported invocation count differs from the planned count.")
    if len(scores) != len(rows):
        reasons.append("At least one requested invocation was not evaluated.")
    recomputed = None
    if not reasons:
        recomputed = sum(scores) / expected_count
        if overall is None or not math.isclose(overall, recomputed, rel_tol=0, abs_tol=1e-9):
            raise InvalidReport("Overall score disagrees with the invocation scores.")
        if (status == PASSED) != (recomputed >= threshold):
            raise InvalidReport("Overall status disagrees with the supplied threshold.")
        if status != PASSED:
            reasons.append("Complete evaluation did not meet the threshold.")
    return {
        "decision": "BLOCKED" if reasons else "PASS",
        "expected_invocations": expected_count,
        "reported_invocations": len(rows),
        "evaluated_invocations": len(scores),
        "upstream_score": overall,
        "recomputed_score": recomputed,
        "threshold": threshold,
        "reasons": reasons,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--expected-count", type=int, required=True)
    parser.add_argument("--threshold", type=float, required=True)
    args = parser.parse_args(argv)
    try:
        result = check(read_result(args.report), args.expected_count, args.threshold)
    except (ValueError, OSError, RecursionError, OverflowError):
        # Never print untrusted error details; reports can contain sensitive text.
        print(json.dumps({"decision": "INVALID", "reasons": ["Invalid report or gate policy."]}))
        return 2
    print(json.dumps(result, indent=2))
    return int(result["decision"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())

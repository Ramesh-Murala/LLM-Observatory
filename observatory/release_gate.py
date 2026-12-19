"""Compare saved evaluation reports without invoking a model."""

import argparse
import html
import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

MAX_BYTES = 20 * 1024 * 1024
CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")


class InvalidReport(ValueError):
    """A report cannot be compared safely."""


@dataclass(frozen=True)
class Case:
    score: float
    passed: bool
    critical: bool


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise InvalidReport("Duplicate JSON key.")
        obj[key] = value
    return obj


def reject_constant(_value):
    raise InvalidReport("Nonfinite JSON constant.")


def load_report(path, fmt):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidReport("Report exceeds 20 MiB.")
    try:
        report = json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=reject_constant
        )
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, InvalidReport):
            raise
        raise InvalidReport("Expected valid UTF-8 JSON.") from None
    if fmt == "promptfoo":
        envelope = report.get("results") if isinstance(report, dict) else None
        if not isinstance(envelope, dict) or envelope.get("version") != 3:
            raise InvalidReport("Expected Promptfoo JSON results version 3.")
        rows = envelope.get("results")
    else:
        if not isinstance(report, dict) or report.get("schema_version") != "1":
            raise InvalidReport("Expected Observatory report schema_version \"1\".")
        rows = report.get("cases")
    if not isinstance(rows, list) or not rows:
        raise InvalidReport("Expected a nonempty case list.")
    cases = {}
    for index, row in enumerate(rows, 1):
        try:
            if fmt == "promptfoo":
                if row.get("error"):
                    raise ValueError
                meta = row["testCase"]["metadata"]
                case_id, critical = meta["observatory_id"], meta.get("observatory_critical", False)
                passed = row["success"]
            else:
                case_id, critical = row["id"], row.get("critical", False)
                passed = row["passed"]
            score = row["score"]
            if (
                not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id)
                or type(critical) is not bool or type(passed) is not bool
                or type(score) not in (int, float) or not 0 <= score <= 1
                or not math.isfinite(score)
            ):
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValueError):
            raise InvalidReport(f"Row {index}: invalid or missing case fields.") from None
        if case_id in cases:
            raise InvalidReport(f"Row {index}: duplicate case ID.")
        cases[case_id] = Case(float(score), passed, critical)
    return cases


def compare(baseline, candidate):
    rows = []
    for case_id in sorted(baseline.keys() | candidate.keys()):
        old, new = baseline.get(case_id), candidate.get(case_id)
        if new is None:
            reason, blocks = "Missing from candidate", True
        elif old is None:
            reason, blocks = "New case", False
        elif old.passed and not new.passed:
            reason = "Critical pass → fail" if old.critical else "Noncritical pass → fail"
            blocks = old.critical
        elif not old.passed and new.passed:
            reason, blocks = "Recovered", False
        elif old.score != new.score:
            reason, blocks = "Score changed", False
        else:
            reason, blocks = "Unchanged", False
        rows.append((case_id, old, new, reason, blocks))
    return sorted(rows, key=lambda row: (not row[4], row[3] == "Unchanged", row[0]))


def grade(case):
    return "—" if case is None else f"{'Pass' if case.passed else 'Fail'} · {case.score:.6g}"


def outputs(baseline, candidate, rows, error):
    blockers = [r for r in rows if r[-1]]
    status = "INVALID" if error else "BLOCKED" if blockers else "PASS"
    if error:
        stats = error
    else:
        a, b = (fmean(c.score for c in cases.values()) for cases in (baseline, candidate))
        stats = (
            f"Mean score {a:.2%} → {b:.2%} · {len(baseline)} baseline cases · "
            f"{len(candidate)} candidate cases · {len(blockers)} blockers"
        )
    md = f"## LLM Observatory · {status}\n\n{stats}\n"
    if blockers:
        md += "\n| Case | Why it blocked | Baseline | Candidate |\n|---|---|---|---|\n"
        for case_id, old, new, reason, _ in blockers[:20]:
            md += f"| `{case_id}` | {reason} | {grade(old)} | {grade(new)} |\n"
        if len(blockers) > 20:
            md += f"\nShowing 20 of {len(blockers)} blockers.\n"
    if not error:
        md += "\nOpen the HTML report for the complete case comparison.\n"
    cards = []
    for case_id, old, new, reason, blocks in rows:
        critical = (old or new).critical
        cards.append(
            f'<details {"open" if blocks else ""} class="{"block" if blocks else "case"}">'
            f"<summary><code>{html.escape(case_id)}</code><span>{reason}</span></summary>"
            f"<dl><div><dt>Baseline</dt><dd>{grade(old)}</dd></div>"
            f"<div><dt>Candidate</dt><dd>{grade(new)}</dd></div>"
            f"<div><dt>Priority</dt><dd>{'Critical' if critical else 'Standard'}</dd></div></dl>"
            "</details>"
        )
    page = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Release comparison · LLM Observatory</title>
<style>
:root{{color-scheme:dark;font:16px system-ui;color:#e9f0fa;background:#0c1220}}
body{{max-width:68rem;padding:2rem 1rem;margin:auto}}
header{{border-bottom:1px solid #344358;padding-bottom:1.5rem;margin-bottom:2rem}}
.eyebrow{{letter-spacing:.15em;color:#a6c8fc;text-transform:uppercase;font-size:.8rem}}
h1{{font-size:clamp(2rem,6vw,4rem);margin:.35em 0}}
details{{background:#172235;border:1px solid #344358;border-radius:.7rem;margin:.6rem 0}}
.block{{border-left:5px solid #ff8f9d}}summary{{padding:1rem;cursor:pointer;overflow-wrap:anywhere}}
summary span{{display:inline-block;margin-left:1rem;color:#c3d4ed}}
dl{{display:flex;flex-wrap:wrap;gap:1.5rem;margin:0;padding:0 1rem 1rem}}
dt,footer{{color:#bac8db}}dd{{margin:0;font-weight:bold}}footer{{margin-top:2rem}}
</style>
<main><header><div class="eyebrow">LLM Observatory / Release comparison</div>
<h1>{status}</h1><p>{html.escape(stats)}</p></header>
{"<h2>Case drill-down</h2>" if rows else ""}{"".join(cards)}
<footer>Saved evaluation evidence. Prompts, responses, and evaluator messages are omitted.</footer>
</main></html>
"""
    return md, page, 2 if error else int(bool(blockers))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--format", choices=["observatory", "promptfoo"], default="observatory")
    parser.add_argument("--html", type=Path, default=Path("observatory-report.html"))
    args = parser.parse_args(argv)
    error = None
    baseline, candidate = {}, {}
    for label, path in (("Baseline", args.baseline), ("Candidate", args.candidate)):
        try:
            cases = load_report(path, args.format)
        except InvalidReport as exc:
            error = f"{label}: {exc}"
            break
        except OSError:
            error = f"{label}: could not read report."
            break
        if label == "Baseline":
            baseline = cases
        else:
            candidate = cases
    md, page, code = outputs(baseline, candidate, [] if error else compare(baseline, candidate), error)
    print(md)
    try:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(page, encoding="utf-8")
        if summary := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as stream:
                stream.write(md)
    except OSError:
        print("Unable to write comparison evidence.")
        return 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())

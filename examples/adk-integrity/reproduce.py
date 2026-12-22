"""Exercise upstream ADK final_response_match_v2 with an offline judge.
Motivation: https://github.com/google/adk-python/issues/8838
The issue's proposed upstream fix is already in review; this is an independent
release-gate mitigation, not an upstream patch or claim of a novel bug.
"""

import asyncio
import json
import sys
from importlib.metadata import version
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from google.adk.evaluation.eval_case import Invocation
from google.adk.evaluation.eval_metrics import EvalMetric, JudgeModelOptions, LlmAsAJudgeCriterion
from google.adk.evaluation.final_response_match_v2 import FinalResponseMatchV2Evaluator
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types


class OfflineJudge(BaseLlm):
    model: str = "offline-test-judge"

    async def generate_content_async(self, llm_request, stream=False):
        prompt = llm_request.contents[0].parts[0].text
        if "OFFLINE_JUDGE_ERROR" in prompt:
            raise RuntimeError("deliberate judge failure; no network call")
        verdict = "invalid" if "OFFLINE_INVALID" in prompt else "valid"
        yield LlmResponse(
            content=types.Content(
                parts=[types.Part(text=json.dumps({"is_the_agent_response_valid": verdict}))]
            )
        )


def invocation(tag):
    return Invocation(
        user_content=types.Content(role="user", parts=[types.Part(text=tag)]),
        final_response=types.Content(role="model", parts=[types.Part(text="sample")]),
    )


async def main():
    evaluator = FinalResponseMatchV2Evaluator(
        EvalMetric(
            metric_name="final_response_match_v2",
            threshold=0.8,
            criterion=LlmAsAJudgeCriterion(
                threshold=0.8,
                judge_model_options=JudgeModelOptions(judge_model=OfflineJudge(), num_samples=1),
            ),
        )
    )
    print("ADK", version("google-adk"))
    with TemporaryDirectory() as tmp:
        for name, other, want in [
            ("fully scored pass", "OFFLINE_VALID", 0),
            ("valid negative grade", "OFFLINE_INVALID", 1),
            ("partial judge failure", "OFFLINE_JUDGE_ERROR", 1),
        ]:
            inputs = [invocation("OFFLINE_VALID_A"), invocation(other)]
            result = await evaluator.evaluate_invocations(inputs, inputs)
            p = Path(tmp) / "adk.json"
            p.write_text(result.model_dump_json())
            cli = run(
                [
                    sys.executable,
                    "-m",
                    "observatory.adk_gate",
                    str(p),
                    "--expected-count",
                    "2",
                    "--threshold",
                    "0.8",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            gate = json.loads(cli.stdout)
            print(
                json.dumps(
                    {
                        "case": name,
                        "upstream_status": result.overall_eval_status.name,
                        "upstream_score": result.overall_score,
                        "rows": [r.eval_status.name for r in result.per_invocation_results],
                        "gate": gate,
                        "exit": cli.returncode,
                    }
                ),
                flush=True,
            )
            assert cli.returncode == want


if __name__ == "__main__":
    asyncio.run(main())

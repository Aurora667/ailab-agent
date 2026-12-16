"""AILab - Real Supervisor PTC Integration Test."""

import asyncio
import json
import time

from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(
    __file__
).resolve().parents[4]

load_dotenv(PROJECT_ROOT / ".env")


from langchain_deepseek import ChatDeepSeek

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from langchain_core.callbacks import (
    BaseCallbackHandler,
)

from settings import MODEL_NAME

from agents.supervisor import build_supervisor

from ptc.registry import get_ptc_tool_names


# ==================================================
# 1. Trace actual tool executions
# ==================================================

class ToolTraceHandler(BaseCallbackHandler):

    def __init__(self):

        self.tool_calls = []

    def on_tool_start(
        self,
        serialized,
        input_str,
        **kwargs,
    ):

        serialized = serialized or {}

        name = (
            serialized.get("name")
            or kwargs.get("name")
            or "unknown"
        )

        self.tool_calls.append(name)

        print(
            f"[Actual Tool Execution] {name}"
        )


# ==================================================
# 2. Real business task
# ==================================================

QUESTION = """
请查询当前平台支持的分类模型。

根据真实模型列表，查询其中随机森林 RF 和
支持向量机 SVM 的参数规范及默认参数。

比较两个模型的主要参数、默认值和可配置范围，
并给出简要的模型选型建议。

这只是模型参数咨询，不执行建模、数据预处理或训练。
如果工具返回错误或模型不受支持，请如实说明。
"""


# ==================================================
# 3. Supervisor integration test
# ==================================================

async def run_test(mode):

    print("\n" + "=" * 60)
    print(f"SUPERVISOR MODE: {mode.upper()}")
    print("=" * 60)

    trace = ToolTraceHandler()

    model = ChatDeepSeek(
        model=MODEL_NAME,
    )

    agent = build_supervisor(
        model,
        tool_calling_mode=mode,
    )

    started = time.perf_counter()

    result = await agent.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": QUESTION,
                }
            ]
        },
        config={
            "callbacks": [trace],
            "recursion_limit": 35,
        },
    )

    elapsed = time.perf_counter() - started

    llm_calls = 0
    input_tokens = 0
    output_tokens = 0
    cache_read_tokens = 0
    reasoning_tokens = 0

    model_tool_calls = []

    for message in result["messages"]:

        if isinstance(message, AIMessage):

            llm_calls += 1

            usage = message.usage_metadata or {}

            input_tokens += usage.get(
                "input_tokens", 0
            )

            output_tokens += usage.get(
                "output_tokens", 0
            )

            cache_read_tokens += (
                usage.get(
                    "input_token_details", {}
                ) or {}
            ).get("cache_read", 0)

            reasoning_tokens += (
                usage.get(
                    "output_token_details", {}
                ) or {}
            ).get("reasoning", 0)

            for call in message.tool_calls:

                name = call["name"]

                model_tool_calls.append(name)

                print(
                    f"\n[Supervisor Tool Call] "
                    f"{name}"
                )

                if name == "run_code":

                    print(
                        call["args"].get(
                            "code", ""
                        )
                    )

        elif isinstance(message, ToolMessage):

            print(
                f"\n[Tool Result] "
                f"{message.name}"
            )

            print(
                str(message.content)[:2000]
            )

    print("\n[Final Answer]")

    answer = result["messages"][-1].content

    print(answer)

    metrics = {

        "mode": mode,

        "supervisor_llm_calls": llm_calls,

        "supervisor_tool_calls": len(
            model_tool_calls
        ),

        "supervisor_input_tokens": input_tokens,

        "supervisor_output_tokens": output_tokens,

        "supervisor_total_tokens": (
            input_tokens + output_tokens
        ),

        "cache_read_tokens": cache_read_tokens,

        "reasoning_tokens": reasoning_tokens,

        "observed_tool_executions": (
            trace.tool_calls
        ),

        "run_code_used": (
            "run_code" in model_tool_calls
        ),

        "elapsed_seconds": round(
            elapsed, 3
        ),
    }

    print("\n[Metrics]")

    print(
        json.dumps(
            metrics,
            ensure_ascii=False,
            indent=2,
        )
    )

    if mode == "native":

        assert not metrics["run_code_used"]

    if mode == "ptc":

        if metrics["run_code_used"]:

            print("[PASS] Supervisor used PTC")

        else:

            print(
                "[WARN] Supervisor chose native "
                "tools instead of run_code"
            )

    assert "train_model" not in (
        trace.tool_calls
    )

    assert isinstance(
        result["messages"][-1],
        AIMessage,
    )

    return metrics


# ==================================================
# 4. Benchmark
# ==================================================

async def main():

    print("=" * 60)
    print("AILab - Real Supervisor PTC Test")
    print("=" * 60)

    names = set(get_ptc_tool_names())

    assert names == {
        "list_models",
        "get_model_parameters",
        "get_default_parameters",
        "get_model_link",
        "validate_config",
    }

    print(
        "[PASS] PTC allowlist:",
        sorted(names),
    )

    native = await run_test("native")

    ptc = await run_test("ptc")

    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    print(
        f"{'Metric':<30}"
        f"{'Native':>12}"
        f"{'PTC':>12}"
    )

    for key in (
        "supervisor_llm_calls",
        "supervisor_tool_calls",
        "supervisor_input_tokens",
        "supervisor_output_tokens",
        "supervisor_total_tokens",
        "cache_read_tokens",
        "reasoning_tokens",
        "elapsed_seconds",
    ):

        print(
            f"{key:<30}"
            f"{native[key]:>12}"
            f"{ptc[key]:>12}"
        )

    if ptc["run_code_used"]:

        print(
            "\n[PASS] PTC selected. "
            "Inspect actual tool executions "
            "and business results."
        )

    else:

        print(
            "\n[WARN] PTC integration built, "
            "but PTC execution was not exercised."
        )

    print(
        "\nSUPERVISOR INTEGRATION TEST FINISHED"
    )


if __name__ == "__main__":

    asyncio.run(main())
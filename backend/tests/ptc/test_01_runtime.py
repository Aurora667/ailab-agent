"""AILab - Native vs Programmatic Tool Calling Test."""

import asyncio
import json
import time
from pathlib import Path

from dotenv import load_dotenv

from deepagents import create_deep_agent
from langchain.tools import tool
from langchain_core.messages import AIMessage, ToolMessage
from langchain_deepseek import ChatDeepSeek

from langchain_quickjs import CodeInterpreterMiddleware


# ==================================================
# 1. Environment
# ==================================================

PROJECT_ROOT = Path(__file__).resolve().parents[4]

load_dotenv(PROJECT_ROOT / ".env")


# ==================================================
# 2. Mock business tools
# ==================================================

def build_test_tools(call_log):

    @tool
    async def get_demo_models() -> str:
        """获取当前平台支持的演示模型列表。"""

        call_log.append("get_demo_models")

        return json.dumps([
            "RandomForest",
            "ExtraTrees",
            "GradientBoosting",
            "AdaBoost",
        ])

    @tool
    async def get_demo_model_parameters(
        model_name: str,
    ) -> str:
        """查询指定模型支持的最大 n_estimators。"""

        call_log.append(
            f"get_demo_model_parameters:{model_name}"
        )

        models = {
            "RandomForest": 500,
            "ExtraTrees": 800,
            "GradientBoosting": 200,
            "AdaBoost": 100,
        }

        if model_name not in models:
            return json.dumps({
                "error": "Unknown model"
            })

        return json.dumps({
            "model_name": model_name,
            "max_n_estimators": models[model_name],
        })

    return [
        get_demo_models,
        get_demo_model_parameters,
    ]


# ==================================================
# 3. Build Native / PTC Agent
# ==================================================

def build_agent(mode, call_log):

    tools = build_test_tools(call_log)

    middleware = []

    system_prompt = """
你是 AILab 模型参数查询助手。

必须使用真实工具返回的信息完成任务，
不得根据自身知识猜测模型参数。

首先查询模型列表，再查询列表中所有模型的参数，
最后筛选满足条件的模型。
"""

    if mode == "ptc":

        middleware.append(
            CodeInterpreterMiddleware(
                tool_name="run_code",

                ptc=[
                    "get_demo_models",
                    "get_demo_model_parameters",
                ],

                # 禁用隐式 SubAgent 调度入口
                subagents=False,

                # 每次执行使用独立 JS 上下文
                mode="call",

                timeout=10.0,

                memory_limit=64 * 1024 * 1024,

                max_ptc_calls=20,

                max_result_chars=8000,
            )
        )

        system_prompt += """
本次测试使用 Programmatic Tool Calling。

必须通过 run_code 编写 JavaScript 程序，
调用已提供的业务工具。

在同一次程序执行中完成：
1. 获取模型列表。
2. 遍历列表并查询全部模型参数。
3. 筛选符合要求的模型。
4. 返回筛选结果。

工具返回字符串时，使用 JSON.parse 解析。
不要将上述操作拆成多次模型工具调用。
"""

    else:

        system_prompt += """
本次测试使用原生 Tool Calling。
可以并行调用彼此独立的业务工具。
"""

    model = ChatDeepSeek(
        model="deepseek-flash",
    )

    return create_deep_agent(
        model=model,
        tools=tools,
        middleware=middleware,
        system_prompt=system_prompt,
    )


# ==================================================
# 4. Execute and collect metrics
# ==================================================

async def run_test(mode):

    call_log = []

    agent = build_agent(
        mode,
        call_log,
    )

    print("\n" + "=" * 60)
    print(f"Mode: {mode.upper()}")
    print("=" * 60)

    started = time.perf_counter()

    result = await agent.ainvoke({
        "messages": [
            {
                "role": "user",
                "content": (
                    "查询平台支持的全部演示模型，"
                    "逐个获取模型参数，"
                    "筛选出最大 n_estimators "
                    "大于等于 300 的模型，"
                    "并列出对应的最大参数值。"
                ),
            }
        ]
    })

    elapsed = time.perf_counter() - started

    llm_calls = 0
    input_tokens = 0
    output_tokens = 0
    reasoning_tokens = 0
    cache_read_tokens = 0
    native_tool_calls = 0

    run_code_used = False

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

            reasoning_tokens += (
                usage.get(
                    "output_token_details", {}
                ) or {}
            ).get("reasoning", 0)

            cache_read_tokens += (
                usage.get(
                    "input_token_details", {}
                ) or {}
            ).get("cache_read", 0)

            for call in message.tool_calls:

                native_tool_calls += 1

                print(
                    f"[LLM Tool Call] "
                    f"{call['name']}"
                )

                if call["name"] == "run_code":

                    run_code_used = True

                    print(json.dumps(
                        call["args"],
                        ensure_ascii=False,
                        indent=2,
                    ))

        elif isinstance(message, ToolMessage):

            print(
                f"[Tool Result] "
                f"{message.name}"
            )

            print(message.content)

    answer = result["messages"][-1].content

    print("\n[Final Answer]")
    print(answer)

    print("\n[Real Business Tool Calls]")

    for index, call in enumerate(call_log, 1):
        print(f"{index}. {call}")

    # 检查真实工具执行情况
    expected = {
        "get_demo_models",
        "get_demo_model_parameters:RandomForest",
        "get_demo_model_parameters:ExtraTrees",
        "get_demo_model_parameters:GradientBoosting",
        "get_demo_model_parameters:AdaBoost",
    }

    assert set(call_log) == expected, (
        "Not all required business tools executed"
    )

    assert "RandomForest" in str(answer)
    assert "ExtraTrees" in str(answer)

    if mode == "ptc":

        assert run_code_used, (
            "PTC run_code was not used"
        )

        assert native_tool_calls == 1, (
            "PTC did not complete the workflow "
            "inside a single tool call"
        )

    metrics = {
        "mode": mode,
        "llm_calls": llm_calls,
        "model_tool_calls": native_tool_calls,
        "real_business_calls": len(call_log),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning_tokens,
        "cache_read_tokens": cache_read_tokens,
        "total_tokens": (
            input_tokens + output_tokens
        ),
        "elapsed_seconds": round(elapsed, 3),
    }

    print("\n[Metrics]")

    print(json.dumps(
        metrics,
        indent=2,
        ensure_ascii=False,
    ))

    return metrics


# ==================================================
# 5. Benchmark
# ==================================================

async def main():

    print("=" * 60)
    print("AILab - PTC Runtime Test")
    print("=" * 60)

    native = await run_test("native")

    ptc = await run_test("ptc")

    print("\n" + "=" * 60)
    print("BENCHMARK SUMMARY")
    print("=" * 60)

    print(
        f"{'Metric':<25}"
        f"{'Native':>15}"
        f"{'PTC':>15}"
    )

    for key in (
        "llm_calls",
        "model_tool_calls",
        "real_business_calls",
        "input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "cache_read_tokens",
        "total_tokens",
        "elapsed_seconds",
    ):

        print(
            f"{key:<25}"
            f"{native[key]:>15}"
            f"{ptc[key]:>15}"
        )

    print("=" * 60)
    print("ALL PTC RUNTIME TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
"""Phase 05 - Native Context Engineering Test.

使用可控测试模型：
- 不消耗真实 LLM Token
- 验证原生工具参数截断
- 验证原生工具结果卸载
- 验证卸载文件按需恢复
- 验证同步与异步 Agent Loop
"""

import asyncio
import logging

from typing import Any

from unittest.mock import patch

from pydantic import Field

from deepagents import create_deep_agent

from deepagents.middleware.summarization import (
    SummarizationMiddleware,
)

from langchain_core.language_models.chat_models import (
    BaseChatModel,
)

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)

from langchain_core.outputs import (
    ChatGeneration,
    ChatResult,
)

from sandbox_manager.function_03_docker_backend import (
    DockerSandboxBackend,
)

from sandbox_manager.function_04_context import (
    build_workspace_context_middleware,
)


logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
)


# ==================================================
# 1. 测试数据
# ==================================================

SCRIPT_PATH = "/workspace/context_demo.py"

CAPTURE_PATH = (
    "/large_tool_results/call_execute"
)

# 生成超过截断阈值的合法 Python 文件
LONG_CODE = (
    "# Context engineering test\n"
    + "# Long argument content\n" * 150
    + "\n"
    + "for i in range(300):\n"
    + "    print(f'row-{i:04d}: AILab Sandbox')\n"
)

EXPECTED_OUTPUT = "".join(
    f"row-{i:04d}: AILab Sandbox\n"
    for i in range(300)
)


# ==================================================
# 2. 构造确定性的测试模型
# ==================================================

class ContextTestModel(BaseChatModel):

    responses: list[AIMessage] = Field(
        default_factory=list
    )

    received: list[list[Any]] = Field(
        default_factory=list
    )

    cursor: int = 0

    @property
    def _llm_type(self) -> str:

        return "ailab-context-test"

    def bind_tools(
        self,
        tools,
        **kwargs,
    ):

        # 测试模型不需要真实工具 Schema 推理
        return self

    def _generate(
        self,
        messages,
        stop=None,
        run_manager=None,
        **kwargs,
    ):

        # 记录真正传入模型的消息
        self.received.append(
            list(messages)
        )

        if self.cursor >= len(self.responses):

            raise AssertionError(
                "Unexpected extra model call."
            )

        response = self.responses[
            self.cursor
        ].model_copy(deep=True)

        self.cursor += 1

        return ChatResult(

            generations=[
                ChatGeneration(
                    message=response
                )
            ]
        )


# ==================================================
# 3. 固定 Agent 执行流程
# ==================================================

def build_test_model():

    return ContextTestModel(

        responses=[

            # Round 1: 写入长代码
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "write_file",
                        "args": {
                            "file_path": SCRIPT_PATH,
                            "content": LONG_CODE,
                        },
                        "id": "call_write",
                        "type": "tool_call",
                    }
                ],
            ),

            # Round 2: 执行代码
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "execute",
                        "args": {
                            "command": (
                                f"python {SCRIPT_PATH}"
                            )
                        },
                        "id": "call_execute",
                        "type": "tool_call",
                    }
                ],
            ),

            # Round 3: 读取卸载结果的中间部分
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_file",
                        "args": {
                            "file_path": CAPTURE_PATH,
                            "offset": 150,
                            "limit": 3,
                        },
                        "id": "call_read",
                        "type": "tool_call",
                    }
                ],
            ),

            # Round 4: 最终回答
            AIMessage(
                content="Context test completed."
            ),
        ]
    )


# ==================================================
# 4. 构建测试 Agent
# ==================================================

def build_test_agent(model, backend):

    middleware = (
        build_workspace_context_middleware(

            model=model,

            backend=backend,

            # 测试时故意降低触发条件
            truncate_trigger=5,

            truncate_keep=2,

            max_argument_length=2000,

            tool_token_limit=512,
        )
    )

    return create_deep_agent(

        model=model,

        backend=backend,

        middleware=middleware,

        system_prompt=(
            "You are a context engineering test agent."
        ),

        checkpointer=False,

        name="context-test-agent",
    )


# ==================================================
# 5. 消息定位辅助函数
# ==================================================

def find_tool_call(messages, call_id):

    for message in messages:

        if not isinstance(message, AIMessage):
            continue

        for call in message.tool_calls:

            if call["id"] == call_id:
                return call

    raise AssertionError(
        f"Tool call not found: {call_id}"
    )


def find_tool_result(messages, call_id):

    for message in messages:

        if (
            isinstance(message, ToolMessage)
            and message.tool_call_id == call_id
        ):
            return message

    raise AssertionError(
        f"Tool result not found: {call_id}"
    )


# ==================================================
# 6. 检查参数截断行为
# ==================================================

def verify_argument_truncation(
    model,
    result,
    backend,
):

    assert len(model.received) == 4

    # 第二轮：写文件刚完成，保留完整参数
    recent_call = find_tool_call(

        model.received[1],

        "call_write",
    )

    assert (
        recent_call["args"]["content"]
        == LONG_CODE
    )

    print(
        "[PASS] Recent tool arguments preserved"
    )

    # 第三轮：较早的 write_file 参数被截断
    old_call = find_tool_call(

        model.received[2],

        "call_write",
    )

    shortened = old_call["args"]["content"]

    assert len(shortened) < len(LONG_CODE)

    assert "argument truncated" in shortened

    assert shortened.startswith(
        LONG_CODE[:20]
    )

    assert (
        old_call["args"]["file_path"]
        == SCRIPT_PATH
    )

    print(
        "[PASS] Native old argument truncation"
    )

    print(
        "[Argument length]",
        len(LONG_CODE),
        "->",
        len(shortened),
    )

    print(
        "[Truncated argument]",
        repr(shortened),
    )

    # 原始 Graph State 必须保持完整
    original_call = find_tool_call(

        result["messages"],

        "call_write",
    )

    assert (
        original_call["args"]["content"]
        == LONG_CODE
    )

    print(
        "[PASS] Original graph messages preserved"
    )

    # 容器中的实际 Python 文件也必须保持完整
    download = backend.download_files([

        SCRIPT_PATH,

    ])[0]

    assert download.error is None

    assert (
        download.content.decode("utf-8")
        == LONG_CODE
    )

    print(
        "[PASS] Original Python file preserved"
    )


# ==================================================
# 7. 检查原生工具结果卸载
# ==================================================

def verify_result_eviction(
    model,
    result,
    backend,
):

    execute_result = find_tool_result(

        model.received[2],

        "call_execute",
    )

    preview = str(
        execute_result.content
    )

    print("\n[Actual ToolMessage Preview]")

    print(preview)

    assert "row-0000" in preview

    assert "row-0299" in preview

    assert "row-0150" not in preview

    assert CAPTURE_PATH in preview

    artifact = execute_result.artifact

    assert isinstance(artifact, dict)

    assert artifact.get("exit_code") == 0

    assert (
        artifact.get("output_file")
        == CAPTURE_PATH
    )

    print(
        "[PASS] Native execute result eviction"
    )

    print(
        "[PASS] Output path and exit code preserved"
    )

    download = backend.download_files([

        CAPTURE_PATH,

    ])[0]

    assert download.error is None

    assert (
        download.content.decode("utf-8")
        == EXPECTED_OUTPUT
    )

    print(
        "[PASS] Full tool result preserved"
    )

    # 只恢复指定三行
    read_result = find_tool_result(

        model.received[3],

        "call_read",
    )

    reloaded = str(
        read_result.content
    )

    print("\n[Reloaded ToolMessage]")

    print(reloaded)

    for index in range(150, 153):

        assert (
            f"row-{index:04d}"
            in reloaded
        )

    assert "row-0149" not in reloaded

    assert "row-0153" not in reloaded

    print(
        "[PASS] Native paginated result recovery"
    )


# ==================================================
# 8. 确认没有摘要调用
# ==================================================

def verify_no_summary(
    model,
    result,
):

    assert model.cursor == 4

    assert len(model.received) == 4

    assert not result.get(
        "_summarization_event"
    )

    for messages in model.received:

        for message in messages:

            assert (
                message.additional_kwargs.get(
                    "lc_source"
                )
                != "summarization"
            )

    print(
        "[PASS] No conversation summarization"
    )

    assert (
        result["messages"][-1].content
        == "Context test completed."
    )


# ==================================================
# 9. 统一测试入口
# ==================================================

def run_test(*, asynchronous=False):

    label = (
        "ASYNC"
        if asynchronous
        else "SYNC"
    )

    print("\n" + "=" * 60)

    print(f"Context Engineering - {label}")

    print("=" * 60)

    model = build_test_model()

    with DockerSandboxBackend() as backend:

        agent = build_test_agent(
            model,
            backend,
        )

        input_state = {

            "messages": [

                HumanMessage(
                    content=(
                        "Run the context engineering test."
                    )
                )
            ]
        }

        # 摘要方法若被调用，直接使测试失败
        with (
            patch.object(

                SummarizationMiddleware,

                "_create_summary",

                side_effect=AssertionError(
                    "Unexpected sync summarization"
                ),
            ),

            patch.object(

                SummarizationMiddleware,

                "_acreate_summary",

                side_effect=AssertionError(
                    "Unexpected async summarization"
                ),
            ),
        ):

            if asynchronous:

                result = asyncio.run(

                    agent.ainvoke(
                        input_state
                    )
                )

            else:

                result = agent.invoke(
                    input_state
                )

        verify_argument_truncation(
            model,
            result,
            backend,
        )

        verify_result_eviction(
            model,
            result,
            backend,
        )

        verify_no_summary(
            model,
            result,
        )

    print(
        f"\n[PASS] {label} context engineering"
    )


if __name__ == "__main__":

    run_test(
        asynchronous=False
    )

    run_test(
        asynchronous=True
    )

    print("\n" + "=" * 60)

    print(
        "ALL CONTEXT ENGINEERING TESTS PASSED"
    )

    print("=" * 60)
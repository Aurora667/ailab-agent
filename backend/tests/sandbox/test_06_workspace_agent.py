"""Phase 06 - Real Workspace Agent Test.

验证：
1. 完整 Excel 文件输入。
2. DeepAgents 原生 Skill 渐进式加载。
3. DeepSeek 自主生成 Python。
4. 原生 Sandbox Tools 执行代码。
5. 文件消息与多轮工具调用兼容。
6. 真实 Excel 导出及独立校验。
"""

import asyncio
import json

from unittest.mock import patch

from deepagents.profiles import (
    HarnessProfile,
    GeneralPurposeSubagentProfile,
    register_harness_profile,
)

from langchain_core.messages import (
    AIMessage,
    ToolMessage,
)

from services.deepseek_file_model import (
    ChatDeepSeekWithFiles,
)

from sandbox_manager.function_03_docker_backend import (
    DockerSandboxBackend,
    docker_control,
)

from agents.workspace_agent import (
    build_workspace_agent,
    build_workspace_message,
    WORKSPACE_SKILLS_DIR,
)

# 复用已经验证的 Files API 测试工具
from tests.sandbox.test_01_deepseek_files import (
    API_KEY,
    MODEL_NAME,
    create_demo_excel,
    upload_excel,
    delete_remote_file,
)

# 复用确定性的独立 Excel 校验程序
from tests.sandbox.test_03_docker_runtime import (
    INPUT_FILE,
    WORK_DIR,
    validate_excel,
)


TASK = """
请处理上传的 Excel 工作簿，完成以下任务：

1. 在 Sales_Data 工作表中新增 Revenue 列。
2. Revenue 等于 Quantity 乘以 Price，
   本次请保存计算后的数值。
3. 创建 Department_Summary 工作表，
   按部门汇总销售额。
4. 汇总表的前两列为 Department 和 Total Revenue，
   每个部门一行，不需要额外的总计行。
5. 在汇总工作表中添加 Excel 原生柱状图。
6. 保留原始数据列及 Verification 工作表。
7. 保存至 /output/sales_processed.xlsx。
8. 重新打开生成的文件，验证计算结果和工作表。

请真实执行任务，而不是仅返回代码。
"""


# ==================================================
# 1. 创建真实模型
# ==================================================

def build_model():

    # 仅在独立测试进程中注册
    # 不改变现有 Supervisor 的构造代码
    register_harness_profile(

        f"deepseek:{MODEL_NAME}",

        HarnessProfile(

            general_purpose_subagent=(
                GeneralPurposeSubagentProfile(
                    enabled=False
                )
            )
        ),
    )

    return ChatDeepSeekWithFiles(

        model=MODEL_NAME,

        api_key=API_KEY,

        timeout=120,

        max_retries=0,

        # 避免之前 4096 tokens
        # 导致 Python 代码生成不完整
        max_tokens=16384,
    )


# ==================================================
# 2. 验证 Skill 注入
# ==================================================

def verify_skill_mount(backend):

    skill_path = (
        "/skills/xlsx/SKILL.md"
    )

    result = backend.execute(

        f"test -r {skill_path} "
        f"&& test ! -w {skill_path}"
    )

    assert result.exit_code == 0, result

    download = backend.download_files([

        skill_path

    ])[0]

    assert download.error is None

    original = (
        WORKSPACE_SKILLS_DIR
        / "xlsx"
        / "SKILL.md"
    ).read_bytes()

    assert download.content == original

    print("[PASS] XLSX Skill mounted read-only")


# ==================================================
# 3. 检查 Agent 实际调用过程
# ==================================================

def inspect_agent_messages(result):

    tool_calls = []

    tool_results = []

    total_input = 0

    total_output = 0

    total_cache_read = 0

    model_calls = 0

    print("\n[Agent Execution Trace]")

    for message in result["messages"]:

        if isinstance(message, AIMessage):

            model_calls += 1

            usage = (
                message.usage_metadata or {}
            )

            total_input += usage.get(
                "input_tokens", 0
            )

            total_output += usage.get(
                "output_tokens", 0
            )

            total_cache_read += (

                usage.get(
                    "input_token_details", {}
                ).get(
                    "cache_read", 0
                ) or 0
            )

            for call in message.tool_calls:

                tool_calls.append(call)

                args = call.get("args", {})

                print(
                    "[Tool Call]",
                    call["name"],
                )

                # 避免在终端重复打印几千行代码
                if call["name"] == "write_file":

                    print(
                        "  file_path:",
                        args.get("file_path"),
                    )

                    print(
                        "  content length:",
                        len(
                            args.get("content", "")
                        ),
                    )

                else:

                    preview = json.dumps(
                        args,
                        ensure_ascii=False,
                        default=str,
                    )

                    print(
                        "  args:",
                        preview[:500],
                    )

        elif isinstance(message, ToolMessage):

            tool_results.append(message)

            print(
                "[Tool Result]",
                message.name,
                "| status:",
                message.status,
            )

            print(
                str(message.content)[:800]
            )

    # 必须真正执行过 Sandbox 命令
    assert any(

        call["name"] == "execute"

        for call in tool_calls
    )

    print("[PASS] Native execution tool called")

    # 检查模型是否按需读取了 Skill
    skill_reads = [

        call

        for call in tool_calls

        if (
            call["name"] == "read_file"

            and call.get("args", {}).get(
                "file_path"
            ) == "/skills/xlsx/SKILL.md"
        )
    ]

    skill_read_success = any(

        result.tool_call_id == call["id"]

        and result.status == "success"

        and "openpyxl" in str(result.content)

        for call in skill_reads

        for result in tool_results
    )

    assert skill_read_success, (
        "The agent did not successfully "
        "load the XLSX Skill."
    )

    print("[PASS] Progressive XLSX Skill loading")

    assert isinstance(
        result["messages"][-1],
        AIMessage,
    )

    assert not result["messages"][-1].tool_calls

    assert (
        result["messages"][-1]
        .response_metadata
        .get("finish_reason")
        != "length"
    )

    print("\n[Usage Summary]")

    print("Model calls:", model_calls)

    print("Tool calls:", len(tool_calls))

    print("Input tokens:", total_input)

    print("Output tokens:", total_output)

    print("Total tokens:", total_input + total_output)

    print("Cache read tokens:", total_cache_read)

    if total_input:

        print(
            "Cache hit rate:",
            f"{total_cache_read / total_input:.2%}",
        )

    print("\n[Workspace Agent Final Answer]")

    print(result["messages"][-1].content)


# ==================================================
# 4. 真实运行 Agent
# ==================================================

async def execute_agent(
    model,
    backend,
    file_id,
):

    agent = build_workspace_agent(
        model,
        backend,
    )

    message = build_workspace_message(

        task=TASK,

        filename=INPUT_FILE.name,

        file_id=file_id,
    )

    request_audit = []

    original_method = (
        ChatDeepSeekWithFiles
        ._get_request_payload
    )

    # 测试专用审计：
    # 检查最终发送给 DeepSeek 的请求。
    # 不修改生产模型的实现。
    def audited_payload(
        self,
        input_,
        **kwargs,
    ):

        payload = original_method(
            self,
            input_,
            **kwargs,
        )

        file_blocks = []

        for msg in payload.get(
            "messages", []
        ):

            content = msg.get("content")

            if (
                msg.get("role") == "user"

                and isinstance(content, list)
            ):

                file_blocks.extend([

                    block

                    for block in content

                    if (
                        isinstance(block, dict)

                        and block.get("type")
                        == "file"
                    )
                ])

        # 验证 file_id 没有被框架丢弃或重新嵌套
        assert any(

            block.get("file_id") == file_id

            for block in file_blocks

        ), "DeepSeek file_id lost in Agent Loop."

        tool_names = [

            tool.get("function", {}).get("name")

            for tool in payload.get("tools", [])

            if isinstance(tool, dict)
        ]

        # 防止 Workspace Agent 再委派给通用子 Agent
        assert "task" not in tool_names

        request_audit.append({

            "file_reference_count": len(
                file_blocks
            ),

            "tool_names": tool_names,
        })

        print(
            "[Model Request]",
            len(request_audit),
            "| file_id preserved",
            "| tools:",
            tool_names,
        )

        return payload

    with patch.object(

        ChatDeepSeekWithFiles,

        "_get_request_payload",

        audited_payload,
    ):

        result = await agent.ainvoke(

            {
                "messages": [message],
            },

            config={
                "recursion_limit": 80,
            },
        )

    assert len(request_audit) >= 2

    print(
        "[PASS] File reference preserved "
        "across multiple model requests"
    )

    return result


# ==================================================
# 5. 导出真实 Excel
# ==================================================

def export_artifact(backend):

    response = backend.download_files([

        "/output/sales_processed.xlsx",

    ])[0]

    assert response.error is None, response

    assert response.content is not None

    assert response.content.startswith(b"PK")

    # 这里使用已知安全的测试数据，
    # 在宿主机进行独立业务校验
    validate_excel(
        response.content
    )

    output_path = (

        WORK_DIR

        / "sales_processed_agent.xlsx"
    )

    output_path.write_bytes(
        response.content
    )

    print("\n[PASS] Agent-generated Excel validated")

    print("[Saved Artifact]", output_path)


# ==================================================
# 6. 主流程
# ==================================================

def main():

    print("=" * 60)

    print("AILab Real Workspace Agent Test")

    print("=" * 60)

    # 自动创建全新的测试 Excel
    create_demo_excel()

    original = INPUT_FILE.read_bytes()

    file_id = None

    try:

        # 上传完整 Excel 至 DeepSeek
        file_id = upload_excel()

        model = build_model()

        backend = DockerSandboxBackend(

            input_files={

                INPUT_FILE.name: original,
            },

            skills_dir=WORKSPACE_SKILLS_DIR,
        )

        with backend:

            print(
                "[Sandbox ID]",
                backend.id,
            )

            verify_skill_mount(backend)

            # 让真实 DeepSeek Agent 自主完成任务
            result = asyncio.run(

                execute_agent(

                    model,

                    backend,

                    file_id,
                )
            )

            inspect_agent_messages(result)

            export_artifact(backend)

            # 原始工作簿不能被修改
            source = backend.download_files([

                f"/input/{INPUT_FILE.name}",

            ])[0]

            assert source.error is None

            assert source.content == original

            assert INPUT_FILE.read_bytes() == original

            print("[PASS] Original Excel preserved")

        remaining = docker_control(

            "ps",

            "-a",

            "--filter",

            f"name={backend.name}",

            "--format",

            "{{.Names}}",
        )

        assert (
            backend.name
            not in remaining.splitlines()
        )

        print("[PASS] Sandbox destroyed")

    finally:

        if file_id:

            delete_remote_file(file_id)

    print("\n" + "=" * 60)

    print(
        "ALL WORKSPACE AGENT TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    main()
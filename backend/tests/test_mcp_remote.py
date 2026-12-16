"""AILab Remote MCP Integration Test."""

import asyncio
import json
import time

from langchain_mcp_adapters.client import (
    MultiServerMCPClient,
)


# ==================================================
# 1. MCP Server 配置
# ==================================================

MCP_SERVER_NAME = "langchain-docs"

MCP_SERVER_URL = "https://docs.langchain.com/mcp"


MCP_CONFIG = {

    MCP_SERVER_NAME: {

        "transport": "streamable_http",

        "url": MCP_SERVER_URL,

    }

}


# ==================================================
# 2. Remote MCP 测试
# ==================================================

async def main():

    print("\n========== MCP SERVER CONFIG ==========")

    print(
        json.dumps(
            MCP_CONFIG,
            ensure_ascii=False,
            indent=2,
        )
    )


    # ----------------------------------------------
    # 创建 MCP Client
    # ----------------------------------------------

    client = MultiServerMCPClient(
        MCP_CONFIG
    )


    # ==================================================
    # 3. 自动发现远程 MCP Tools
    # ==================================================

    print("\n========== MCP TOOL DISCOVERY ==========")

    start_time = time.perf_counter()

    tools = await asyncio.wait_for(

        client.get_tools(),

        timeout=60,

    )

    discovery_ms = (
        time.perf_counter() - start_time
    ) * 1000

    print("Total tools:", len(tools))

    print(
        f"Discovery latency: {discovery_ms:.2f} ms"
    )

    if not tools:
        raise RuntimeError(
            "No MCP tools discovered."
        )


    # ----------------------------------------------
    # 打印每个工具的完整信息
    # ----------------------------------------------

    for index, tool in enumerate(tools, start=1):

        print("\n" + "=" * 60)

        print("Tool Index:", index)

        print("Tool Name:", tool.name)

        print("Tool Type:", type(tool).__name__)

        print("\nDescription:")

        print(tool.description)

        print("\nParameters:")

        print(
            json.dumps(
                tool.args,
                ensure_ascii=False,
                indent=2,
            )
        )

    print("\n[PASS] MCP Tool Discovery")


    # ==================================================
    # 4. 选择官方文档搜索工具
    # ==================================================

    search_tool = next(

        (
            tool
            for tool in tools
            if tool.name == "search_docs_by_lang_chain"
        ),

        None,

    )

    if search_tool is None:

        raise RuntimeError(
            "LangChain documentation search tool not found."
        )

    if "query" not in search_tool.args:

        raise RuntimeError(
            "Unexpected search tool schema."
        )


    # ==================================================
    # 5. 实际调用远程 MCP Tool
    # ==================================================

    query = (
        "How does DeepAgents SkillsMiddleware implement "
        "progressive disclosure of SKILL.md instructions "
        "and additional reference files?"
    )

    print("\n========== MCP TOOL CALL ==========")

    print("Tool:", search_tool.name)

    print("Query:", query)


    start_time = time.perf_counter()


    result = await asyncio.wait_for(

        search_tool.ainvoke({

            "name": search_tool.name,

            "args": {
                "query": query,
            },

            "id": "ailab-mcp-remote-001",

            "type": "tool_call",

        }),

        timeout=120,

    )


    call_ms = (
        time.perf_counter() - start_time
    ) * 1000


    # ==================================================
    # 6. 检查工具返回结果
    # ==================================================

    print("\n========== MCP TOOL RESULT ==========")

    print("Result Type:", type(result).__name__)

    print(
        "Tool Status:",
        getattr(result, "status", "unknown"),
    )

    print(
        f"Tool call latency: {call_ms:.2f} ms"
    )

    content = getattr(
        result,
        "content",
        result,
    )

    artifact = getattr(
        result,
        "artifact",
        None,
    )


    # ----------------------------------------------
    # 打印返回正文
    # ----------------------------------------------

    print("\nContent:")

    print(
        json.dumps(
            content,
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )


    # ----------------------------------------------
    # 打印附加结构化信息
    # ----------------------------------------------

    if artifact is not None:

        print("\nArtifact:")

        print(
            json.dumps(
                artifact,
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )


    # ==================================================
    # 7. 测试结果校验
    # ==================================================

    if getattr(result, "status", None) == "error":

        raise RuntimeError(
            "Remote MCP tool execution failed."
        )

    if not content:

        raise RuntimeError(
            "Remote MCP returned empty content."
        )

    print("\n[PASS] Remote MCP Tool Call")

    print(
        "[CHECK] Verify that the content contains "
        "relevant documentation and source URLs."
    )


    print("\n========== MCP TEST COMPLETED ==========")


if __name__ == "__main__":

    asyncio.run(main())
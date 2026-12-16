"""AILab MCP Manager Integration Test."""

import asyncio
import json
import time

from mcp_manager.function_01_config_parser import (
    parse_mcp_config,
)

from mcp_manager.function_02_client import (
    discover_tools,
    extract_tool_metadata,
    invoke_mcp_tool,
    create_mcp_client,
)

from mcp_manager.schemas import MCPServerConfig


# ==================================================
# 1. 模拟用户从网页粘贴的 JSON
# ==================================================

RAW_CONFIG = """
{
    "mcpServers": {
        "langchain-docs": {
            "type": "http",
            "url": "https://docs.langchain.com/mcp"
        }
    }
}
"""


async def main():

    # ==================================================
    # 2. JSON 配置解析
    # ==================================================

    print("\n========== CONFIG PARSER ==========")

    servers = parse_mcp_config(RAW_CONFIG)

    for server in servers:

        print(
            server.model_dump_json(indent=2)
        )

    print("[PASS] Config Parser")


    # ==================================================
    # 3. 未授权地址拦截测试
    # ==================================================

    unapproved_server = MCPServerConfig(

        name="unapproved",

        url="https://127.0.0.1/mcp",

    )

    try:

        create_mcp_client(unapproved_server)

    except ValueError:

        print("[PASS] Unapproved Endpoint Blocked")

    else:

        raise RuntimeError(
            "Endpoint security check failed."
        )


    # ==================================================
    # 4. MCP 工具发现
    # ==================================================

    server = servers[0]

    print("\n========== TOOL DISCOVERY ==========")

    start = time.perf_counter()

    tools = await discover_tools(server)

    discovery_ms = (
        time.perf_counter() - start
    ) * 1000

    print("Server:", server.name)

    print("Total tools:", len(tools))

    print(
        f"Discovery latency: {discovery_ms:.2f} ms"
    )


    # ==================================================
    # 5. 提取工具元数据
    # ==================================================

    metadata = [

        extract_tool_metadata(tool)

        for tool in tools

    ]

    for item in metadata:

        print("\n" + "=" * 60)

        print(item.model_dump_json(indent=2))

    print("\n[PASS] Tool Discovery")

    print("[PASS] Tool Metadata Extraction")


    # 检查是否能够进行 JSON 序列化
    serialized = json.dumps(

        [
            item.model_dump(mode="json")
            for item in metadata
        ],

        ensure_ascii=False,

    )

    assert isinstance(serialized, str)

    print("[PASS] Metadata Serialization")


    # ==================================================
    # 6. 选择本次允许测试的工具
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
            "Documentation search tool not found."
        )

    print("\n========== REMOTE TOOL CALL ==========")

    print("Tool:", search_tool.name)

    start = time.perf_counter()


    # ==================================================
    # 7. 使用单次独立连接执行远程调用
    # ==================================================

    result = await invoke_mcp_tool(

        search_tool,

        arguments={

            "query": (
                "How to dynamically register tools "
                "using LangChain agent middleware?"
            )

        },

    )

    call_ms = (
        time.perf_counter() - start
    ) * 1000

    print("Status:", result.status)

    print("Tool Call ID:", result.tool_call_id)

    print(f"Call latency: {call_ms:.2f} ms")

    if result.status == "error":

        raise RuntimeError(
            "Remote MCP tool call failed."
        )

    content = json.dumps(

        result.content,

        ensure_ascii=False,

        default=str,

    )

    if not result.content:

        raise RuntimeError(
            "Empty MCP tool result."
        )

    if "https://docs.langchain.com/" not in content:

        raise RuntimeError(
            "Expected documentation URL not found."
        )

    # 控制台只打印前 2000 个字符
    # 不影响实际 ToolMessage 的完整内容
    print("\nResult Preview:")

    print(content[:2000])

    print("\n[PASS] Remote MCP Tool Call")

    print("\n========== ALL TESTS COMPLETED ==========")


if __name__ == "__main__":

    asyncio.run(main())
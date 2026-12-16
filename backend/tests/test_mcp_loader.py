"""AILab MCP Tool Loader Tests."""

import asyncio
import json
import sys
import time

from unittest.mock import patch

from mcp_manager.function_02_client import (
    invoke_mcp_tool,
)

from mcp_manager.function_03_registry import (
    get_server,
)

from mcp_manager.function_04_tool_loader import (
    load_enabled_mcp_tools,
    get_enabled_mcp_tool,
    build_tool_name,
)


SEARCH_TOOL = "search_docs_by_lang_chain"


async def main():

    # ==================================================
    # 1. 读取真实安装记录
    # ==================================================

    record = get_server("langchain-docs")

    print("\n========== INSTALLED SERVER ==========")

    print("Server:", record.config.name)

    print("Enabled:", record.enabled)

    print("Discovered tools:", len(record.tools))

    print("Allowed tools:", record.allowed_tools)

    assert record.enabled, "Please enable the MCP first."

    assert SEARCH_TOOL in record.allowed_tools, (
        "Please authorize the search tool first."
    )


    # ==================================================
    # 2. 从缓存加载工具
    # ==================================================

    print("\n========== CACHED TOOL LOADING ==========")

    start = time.perf_counter()

    # 禁止工具发现，验证不会再次调用 tools/list
    with patch(
        "mcp_manager.function_02_client."
        "MultiServerMCPClient.get_tools",
        side_effect=AssertionError(
            "Unexpected remote tool discovery"
        ),
    ):

        tools = load_enabled_mcp_tools()

    elapsed_ms = (
        time.perf_counter() - start
    ) * 1000

    print("Total enabled tools:", len(tools))

    print(f"Local loading latency: {elapsed_ms:.2f} ms")

    for name, tool in tools.items():

        print("\nTool Name:", name)

        print("Tool Type:", type(tool).__name__)

        print("Metadata:", tool.metadata)

        print(
            "Parameters:",
            json.dumps(
                tool.args,
                ensure_ascii=False,
                indent=2,
            ),
        )

    search_name = build_tool_name(
        record.config,
        SEARCH_TOOL,
    )

    assert search_name in tools

    assert len(search_name) <= 64

    search_tool = tools[search_name]

    print("\n[PASS] Cached Tool Loading")

    print("[PASS] No Remote Tool Discovery")

    print("[PASS] Tool Namespace")


    # ==================================================
    # 3. 验证 Schema 完整保留
    # ==================================================

    original_metadata = next(

        item

        for item in record.tools

        if item.name == SEARCH_TOOL

    )

    assert (
        search_tool.args_schema
        == original_metadata.input_schema
    )

    print("[PASS] Schema Preservation")


    # ==================================================
    # 4. 模拟服务禁用
    # ==================================================

    disabled_record = record.model_copy(
        update={"enabled": False}
    )

    with patch(
        "mcp_manager.function_04_tool_loader.list_servers",
        return_value=[disabled_record],
    ):

        assert load_enabled_mcp_tools() == {}

        assert get_enabled_mcp_tool(
            search_name
        ) is None

    print("[PASS] Disabled Service Blocked")


    # ==================================================
    # 5. 模拟用户取消工具授权
    # ==================================================

    unauthorized_record = record.model_copy(
        update={"allowed_tools": []}
    )

    with patch(
        "mcp_manager.function_04_tool_loader.list_servers",
        return_value=[unauthorized_record],
    ):

        assert load_enabled_mcp_tools() == {}

    print("[PASS] Revoked Tool Blocked")


    # ==================================================
    # 6. 模拟非法工具授权
    # ==================================================

    invalid_record = record.model_copy(
        update={
            "allowed_tools": ["submit_feedback"]
        }
    )

    with patch(
        "mcp_manager.function_04_tool_loader.list_servers",
        return_value=[invalid_record],
    ):

        assert load_enabled_mcp_tools() == {}

    print("[PASS] Platform Unauthorized Tool Blocked")


    # ==================================================
    # 7. 模拟服务已经删除
    # ==================================================

    with patch(
        "mcp_manager.function_04_tool_loader.list_servers",
        return_value=[],
    ):

        assert load_enabled_mcp_tools() == {}

        assert get_enabled_mcp_tool(
            search_name
        ) is None

    print("[PASS] Deleted Service Blocked")


    # ==================================================
    # 8. 可选：真实远程调用
    # ==================================================

    if "--live" in sys.argv:

        print("\n========== LIVE MCP CALL ==========")

        start = time.perf_counter()

        result = await invoke_mcp_tool(

            search_tool,

            arguments={
                "query": (
                    "How to register dynamic tools "
                    "with Python LangChain middleware?"
                )
            },

        )

        elapsed_ms = (
            time.perf_counter() - start
        ) * 1000

        print("Status:", result.status)

        print(f"Call latency: {elapsed_ms:.2f} ms")

        print(
            json.dumps(
                result.content,
                ensure_ascii=False,
                default=str,
            )[:1500]
        )

        assert result.status != "error"

        assert result.content

        print("[PASS] Cached MCP Tool Execution")

    print("\n========== ALL TESTS COMPLETED ==========")


if __name__ == "__main__":

    asyncio.run(main())
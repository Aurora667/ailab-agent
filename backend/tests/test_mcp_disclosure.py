"""AILab MCP Progressive Disclosure Tests."""

import unittest

from types import SimpleNamespace

from unittest.mock import patch

from langgraph.types import Command

from mcp_manager.function_03_registry import (
    get_server,
)

from mcp_manager.function_04_tool_loader import (
    load_enabled_mcp_tools,
)

from mcp_manager.function_05_middleware import (
    DynamicMCPMiddleware,
)

from mcp_manager.function_08_disclosure import (
    activate_mcp,
    build_mcp_catalog,
    build_activation_tool,
    merge_active_servers,
)


class TestMCPDisclosure(
    unittest.IsolatedAsyncioTestCase
):

    # 使用商城中实际安装的 MCP 配置
    def setUp(self):

        self.record = get_server(
            "langchain-docs"
        )

        self.key = (
            self.record.config.name.casefold()
        )

        self.assertTrue(
            self.record.enabled
        )

        self.assertTrue(
            self.record.allowed_tools
        )


    # ==================================================
    # 1. 服务目录不包含完整 Schema
    # ==================================================

    def test_catalog_metadata(self):

        catalog = build_mcp_catalog()

        self.assertIn(
            self.key,
            catalog,
        )

        item = catalog[self.key]

        self.assertGreater(
            item["tool_count"],
            0,
        )

        for capability in item["capabilities"]:

            self.assertNotIn(
                "input_schema",
                capability,
            )

            self.assertNotEqual(
                capability["tool"],
                "submit_feedback",
            )


    # ==================================================
    # 2. 未激活时不加载任何远程工具
    # ==================================================

    def test_initial_hidden_tools(self):

        tools = load_enabled_mcp_tools(
            active_servers=set()
        )

        self.assertEqual(
            tools,
            {},
        )


    # ==================================================
    # 3. 激活后从本地缓存恢复工具
    # ==================================================

    def test_activated_tool_loading(self):

        with patch(

            "mcp_manager.function_02_client."
            "MultiServerMCPClient.get_tools",

            side_effect=AssertionError(
                "Unexpected remote discovery."
            ),

        ):

            tools = load_enabled_mcp_tools(
                active_servers={self.key}
            )

        self.assertTrue(tools)

        for item in tools.values():

            self.assertEqual(

                item.metadata["mcp_server"].casefold(),

                self.key,

            )


    # ==================================================
    # 4. 已激活服务不再出现在激活目录中
    # ==================================================

    def test_activation_visibility(self):

        catalog = build_mcp_catalog()

        initial_tool = build_activation_tool(
            catalog,
            set(),
        )

        self.assertIsNotNone(
            initial_tool
        )

        self.assertIn(
            self.record.config.name,
            initial_tool.description,
        )

        remaining_tool = build_activation_tool(
            catalog,
            set(catalog),
        )

        self.assertIsNone(
            remaining_tool
        )


    # ==================================================
    # 5. 本地激活工具能够更新 State
    # ==================================================

    async def test_activation_command(self):

        runtime = SimpleNamespace(
            state={},
            tool_call_id="activation-test",
        )

        # 直接测试工具底层协程
        result = await activate_mcp.coroutine(

            self.key,

            runtime=runtime,

        )

        self.assertIsInstance(
            result,
            Command,
        )

        self.assertEqual(

            result.update["mcp_active_servers"],

            [self.key],

        )

        self.assertEqual(

            result.update["messages"][0].tool_call_id,

            "activation-test",

        )


    # ==================================================
    # 6. 拒绝不存在或不可用的服务
    # ==================================================

    async def test_unavailable_server(self):

        runtime = SimpleNamespace(
            state={},
            tool_call_id="invalid-test",
        )

        with patch(

            "mcp_manager.function_08_disclosure."
            "build_mcp_catalog",

            return_value={},

        ):

            result = await activate_mcp.coroutine(

                "unavailable-server",

                runtime=runtime,

            )

        self.assertEqual(
            result.status,
            "error",
        )


    # ==================================================
    # 7. 并行激活结果合并
    # ==================================================

    def test_parallel_activation_merge(self):

        result = merge_active_servers(

            ["server-a", "server-b"],

            ["server-b", "server-c"],

        )

        self.assertEqual(

            result,

            [
                "server-a",
                "server-b",
                "server-c",
            ],

        )


    # ==================================================
    # 8. 新 Agent Run 重置激活状态
    # ==================================================

    async def test_reset_activation(self):

        middleware = DynamicMCPMiddleware()

        result = await middleware.abefore_agent(

            {
                "mcp_active_servers": [
                    self.key
                ],
            },

            None,

        )

        self.assertEqual(

            result["mcp_active_servers"].value,

            [],

        )


    # ==================================================
    # 9. 未激活时禁止直接执行远程工具
    # ==================================================

    async def test_direct_call_blocked(self):

        middleware = DynamicMCPMiddleware()

        request = SimpleNamespace(

            state={
                "mcp_active_servers": [],
            },

            tool=None,

            tool_call={
                "name": "mcp_example_search",
                "id": "blocked-test",
                "args": {},
            },

        )

        async def forbidden_handler(request):

            raise AssertionError(
                "Remote execution must not occur."
            )

        result = await middleware.awrap_tool_call(

            request,

            forbidden_handler,

        )

        self.assertEqual(
            result.status,
            "error",
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
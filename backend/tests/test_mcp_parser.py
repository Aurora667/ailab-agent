"""AILab MCP Configuration Parser Tests."""

import json
import unittest

from mcp_manager.function_01_config_parser import (
    parse_mcp_config,
)


URL = "https://docs.langchain.com/mcp"


class TestMCPParser(unittest.TestCase):

    # 1. Cursor 格式
    def test_cursor_format(self):

        config = {
            "mcpServers": {
                "langchain-docs": {
                    "url": URL,
                }
            }
        }

        servers = parse_mcp_config(
            json.dumps(config)
        )

        self.assertEqual(len(servers), 1)

        self.assertEqual(
            servers[0].name,
            "langchain-docs",
        )

        self.assertEqual(
            servers[0].transport,
            "streamable_http",
        )


    # 2. VS Code 格式
    def test_vscode_format(self):

        config = {
            "servers": {
                "langchain-docs": {
                    "type": "http",
                    "url": URL,
                }
            }
        }

        servers = parse_mcp_config(
            json.dumps(config)
        )

        self.assertEqual(
            servers[0].url,
            URL,
        )


    # 3. LangChain Adapter 格式
    def test_adapter_format(self):

        config = {
            "langchain-docs": {
                "transport": "streamable_http",
                "url": URL,
            }
        }

        servers = parse_mcp_config(
            json.dumps(config)
        )

        self.assertEqual(
            servers[0].transport,
            "streamable_http",
        )


    # 4. serverUrl 别名
    def test_url_alias(self):

        config = {
            "mcpServers": {
                "langchain-docs": {
                    "serverUrl": URL,
                    "type": "streamable-http",
                }
            }
        }

        servers = parse_mcp_config(
            json.dumps(config)
        )

        self.assertEqual(
            servers[0].url,
            URL,
        )


    # 5. 多个 MCP 服务
    def test_multiple_servers(self):

        config = {
            "mcpServers": {
                "docs": {
                    "url": URL,
                },
                "reference": {
                    "url": (
                        "https://reference.langchain.com/mcp"
                    ),
                },
            }
        }

        servers = parse_mcp_config(
            json.dumps(config)
        )

        self.assertEqual(len(servers), 2)


    # 6. 拒绝 Stdio
    def test_reject_stdio(self):

        config = {
            "mcpServers": {
                "local": {
                    "command": "uvx",
                    "args": ["some-server"],
                }
            }
        }

        with self.assertRaises(ValueError):

            parse_mcp_config(
                json.dumps(config)
            )


    # 7. 拒绝非 HTTPS
    def test_reject_http(self):

        config = {
            "mcpServers": {
                "local": {
                    "url": "http://127.0.0.1:2025/mcp",
                }
            }
        }

        with self.assertRaises(ValueError):

            parse_mcp_config(
                json.dumps(config)
            )


    # 8. 拒绝重复字段
    def test_duplicate_keys(self):

        content = """
        {
            "mcpServers": {
                "docs": {
                    "url": "https://example.com/mcp",
                    "url": "https://example.org/mcp"
                }
            }
        }
        """

        with self.assertRaises(ValueError):

            parse_mcp_config(content)


    # 9. 拒绝不合法的 JSON
    def test_invalid_json(self):

        with self.assertRaises(ValueError):

            parse_mcp_config("{invalid json}")


    # 10. 拒绝暂未支持的认证配置
    def test_reject_authentication(self):

        config = {
            "mcpServers": {
                "docs": {
                    "url": URL,
                    "headers": {
                        "Authorization": "Bearer example"
                    }
                }
            }
        }

        with self.assertRaises(ValueError):

            parse_mcp_config(
                json.dumps(config)
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
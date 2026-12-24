"""Regression checks for the Workspace text-reader PTC contract."""

from types import SimpleNamespace
import unittest

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_quickjs import CodeInterpreterMiddleware

from agents.workspace_agent import build_workspace_system_prompt
from ptc.registry import get_workspace_ptc_tool_names
from ptc.workspace_text import build_read_text_file


class FakeBackend:
    def __init__(self):
        self.downloads = []

    def download_files(self, paths):
        self.downloads.extend(paths)
        return [SimpleNamespace(content=b"print('OK')\n", error=None) for _ in paths]


class ScriptedChatModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


class WorkspacePTCPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_reader_pages_raw_script_and_rejects_non_text_paths(self):
        backend = FakeBackend()
        read = build_read_text_file(backend)
        first = await read.ainvoke({"file_path": "/workspace/test.py", "limit": 5})
        second = await read.ainvoke({"file_path": "/workspace/test.py", "offset": first["next_offset"]})
        self.assertEqual(first["text"] + second["text"], "print('OK')\n")
        self.assertIsNone(second["next_offset"])
        for path in ("/workspace/image.png", "/workspace/../input/test.py", "/skills/SKILL.md"):
            self.assertIn("error", await read.ainvoke({"file_path": path}))
        self.assertEqual(backend.downloads, ["/workspace/test.py"] * 2)

    async def test_real_quickjs_bridge_exposes_text_reader(self):
        self.assertIn("read_text_file", get_workspace_ptc_tool_names())
        self.assertNotIn("read_file", get_workspace_ptc_tool_names())
        backend = FakeBackend()
        model = ScriptedChatModel(messages=iter([
            AIMessage(content="", tool_calls=[{"name": "run_code", "id": "read-script", "args": {
                "code": 'const result = await tools.readTextFile({file_path: "/workspace/test.py"}); console.log(result.text);',
            }}]),
            AIMessage(content="read complete"),
        ]))
        agent = create_agent(model=model, tools=[build_read_text_file(backend)], middleware=[
            CodeInterpreterMiddleware(tool_name="run_code", ptc=["read_text_file"], subagents=False, mode="call"),
        ])
        result = await agent.ainvoke({"messages": [HumanMessage(content="Read the script")]})
        self.assertTrue(any(isinstance(message, ToolMessage) and "print('OK')" in str(message.content) for message in result["messages"]))
        self.assertEqual(backend.downloads, ["/workspace/test.py"])

    def test_runtime_instructions_are_mutually_exclusive(self):
        docker = build_workspace_system_prompt(SimpleNamespace(execution_plan="docker"))
        local = build_workspace_system_prompt(SimpleNamespace(execution_plan="local_runtime"))
        self.assertIn("隔离的 Linux", docker)
        self.assertNotIn("AILAB_TASK_ROOT", docker)
        self.assertIn("AILAB_TASK_ROOT", local)
        self.assertNotIn("隔离的 Linux", local)


if __name__ == "__main__":
    unittest.main()

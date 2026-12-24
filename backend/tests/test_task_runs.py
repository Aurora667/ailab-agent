"""Regression tests for durable task claims and completed-result replay."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from services.task_runs import TaskAlreadyRunning, TaskJournal


class TaskJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "tasks.sqlite3"
        self.journal = TaskJournal(self.path)

    def claim(self, journal=None, args=None):
        return (journal or self.journal).claim(
            "thread-one", "call-one", "run_workspace_agent",
            args if args is not None else {"task": "Create a report"},
            execution_plan="local_runtime",
        )

    def test_execution_events_and_bounded_workspace_repairs(self):
        from types import SimpleNamespace
        from uuid import uuid4
        from services.execution_trace import ExecutionTrace, WorkspaceExecutionMiddleware, FAILURE_MARKER

        execution = self.claim()
        trace = ExecutionTrace(execution)
        middleware = WorkspaceExecutionMiddleware(trace)
        messages = []
        for index in range(3):
            ptc, command = uuid4(), uuid4()
            call_id = f"ptc-{index}"
            trace.on_tool_start({"name": "run_code"}, "", run_id=ptc,
                                inputs={"code": "await tools.execute(...)"}, tool_call_id=call_id)
            trace.on_tool_start({"name": "execute"}, "", run_id=command, parent_run_id=ptc,
                                inputs={"command": "python -c 'raise ValueError(1)'"})
            trace.on_tool_end(ToolMessage(content="ValueError: 1", tool_call_id="exec", artifact={"exit_code": 1}), run_id=command)
            result = ToolMessage(content="ignored", name="run_code", tool_call_id=call_id)
            trace.on_tool_end(result, run_id=ptc)
            request = SimpleNamespace(tool_call={"name": "run_code", "id": call_id})
            feedback = middleware._feedback(request, result)
            self.assertTrue(feedback.additional_kwargs[FAILURE_MARKER])
            self.assertIn("ValueError: 1", feedback.content)
            self.assertEqual(feedback.status, "error")
            messages.append(feedback)
        with self.assertRaisesRegex(RuntimeError, "repair limit"):
            middleware.before_model({"messages": messages}, None)
        repair_request = SimpleNamespace(state={"messages": messages[:1]}, messages=messages[:1],
                                        override=lambda **changes: changes)
        self.assertEqual(middleware._repair_request(repair_request, force=True)["tool_choice"], "run_code")
        model_requests = []

        def reply(options):
            model_requests.append(options)
            message = AIMessage(content="premature conclusion") if len(model_requests) == 1 else AIMessage(
                content="", tool_calls=[{"name": "run_code", "args": {"code": "repair"}, "id": "retry"}],
            )
            return SimpleNamespace(result=[message])

        self.assertTrue(middleware._has_tool_call(middleware.wrap_model_call(repair_request, reply)))
        self.assertNotIn("tool_choice", model_requests[0])
        self.assertEqual(model_requests[1]["tool_choice"], "run_code")
        skipped = SimpleNamespace(tool_call={"name": "run_code", "id": "skipped"}, state=repair_request.state)
        skipped_feedback = middleware._feedback(skipped, ToolMessage(content="no execution", tool_call_id="skipped"))
        self.assertTrue(skipped_feedback.additional_kwargs[FAILURE_MARKER])
        middleware.before_model({"messages": [*messages, ToolMessage(content="OK", tool_call_id="repair", additional_kwargs={FAILURE_MARKER: False})]}, None)
        events = self.journal.list_events("thread-one")
        self.assertEqual(len(events), 12)
        self.assertEqual(len(self.journal.list_events("thread-one", events[3]["seq"])), 8)
        self.assertEqual(self.journal.list_events("other-thread"), [])
        execution.finish("interrupted")
        resumed = self.claim()
        resumed.record_event("new", "start", {"name": "run_code"})
        self.assertEqual(self.journal.list_events("thread-one")[-1]["attempt"], 2)

    def test_interrupted_checkpoint_and_completed_replay(self):
        task = self.claim()
        with self.assertRaises(TaskAlreadyRunning):
            self.claim()
        history = [
            HumanMessage(content="Create a report"),
            AIMessage(content="", tool_calls=[{"name": "write_file", "args": {}, "id": "write-1"}]),
            ToolMessage(content="File created", tool_call_id="write-1"),
        ]
        task.save_checkpoint({"messages": history, "files": [("/output/report.txt", b"report")]})
        task.finish("interrupted")

        # Open a different journal instance as on a backend restart.
        reopened = TaskJournal(self.path)
        recovered = self.claim(reopened)
        self.assertEqual(recovered.task_id, task.task_id)
        self.assertEqual(recovered.load_checkpoint()["files"], [["/output/report.txt", b"report"]])
        self.assertIsInstance(recovered.load_checkpoint()["messages"][-1], ToolMessage)
        recovered.finish("succeeded", Command(update={"messages": [ToolMessage(content="Done", tool_call_id="call-one")]}))
        result = self.claim(TaskJournal(self.path))
        self.assertTrue(result.replay)
        self.assertEqual(result.result.update["messages"][0].content, "Done")
        row = reopened.list("thread-one")[0]
        self.assertEqual(row["checkpoint_step"], 1)
        self.assertEqual(row["attempt"], 2)
        self.assertEqual(row["status"], "succeeded")
        self.assertIsNone(result.load_checkpoint())

    def test_expired_lease_can_be_recovered(self):
        with patch("services.task_runs.time.time", return_value=100):
            old = self.claim()
        with patch("services.task_runs.time.time", return_value=140):
            self.assertEqual(self.journal.list("thread-one")[0]["status"], "interrupted")
            new = self.claim()
            self.assertEqual(old.task_id, new.task_id)
            with self.assertRaises(RuntimeError):
                old.save_checkpoint({"files": []})
            new.finish("failed")
        self.assertEqual(self.journal.list("thread-one")[0]["attempt"], 2)

    def test_tool_call_identity_cannot_change_arguments(self):
        self.claim().finish("waiting_approval")
        with self.assertRaises(ValueError):
            self.claim(args={"task": "Different task"})
        resumed = self.claim()
        self.assertEqual(self.journal.list("thread-one")[0]["status"], "running")
        resumed.finish("failed")

    def test_dead_process_recovery_does_not_wait_for_lease_timeout(self):
        with patch("services.task_runs.time.time", return_value=100):
            old = self.claim()
        # The owner PID was reused by a new process with a different start time.
        with self.journal.connect() as db:
            db.execute("UPDATE task_runs SET owner_started=0 WHERE task_id=?", (old.task_id,))
        with patch("services.task_runs.time.time", return_value=101):
            self.assertEqual(self.journal.list("thread-one")[0]["status"], "interrupted")
            recovered = self.claim()
            self.assertEqual(recovered.task_id, old.task_id)
            recovered.finish("succeeded", ToolMessage(content="Recovered", tool_call_id="call-one"))

    def test_content_addressed_workspace_snapshots_and_child_graph_bindings(self):
        ws = self.claim()
        self.assertEqual(ws.bind_workspace_graph(), f"workspace-{ws.task_id}")
        snap1 = ws.save_workspace_snapshot([("/output/a.txt", b"hello"), ("/workspace/b.txt", b"hello")], initial=True)
        snap2 = ws.save_workspace_snapshot([("/output/a.txt", b"hello"), ("/workspace/c.txt", b"world")])
        self.assertNotEqual(snap1, snap2)
        self.assertEqual(ws.load_workspace_snapshot(snap1), [("/output/a.txt", b"hello"), ("/workspace/b.txt", b"hello")])
        self.assertEqual(ws.load_workspace_snapshot(snap2), [("/output/a.txt", b"hello"), ("/workspace/c.txt", b"world")])
        with self.journal.connect() as db:
            blob_count = db.execute(
                "SELECT count(*) FROM workspace_snapshot_blobs WHERE task_id=?", (ws.task_id,)
            ).fetchone()[0]
        # "hello" is deduplicated across paths and snapshots; only "hello" and "world" exist.
        self.assertEqual(blob_count, 2)
        row = self.journal.list("thread-one")[0]
        self.assertEqual(row["workspace_graph_thread_id"], f"workspace-{ws.task_id}")
        self.assertEqual(row["graph_thread_id"], f"workspace-{ws.task_id}")
        self.assertEqual(row["checkpoint_step"], 1)
        self.assertIsNone(ws.load_checkpoint())
        ws.finish("succeeded")

        kb = self.journal.claim("thread-one", "call-kb", "query_knowledge_agent", {"question": "GPU policy"})
        self.assertEqual(kb.bind_child_graph("knowledge"), f"knowledge-{kb.task_id}")
        kb.record_checkpoint_step()
        kb_row = next(item for item in self.journal.list("thread-one") if item["task_id"] == kb.task_id)
        self.assertEqual(kb_row["graph_thread_id"], f"knowledge-{kb.task_id}")
        self.assertIsNone(kb_row["workspace_graph_thread_id"])
        self.assertEqual(kb_row["checkpoint_step"], 1)
        self.assertIsNone(kb.load_checkpoint())
        kb.finish("succeeded")


class NativeSubagentCheckpointTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.journal = TaskJournal(Path(self.temp.name) / "tasks.sqlite3")

    async def test_knowledge_agent_native_before_tool_replay_and_citations(self):
        """Killing knowledge-agent before PTC executes replays the exact same PTC and preserves citations."""
        from langchain.agents import create_agent
        from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
        from langchain_core.tools import tool
        from langgraph.checkpoint.memory import InMemorySaver
        from langgraph.errors import NodeCancelledError

        import agents.knowledge_agent as ka
        from services.task_lifecycle import TaskLifecycleMiddleware

        citation_id = "S1234567890ab_1"
        fake_artifact = {
            "type": ka.CITATION_ARTIFACT_TYPE,
            "search_id": "search-001",
            "query": "GPU",
            "retrieval_ms": 12.5,
            "citations": {
                citation_id: {
                    "citation_id": citation_id,
                    "title": "GPU Policy",
                    "section": "Quota",
                    "quote": "Max 4 GPUs per job.",
                }
            },
        }
        search_calls = []

        @tool("search_knowledge", response_format="content_and_artifact")
        def fake_search_knowledge(query: str, runtime=None):
            """Fake RAG tool for offline checkpoint testing."""
            from ptc.artifact_bridge import publish_artifact, require_artifact_scope

            require_artifact_scope(runtime, "search_knowledge")
            search_calls.append(query)
            publish_artifact(runtime=runtime, tool_name="search_knowledge", artifact=fake_artifact)
            return f"[{citation_id}] Max 4 GPUs per job.", fake_artifact

        class ScriptedChatModel(GenericFakeChatModel):
            calls: int = 0

            def bind_tools(self, tools, **kwargs):
                return self

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                self.calls += 1
                return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

        ptc_call_id = "call_kb_ptc_001"
        child_model = ScriptedChatModel(messages=iter([
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "run_code",
                    "args": {"code": 'const r = await tools.searchKnowledge({ query: "GPU quota" }); console.log(r);'},
                    "id": ptc_call_id,
                }],
            ),
            AIMessage(content=f"每个任务最多申请 4 张 GPU [[{citation_id}]]。"),
        ]))

        # Simulate a crash right before run_code executes on attempt 1.
        crash_once = {"armed": True}
        seen_tool_ids = []
        orig_awrap = ka.LocalGraphFlushMiddleware.awrap_tool_call

        async def crash_before_kb_ptc(middleware_self, request, handler):
            if request.tool_call["name"] == "run_code":
                seen_tool_ids.append(request.tool_call["id"])
                if crash_once["armed"]:
                    crash_once["armed"] = False
                    raise asyncio.CancelledError("Simulated abrupt crash before knowledge PTC execution")
            return await orig_awrap(middleware_self, request, handler)

        saver = InMemorySaver()
        parent_model = ScriptedChatModel(messages=iter([
            AIMessage(
                content="",
                tool_calls=[{"name": "query_knowledge_agent", "args": {"question": "GPU 限额是多少？"}, "id": "call_parent_kb_1"}],
            ),
            AIMessage(content="根据制度，每个任务最多 4 张 GPU。"),
        ]))
        parent_cfg = {"configurable": {"thread_id": "thread-kb-crash"}}

        with (
            patch.object(ka, "search_knowledge", fake_search_knowledge),
            patch.object(ka.LocalGraphFlushMiddleware, "awrap_tool_call", crash_before_kb_ptc),
        ):
            kb_tool = ka.build_knowledge_agent_tool(child_model)
            parent = create_agent(
                model=parent_model,
                tools=[kb_tool],
                middleware=[TaskLifecycleMiddleware(["query_knowledge_agent"], journal=self.journal)],
                checkpointer=saver,
            )
            with self.assertRaises((asyncio.CancelledError, NodeCancelledError)):
                await parent.ainvoke(
                    {"messages": [HumanMessage(content="查一下 GPU 限额")]},
                    config=parent_cfg,
                    durability="sync",
                )
            self.assertEqual(child_model.calls, 1)
            self.assertEqual(search_calls, [])

            # Resume parent from its pending tools node (same as server restart recovery).
            resumed = await parent.ainvoke(None, config=parent_cfg, durability="sync")

        self.assertEqual(seen_tool_ids, [ptc_call_id, ptc_call_id])
        # Child LLM was called only twice total (1 before crash, 1 after replayed PTC), NOT regenerated!
        self.assertEqual(child_model.calls, 2)
        self.assertEqual(search_calls, ["GPU quota"])
        self.assertIn("4 张 GPU", resumed["messages"][-1].content)

        # Verify citations survived GraphState checkpointing and SQLite holds no legacy message blob.
        rows = self.journal.list("thread-kb-crash")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "succeeded")
        self.assertEqual(rows[0]["attempt"], 2)
        self.assertEqual(rows[0]["graph_thread_id"], f"knowledge-{rows[0]['task_id']}")
        self.assertGreaterEqual(rows[0]["checkpoint_step"], 1)
        with self.journal.connect() as db:
            legacy = db.execute("SELECT checkpoint FROM task_runs WHERE task_id=?", (rows[0]["task_id"],)).fetchone()[0]
        self.assertIsNone(legacy)
        events = self.journal.list_events("thread-kb-crash")
        ptc = next(event for event in events if event["kind"] == "start" and event["payload"]["name"] == "run_code")
        self.assertTrue(any(event["kind"] == "start" and event["payload"]["parent_event_id"] == ptc["event_id"] for event in events))
        self.assertEqual(self.journal.list_events("thread-kb-crash", events[-1]["seq"]), [])

    async def test_workspace_source_file_recovery_preserves_original_bytes(self):
        """Native checkpoint recovery must not shadow the uploaded source bytes during integrity check."""
        from types import SimpleNamespace
        from file_manager.schemas import FileReference, WorkspaceTaskRequest
        from file_manager.storage import WorkspaceFileStore
        import services.workspace_task_service as wts

        store = WorkspaceFileStore(Path(self.temp.name) / "ws_store")
        source_bytes = b"item,qty\napple,10\nbanana,25\n"
        uploaded = store.save_upload("u1", "thread-src", "sales.csv", source_bytes)
        execution = self.journal.claim("thread-src", "call-ws-1", "run_workspace_agent", {"task": "sum"})
        snap_id = execution.save_workspace_snapshot([("/output/summary.txt", b"TOTAL=35")], initial=True)

        class FakeBackend:
            id = "fake-sandbox"
            execution_plan = "local_runtime"

            def __init__(self):
                self.files = {"/input/sales.csv": source_bytes}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def upload_files(self, files):
                res = []
                for path, data in files:
                    self.files[path] = data
                    res.append(SimpleNamespace(path=path, error=None))
                return res

            def download_files(self, paths):
                return [
                    SimpleNamespace(path=p, content=self.files.get(p), error=None if p in self.files else "not_found")
                    for p in paths
                ]

            def discover_files(self):
                return [
                    {"path": p, "size_bytes": len(d)}
                    for p, d in sorted(self.files.items())
                    if not p.startswith("/input/")
                ]

        fake_state = SimpleNamespace(
            values={
                "messages": [
                    HumanMessage(id="h1", content="old prompt"),
                    AIMessage(id="a1", content="TOTAL=35"),
                ],
                "workspace_snapshot_id": snap_id,
                "workspace_snapshot_tool": None,
            },
            config={"configurable": {"thread_id": f"workspace-{execution.task_id}", "checkpoint_id": "cp-done"}},
            next=(),
        )

        async def fake_find(agent, config, exec_obj):
            return fake_state, [("/output/summary.txt", b"TOTAL=35")]

        service = wts.WorkspaceTaskService(store=store, execution_plan="local_runtime")
        request = WorkspaceTaskRequest(
            task="sum qty",
            source=FileReference(kind="upload", file_id=uploaded["file_id"]),
            mode="artifact",
        )
        with (
            patch.object(wts, "build_workspace_model", return_value=object()),
            patch.object(wts, "create_workspace_backend", return_value=FakeBackend()),
            patch.object(wts, "build_workspace_agent", return_value=object()),
            patch.object(wts, "find_workspace_checkpoint", side_effect=fake_find),
            patch.object(wts, "validate_outputs", return_value=None),
        ):
            result = await asyncio.to_thread(
                service.run,
                user_id="u1",
                thread_id="thread-src",
                request=request,
                provider="vllm",
                task_execution=execution,
                graph_checkpointer=object(),
                graph_loop=asyncio.get_running_loop(),
            )
        self.assertEqual(result.content, "TOTAL=35")
        self.assertIsNotNone(result.artifact)
        self.assertEqual([f.filename for f in result.artifact.files], ["summary.txt"])


if __name__ == "__main__":
    unittest.main()

"""Opt-in crash integration test using a separate copy of the local Agent Server.

Run from backend with the project's langchain_ptc environment. This test calls
the configured vLLM and Local Runtime. It kills only the server it launches.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sqlite3
import sys
import time
from uuid import uuid4

import httpx
from dotenv import dotenv_values


PROBE = '''
import asyncio
import json
import os
from pathlib import Path
from services.workspace_checkpoint import WorkspaceCheckpointMiddleware, last_tool_result
from services.task_lifecycle import LocalGraphFlushMiddleware, _flush_local_graph_state

marker = Path(os.environ["AILAB_CRASH_MARKER"])
boundary = os.environ["AILAB_CRASH_BOUNDARY"]
probe_enabled = os.getenv("AILAB_CRASH_PROBE") == "1"

if boundary == "after-batch" and probe_enabled:
    original_model = WorkspaceCheckpointMiddleware.awrap_model_call

    async def hold_after_batch(self, request, handler):
        async def pause(final_request):
            snapshot_id = request.state.get("workspace_snapshot_id")
            files = self.execution.load_workspace_snapshot(snapshot_id) if snapshot_id else []
            if any(path == "/output/crash-recovery.txt" for path, _ in files):
                marker.write_text(json.dumps({"task_id": self.execution.task_id, "snapshot_id": snapshot_id, "files": [path for path, _ in files]}), encoding="utf-8")
                await asyncio.sleep(120)
            return await handler(final_request)
        return await original_model(self, request, pause)

    WorkspaceCheckpointMiddleware.awrap_model_call = hold_after_batch

if boundary == "repair-after-failure" and probe_enabled:
    from services.execution_trace import FAILURE_MARKER
    original_model = WorkspaceCheckpointMiddleware.awrap_model_call

    async def hold_before_repair(self, request, handler):
        async def pause(final_request):
            messages = request.state.get("messages", [])
            if messages and messages[-1].additional_kwargs.get(FAILURE_MARKER) is True:
                marker.write_text(json.dumps({"task_id": self.execution.task_id,
                    "snapshot_id": request.state.get("workspace_snapshot_id")}), encoding="utf-8")
                await asyncio.sleep(120)
            return await handler(final_request)
        return await original_model(self, request, pause)

    WorkspaceCheckpointMiddleware.awrap_model_call = hold_before_repair

if boundary in {"before-tool", "with-source-before-tool"}:
    original_tool = WorkspaceCheckpointMiddleware.awrap_tool_call

    async def hold_before_tool(self, request, handler):
        async def pause(final_request):
            if request.tool_call["name"] == "run_code":
                data = {"task_id": self.execution.task_id, "tool_call": request.tool_call}
                if probe_enabled:
                    marker.write_text(json.dumps(data), encoding="utf-8")
                    await asyncio.sleep(120)
                elif not marker.with_name("resumed_tool.json").exists():
                    marker.with_name("resumed_tool.json").write_text(json.dumps(data), encoding="utf-8")
            return await handler(final_request)
        return await original_tool(self, request, pause)

    WorkspaceCheckpointMiddleware.awrap_tool_call = hold_before_tool

if boundary == "between-tool-and-snapshot":
    original_tool = WorkspaceCheckpointMiddleware.awrap_tool_call
    original_before = WorkspaceCheckpointMiddleware.abefore_model

    async def track_tool(self, request, handler):
        if request.tool_call["name"] == "run_code":
            target = marker.with_name("first_tool.json" if probe_enabled else "resumed_tool.json")
            if not target.exists():
                target.write_text(json.dumps({"task_id": self.execution.task_id, "tool_call": request.tool_call}), encoding="utf-8")
        return await original_tool(self, request, handler)

    async def hold_before_snapshot(self, state, runtime):
        last_tr = last_tool_result(state.get("messages", []))
        if probe_enabled and last_tr is not None and state.get("workspace_snapshot_tool") != last_tr:
            await asyncio.to_thread(_flush_local_graph_state)
            first_tool = json.loads(marker.with_name("first_tool.json").read_text(encoding="utf-8"))
            marker.write_text(json.dumps({"task_id": self.execution.task_id, "tool_call": first_tool["tool_call"], "uncommitted_tool_result": last_tr}), encoding="utf-8")
            await asyncio.sleep(120)
        return await original_before(self, state, runtime)

    WorkspaceCheckpointMiddleware.awrap_tool_call = track_tool
    WorkspaceCheckpointMiddleware.abefore_model = hold_before_snapshot

if boundary == "modeling-before-tool":
    original_flush_tool = LocalGraphFlushMiddleware.awrap_tool_call

    async def hold_modeling_before_tool(self, request, handler):
        async def pause(final_request):
            if self.tool_name == "task" and request.tool_call["name"] == "run_code":
                data = {"tool_call": request.tool_call}
                if probe_enabled:
                    marker.write_text(json.dumps(data), encoding="utf-8")
                    await asyncio.sleep(120)
                elif not marker.with_name("resumed_tool.json").exists():
                    marker.with_name("resumed_tool.json").write_text(json.dumps(data), encoding="utf-8")
            return await handler(final_request)
        return await original_flush_tool(self, request, pause)

    LocalGraphFlushMiddleware.awrap_tool_call = hold_modeling_before_tool

if boundary == "knowledge-before-tool":
    from types import SimpleNamespace
    import tools.rag_tools as rag_tools_mod
    from services.task_runs import get_active_task

    def stub_knowledge_search(query: str):
        cid = "Sabcdef123456_1"
        return SimpleNamespace(
            search_id="probe-search-001",
            query=query,
            retrieval_ms=5.0,
            context=f"[{cid}] AILab GPU 规范：单个训练任务最多申请 4 张 GPU，超时阈值 24 小时。",
            citations={
                cid: {
                    "citation_id": cid,
                    "title": "AILab GPU 资源管理规范",
                    "section": "3.2 配额限制",
                    "quote": "单个训练任务最多申请 4 张 GPU，超时阈值 24 小时。",
                }
            },
        )

    rag_tools_mod.run_knowledge_search = stub_knowledge_search
    original_flush_tool = LocalGraphFlushMiddleware.awrap_tool_call

    async def hold_knowledge_before_tool(self, request, handler):
        async def pause(final_request):
            if self.tool_name == "query_knowledge_agent" and request.tool_call["name"] == "run_code":
                execution = get_active_task("query_knowledge_agent")
                data = {"task_id": execution.task_id if execution else None, "tool_call": request.tool_call}
                if probe_enabled:
                    marker.write_text(json.dumps(data), encoding="utf-8")
                    await asyncio.sleep(120)
                elif not marker.with_name("resumed_tool.json").exists():
                    marker.with_name("resumed_tool.json").write_text(json.dumps(data), encoding="utf-8")
            return await handler(final_request)
        return await original_flush_tool(self, request, pause)

    LocalGraphFlushMiddleware.awrap_tool_call = hold_knowledge_before_tool

from agent import api_agent, vllm_agent
'''


def wait_until(predicate, timeout, description, interval=0.3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    raise RuntimeError(f"Timed out waiting for {description}")


class IsolatedServer:
    def __init__(self, backend, root, port, env, client):
        self.backend = backend
        self.root = root
        self.port = port
        self.env = env
        self.client = client
        self.base_url = f"http://127.0.0.1:{port}"
        self.process = None
        self.log = None

    def start(self, probe_enabled, log_name):
        self.log = (self.root / log_name).open("w", encoding="utf-8")
        self.process = subprocess.Popen(
            [
                sys.executable, "-m", "langgraph_cli", "dev",
                "--no-browser", "--no-reload", "--host", "127.0.0.1",
                "--port", str(self.port), "--allow-blocking",
            ],
            cwd=self.backend,
            env={**self.env, "AILAB_CRASH_PROBE": "1" if probe_enabled else "0"},
            stdout=self.log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

        def ready():
            if self.process.poll() is not None:
                raise RuntimeError(f"Test backend exited; see {log_name}")
            try:
                return self.client.get(self.base_url + "/info", timeout=1).is_success
            except httpx.HTTPError:
                return False

        wait_until(ready, 90, "isolated server startup")
        print("STARTED ISOLATED BACKEND", self.process.pid, flush=True)

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=15)
        if self.log:
            self.log.close()
        self.process = self.log = None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--boundary",
        choices=[
            "after-batch",
            "before-tool",
            "with-source-before-tool",
            "between-tool-and-snapshot",
            "modeling-before-tool",
            "knowledge-before-tool",
            "repair-after-failure",
        ],
        default="after-batch",
    )
    boundary = parser.parse_args().boundary
    project = Path(__file__).resolve().parents[2]
    root = project / "workspace_storage" / f"crash_probe_{uuid4().hex[:8]}"
    isolated = root / "project"
    isolated.mkdir(parents=True)
    backend = isolated / "backend"
    shutil.copytree(
        project / "backend", backend,
        ignore=shutil.ignore_patterns(".langgraph_api", "__pycache__", "tests", "*.pckl", "*.log", "batch0*", "batch1*", "training_loss.png"),
    )
    shutil.copytree(project / "workspace_skills", isolated / "workspace_skills")
    (backend / "crash_probe.py").write_text(PROBE, encoding="utf-8")
    config_path = backend / "langgraph.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["graphs"] = {
        "ailab_agent_vllm": "./crash_probe.py:vllm_agent",
        "ailab_agent": "./crash_probe.py:api_agent",
    }
    config.pop("env", None)
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")

    marker = root / "checkpoint_ready.json"
    dotenv = dotenv_values(project.parent / ".env")
    env = {**os.environ, **{key: value for key, value in dotenv.items() if value is not None}}
    env.update({
        "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
        "LANGFUSE_TRACING_ENABLED": "false", "LANGSMITH_TRACING": "false",
        "AILAB_CRASH_MARKER": str(marker),
        "AILAB_CRASH_BOUNDARY": boundary,
    })
    headers = {"X-Workspace-Token": env["AILAB_WORKSPACE_API_TOKEN"]}

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with httpx.Client(trust_env=False, timeout=10) as client:
        server = IsolatedServer(backend, root, port, env, client)
        base = server.base_url
        print("TEST DIRECTORY", root, flush=True)
        try:
            server.start(True, "before-crash.log")
            response = client.post(base + "/threads", json={})
            response.raise_for_status()
            thread = response.json()["thread_id"]
            if boundary == "with-source-before-tool":
                upload = client.post(
                    f"{base}/workspace/threads/{thread}/uploads",
                    headers=headers,
                    files={"file": ("sales.csv", b"item,qty\napple,10\nbanana,25\n", "text/csv")},
                )
                upload.raise_for_status()
                file_id = upload.json()["file_id"]
                prompt = (
                    f"这是恢复测试。我已上传文件 sales.csv（kind=upload, file_id={file_id}）。"
                    f"直接调用 run_workspace_agent（必须传入 source={{kind: 'upload', file_id: '{file_id}'}}），"
                    "读取 /input/sales.csv 计算 qty 总和，将 /output/summary.txt 内容写为 TOTAL=35；"
                    "创建后读取验证，再返回最终结果。"
                )
            elif boundary == "modeling-before-tool":
                prompt = (
                    "这是恢复测试。直接委派 modeling-agent（task 工具，subagent_type='modeling-agent'），"
                    "通过 run_code 查询平台支持的模型列表，然后总结返回。"
                )
            elif boundary == "knowledge-before-tool":
                prompt = (
                    "这是恢复测试。直接调用 query_knowledge_agent 查询 AILab 企业知识库中"
                    "单个训练任务最多申请多少张 GPU，并带引用返回结论。"
                )
            elif boundary == "repair-after-failure":
                prompt = (
                    "这是故障注入测试，直接调用 run_workspace_agent，完整转交以下任务。"
                    "必须先在同一个 PTC 中写入 /workspace/repair.py，源码为 raise ValueError('REPAIR_PROBE')，"
                    "然后执行 python /workspace/repair.py，故意产生真实非零退出码。"
                    "第一次 PTC 只执行故障脚本，不能提前修复。看到真实错误后，"
                    "由你自主修改 Python 脚本并再次执行，使其生成 /output/crash-recovery.txt，"
                    "内容只能是 CRASH_RESUME_OK，校验文件后返回结果。"
                )
            else:
                prompt = "这是恢复测试。直接调用 run_workspace_agent 创建 /output/crash-recovery.txt，内容只能是 CRASH_RESUME_OK；创建后读取验证，再返回最终结果。"
            payload = {
                "assistant_id": "ailab_agent_vllm",
                "input": {"messages": [{"role": "user", "content": prompt}]},
                "config": {"configurable": {"workspace_execution_plan": "local_runtime"}},
                "durability": "sync",
                "stream_resumable": True,
                "on_disconnect": "continue",
            }
            started_at = time.monotonic()
            response = client.post(f"{base}/threads/{thread}/runs", json=payload)
            response.raise_for_status()
            run = response.json()["run_id"]
            wait_until(marker.exists, 90, f"crash boundary {boundary}", interval=0.1)
            saved = json.loads(marker.read_text(encoding="utf-8"))
            task_id = saved.get("task_id")
            print("CHECKPOINT SAVED", saved, "elapsed", round(time.monotonic() - started_at, 2), flush=True)
            if boundary == "repair-after-failure":
                live = client.get(f"{base}/workspace/threads/{thread}/execution-events", headers=headers).json()
                failed = [e for e in live["events"] if e["kind"] == "end" and e["payload"].get("exit_code") == 1]
                assert failed, "Expected real failure visible before crash"
                starts = {e["event_id"]: e for e in live["events"] if e["kind"] == "start"}
                script = starts[failed[0]["event_id"]]["payload"]
                assert "REPAIR_PROBE" in script.get("python", ""), script
                assert starts[script["parent_event_id"]]["payload"]["name"] == "run_code"
                print("LIVE FAILED PYTHON AND PTC VERIFIED", flush=True)
            print("GRAPH FILES", {file.name: file.stat().st_size for file in (backend / ".langgraph_api").glob("*.pckl")}, flush=True)
            server.stop()
            print("KILLED ISOLATED PROCESS", flush=True)

            server.start(False, "after-crash.log")
            state = client.get(f"{base}/threads/{thread}/state")
            state.raise_for_status()
            print("THREAD RESTORED", thread, "next", state.json().get("next"), flush=True)

            def completed():
                runs = client.get(f"{base}/threads/{thread}/runs").json()
                record = next((item for item in runs if item["run_id"] == run), None)
                tasks = client.get(f"{base}/workspace/threads/{thread}/executions", headers=headers).json()
                task = (
                    next((item for item in tasks if item["task_id"] == task_id), None)
                    if task_id
                    else next((item for item in tasks if item["tool_name"] == "task"), None)
                )
                if record and record["status"] in {"error", "timeout", "interrupted"}:
                    raise RuntimeError(f"Resumed graph failed: {record['status']}, task={task}")
                if task and task["status"] == "failed":
                    raise RuntimeError(f"Recovered delegated task failed instead of succeeding: task={task}")
                if record and record["status"] == "success" and task and task["status"] == "succeeded":
                    assert len(runs) == 1, "Recovery unexpectedly created a second run"
                    return task
                return None

            task = wait_until(completed, 120, "automatic execution recovery", interval=1)
            assert task["attempt"] == 2, f"Expected attempt=2, got {task}"
            if boundary in {"before-tool", "with-source-before-tool", "between-tool-and-snapshot", "modeling-before-tool", "knowledge-before-tool"}:
                resumed_tool = json.loads(marker.with_name("resumed_tool.json").read_text(encoding="utf-8"))
                assert resumed_tool["tool_call"] == saved["tool_call"], "PTC was regenerated instead of replayed"
                print("REPLAYED ORIGINAL PTC", resumed_tool["tool_call"]["id"], flush=True)

            with sqlite3.connect(isolated / "workspace_storage" / "task_runs.sqlite3") as db:
                legacy_checkpoint = db.execute("SELECT checkpoint FROM task_runs WHERE task_id=?", (task["task_id"],)).fetchone()[0]
                assert legacy_checkpoint is None, "Legacy SQLite message checkpoint should remain NULL"
                if boundary in {"after-batch", "before-tool", "with-source-before-tool", "between-tool-and-snapshot", "repair-after-failure"}:
                    snapshot_count = db.execute("SELECT count(*) FROM workspace_snapshots WHERE task_id=?", (task["task_id"],)).fetchone()[0]
                    blob_count = db.execute("SELECT count(*) FROM workspace_snapshot_blobs WHERE task_id=?", (task["task_id"],)).fetchone()[0]
                    assert snapshot_count >= 2 and blob_count >= 1
                    print("FILE SNAPSHOTS", snapshot_count, "UNIQUE CONTENT BLOBS", blob_count, flush=True)

            if boundary in {"after-batch", "before-tool", "with-source-before-tool", "between-tool-and-snapshot", "repair-after-failure"}:
                assert task["workspace_graph_thread_id"] == f"workspace-{task['task_id']}"
                assert task["graph_thread_id"] == f"workspace-{task['task_id']}"
                artifact = client.get(f"{base}/workspace/threads/{thread}/tasks/{task['task_id']}", headers=headers)
                artifact.raise_for_status()
                expected_name = "summary.txt" if boundary == "with-source-before-tool" else "crash-recovery.txt"
                expected_content = b"TOTAL=35" if boundary == "with-source-before-tool" else b"CRASH_RESUME_OK"
                generated = next(file for file in artifact.json()["files"] if file["filename"] == expected_name)
                downloaded = client.get(base + generated["download_path"], headers=headers)
                downloaded.raise_for_status()
                assert downloaded.content.strip() == expected_content
                print("VERIFIED FILE", generated["filename"], downloaded.content, flush=True)
                if boundary == "repair-after-failure":
                    trace = client.get(f"{base}/workspace/threads/{thread}/execution-events", headers=headers).json()["events"]
                    assert any(e["attempt"] == 1 and e["payload"].get("exit_code") == 1 for e in trace)
                    assert any(e["attempt"] == 2 and e["payload"].get("exit_code") == 0 for e in trace)
                    print("VERIFIED FAILED AND REPAIRED EXECUTION HISTORY", flush=True)
            elif boundary == "knowledge-before-tool":
                assert task["graph_thread_id"] == f"knowledge-{task['task_id']}"
                assert task["checkpoint_step"] >= 1
                final_state = client.get(f"{base}/threads/{thread}/state").json()
                final_text = str(final_state["values"]["messages"][-1]["content"])
                assert "4" in final_text, f"Expected GPU quota in final answer, got: {final_text}"
                print("VERIFIED KNOWLEDGE ANSWER", final_text[:120], flush=True)
                trace = client.get(f"{base}/workspace/threads/{thread}/execution-events", headers=headers).json()["events"]
                assert any(e["kind"] == "start" and e["payload"].get("name") == "run_code" for e in trace)
            elif boundary == "modeling-before-tool":
                assert task["checkpoint_step"] >= 1
                final_state = client.get(f"{base}/threads/{thread}/state").json()
                final_text = str(final_state["values"]["messages"][-1]["content"])
                assert final_text.strip(), "Empty modeling answer"
                print("VERIFIED MODELING ANSWER", final_text[:120], flush=True)
                trace = client.get(f"{base}/workspace/threads/{thread}/execution-events", headers=headers).json()["events"]
                assert any(e["kind"] == "start" and e["payload"].get("name") == "run_code" for e in trace)

            print("RECOVERED SAME THREAD AND RUN", thread, run, flush=True)
            print("RECOVERED SAME TASK", task, flush=True)
        finally:
            server.stop()
            print("TEST LOGS", root, flush=True)


if __name__ == "__main__":
    main()

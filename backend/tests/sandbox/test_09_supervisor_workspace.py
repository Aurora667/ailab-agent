"""Phase 08A - Supervisor Workspace integration test.

Requires the real LangGraph Backend on port 2025.
Does not require the frontend.
"""

import argparse
import io
import json
import os

from pathlib import Path

import requests

from dotenv import load_dotenv

from langgraph_sdk import get_sync_client

from openpyxl import load_workbook

from file_manager.storage import (
    XLSX_MIME_TYPE,
    WorkspaceFileStore,
)

from tests.sandbox.test_03_docker_runtime import (
    INPUT_FILE,
    WORK_DIR,
    validate_excel,
)


BASE_URL = "http://127.0.0.1:2025"

BACKEND_DIR = Path(
    __file__
).resolve().parents[2]

load_dotenv(
    BACKEND_DIR.parents[1] / ".env",
    override=False,
)


# ==================================================
# 1. 获取实际 Graph ID
# ==================================================

def get_graph_id(explicit=None):

    if explicit:
        return explicit

    config_path = (
        BACKEND_DIR / "langgraph.json"
    )

    config = json.loads(
        config_path.read_text(
            encoding="utf-8-sig"
        )
    )

    graph_ids = list(
        config.get("graphs", {})
    )

    if len(graph_ids) == 1:
        return graph_ids[0]

    raise RuntimeError(
        f"Available graphs: {graph_ids}. "
        "Specify --graph-id explicitly."
    )


# ==================================================
# 2. Workspace HTTP Client
# ==================================================

def workspace_request(
    method,
    path,
    expected=200,
    **kwargs,
):

    token = os.getenv(
        "AILAB_WORKSPACE_API_TOKEN"
    )

    if not token:

        raise RuntimeError(
            "AILAB_WORKSPACE_API_TOKEN is missing"
        )

    if not path.startswith("/workspace/"):

        raise ValueError(
            "Invalid workspace API path"
        )

    response = requests.request(

        method,

        BASE_URL + path,

        headers={
            "X-Workspace-Token": token,
        },

        timeout=(15, 120),

        **kwargs,
    )

    if response.status_code != expected:

        raise AssertionError(

            f"Expected HTTP {expected}, "

            f"got {response.status_code}: "

            f"{response.text[:1000]}"
        )

    return response


# ==================================================
# 3. 上传原始 Excel
# ==================================================

def upload_excel(thread_id):

    path = (
        f"/workspace/threads/{thread_id}"
        "/uploads"
    )

    original = INPUT_FILE.read_bytes()

    response = workspace_request(

        "POST",

        path,

        expected=201,

        files={

            "file": (

                INPUT_FILE.name,

                original,

                XLSX_MIME_TYPE,
            )
        },
    )

    metadata = response.json()

    assert metadata["thread_id"] == thread_id

    assert metadata["size_bytes"] == len(original)

    download = workspace_request(

        "GET",

        metadata["download_path"],
    )

    assert download.content == original

    print("[PASS] Real file upload API")

    print("[File ID]", metadata["file_id"])

    return metadata


# ==================================================
# 4. 查找真实 ToolMessage Artifact
# ==================================================

def find_workspace_artifacts(messages):

    artifacts = []

    for message in messages:

        if message.get("type") != "tool":
            continue

        if (
            message.get("name")
            != "run_workspace_agent"
        ):
            continue

        if message.get("status") == "error":

            print(
                "[Workspace Tool Error]",
                message.get("content"),
            )

            continue

        artifact = message.get("artifact")

        if not isinstance(artifact, dict):
            continue

        if (
            artifact.get("type")
            != "ailab_generated_files"
        ):
            continue

        artifacts.append(artifact)

    return artifacts


# ==================================================
# 5. 发送真实 Supervisor 用户消息
# ==================================================

def run_supervisor(
    client,
    graph_id,
    thread_id,
    prompt,
):

    result = client.runs.wait(

        thread_id,

        graph_id,

        input={

            "messages": [

                {
                    "role": "user",

                    "content": prompt,
                }
            ],
        },
    )

    if not isinstance(result, dict):

        raise AssertionError(
            "Unexpected Supervisor result"
        )

    messages = result.get("messages", [])

    assert messages, result

    final = messages[-1]

    assert final.get("type") == "ai", final

    assert not final.get("tool_calls"), final

    print("\n[Supervisor Final Answer]")

    print(final.get("content"))

    # 从持久化 Thread State 再读取一次。
    # 验证 Artifact 不只是当前 HTTP 响应中的临时数据。
    state = client.threads.get_state(
        thread_id
    )

    persisted_messages = (

        state.get("values", {})

        .get("messages", [])
    )

    artifacts = find_workspace_artifacts(
        persisted_messages
    )

    assert artifacts, (
        "No Workspace Artifact found "
        "in persisted Thread State"
    )

    print(
        "[PASS] Workspace Artifact "
        "preserved in Thread State"
    )

    return artifacts


# ==================================================
# 6. 下载真实产物
# ==================================================

def download_artifact(
    artifact,
    thread_id,
    output_name,
):

    assert artifact["thread_id"] == thread_id

    assert len(artifact["files"]) == 1

    file = artifact["files"][0]

    task_id = artifact["task_id"]

    file_id = file["file_id"]

    expected_path = (

        f"/workspace/threads/{thread_id}"

        f"/tasks/{task_id}"

        f"/files/{file_id}/download"
    )

    assert (
        file["download_path"]
        == expected_path
    )

    response = workspace_request(

        "GET",

        expected_path,
    )

    assert (
        response.headers["content-type"]
        .startswith(XLSX_MIME_TYPE)
    )

    assert (
        len(response.content)
        == file["size_bytes"]
    )

    output_path = WORK_DIR / output_name

    output_path.write_bytes(
        response.content
    )

    print(
        "[PASS] Supervisor artifact downloaded"
    )

    print("[Saved Artifact]", output_path)

    return response.content


# ==================================================
# 7. 首次真实文件任务
# ==================================================

def test_first_task(
    client,
    graph_id,
    thread_id,
    upload,
):

    reference = {

        "kind": "upload",

        "file_id": upload["file_id"],
    }

    # 当前阶段暂时使用文本附带文件元数据。
    # Phase 08B 由聊天附件组件自动构造。
    prompt = f"""
请处理我上传的 Excel 工作簿。

在 Sales_Data 工作表中新增 Revenue 列，
写入 Quantity * Price 的计算数值。

新建 Department_Summary 工作表，
前两列为 Department 和 Total Revenue，
每个部门一行，不需要额外的总计行。

添加 Excel 原生柱状图。
保留原始四列以及 Verification 工作表。

请真实执行文件处理，并返回修改后的 Excel。

当前上传附件：
文件名称：{upload["filename"]}

文件引用：
{json.dumps(reference, ensure_ascii=False)}
"""

    artifacts = run_supervisor(

        client,

        graph_id,

        thread_id,

        prompt,
    )

    artifact = artifacts[-1]

    content = download_artifact(

        artifact,

        thread_id,

        "sales_processed_supervisor.xlsx",
    )

    validate_excel(content)

    print("[PASS] First Supervisor task verified")

    return artifact, content


# ==================================================
# 8. 自然语言继续修改历史产物
# ==================================================

def test_followup(
    client,
    graph_id,
    thread_id,
    previous_artifact,
    previous_content,
):

    # 这里故意不再次提供 file_id。
    # 让 Supervisor 从本会话历史 ToolMessage
    # 的可见 content 中找到上一份产物引用。
    prompt = """
请在刚才生成的 Excel 文件基础上继续修改。

保留已有全部工作表、数据和图表。

新增一个名为 Followup 的工作表，
将 A1 设置为 AILAB-FOLLOWUP-OK。

请返回新的 Excel 文件。
"""

    artifacts = run_supervisor(

        client,

        graph_id,

        thread_id,

        prompt,
    )

    new_artifact = artifacts[-1]

    assert (

        new_artifact["task_id"]

        != previous_artifact["task_id"]

    ), "Supervisor did not create a new task"
    # ==================================================
    # 严格检查历史产物是否真正作为新任务输入
    # ==================================================

    store = WorkspaceFileStore()

    manifest = store.get_manifest(
        "local-demo",
        thread_id,
        new_artifact["task_id"],
    )

    expected_source = {
        "task_id": previous_artifact["task_id"],
        "file_id": previous_artifact["files"][0]["file_id"],
    }

    actual_source = manifest.get(
        "source_artifact"
    )

    print("\n[Expected Artifact Source]")
    print(
        json.dumps(
            expected_source,
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\n[Actual Artifact Source]")
    print(
        json.dumps(
            actual_source,
            ensure_ascii=False,
            indent=2,
        )
    )

    assert actual_source == expected_source, (
        "Follow-up did not reuse the previous artifact. "
        "The agent may have rebuilt the workbook "
        "from the original upload."
    )

    print("[PASS] Actual artifact lineage verified")
    content = download_artifact(

        new_artifact,

        thread_id,

        "sales_followup_supervisor.xlsx",
    )

    old_wb = load_workbook(
        io.BytesIO(previous_content)
    )

    new_wb = load_workbook(
        io.BytesIO(content)
    )

    try:

        assert set(new_wb.sheetnames) == {

            *old_wb.sheetnames,

            "Followup",
        }

        assert (

            new_wb["Followup"]["A1"].value

            == "AILAB-FOLLOWUP-OK"
        )

        for name in old_wb.sheetnames:

            assert (

                list(old_wb[name].values)

                == list(new_wb[name].values)
            )

            assert (

                len(old_wb[name]._charts)

                == len(new_wb[name]._charts)
            )

    finally:

        old_wb.close()

        new_wb.close()

    print(
        "[PASS] Natural-language follow-up "
        "using previous artifact"
    )
    return new_artifact

# ==================================================
# 9. 主流程
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--graph-id",
        default=None,
    )

    parser.add_argument(
        "--followup",
        action="store_true",
    )

    args = parser.parse_args()

    graph_id = get_graph_id(
        args.graph_id
    )

    print("=" * 60)

    print("AILab Supervisor Workspace Test")

    print("=" * 60)

    client = get_sync_client(
        url=BASE_URL
    )

    thread = client.threads.create()

    thread_id = thread["thread_id"]

    print("[Graph ID]", graph_id)

    print("[Thread ID]", thread_id)

    original = INPUT_FILE.read_bytes()

    upload = upload_excel(thread_id)

    artifact, content = test_first_task(

        client,

        graph_id,

        thread_id,

        upload,
    )

    if args.followup:

        artifact = test_followup(
            client,
            graph_id,
            thread_id,
            artifact,
            content,
        )

    assert INPUT_FILE.read_bytes() == original

    print("[PASS] Original input unchanged")

    print("\n[Final Artifact]")

    print(
        json.dumps(
            artifact,
            ensure_ascii=False,
            indent=2,
        )
    )

    print("\n[Thread ID]", thread_id)

    print("=" * 60)

    print(
        "ALL SUPERVISOR WORKSPACE TESTS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    main()
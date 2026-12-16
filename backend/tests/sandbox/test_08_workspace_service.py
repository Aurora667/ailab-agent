"""Phase 07B - Workspace Service integration test."""

import argparse
import os
import secrets
import uuid

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from openpyxl import load_workbook

from api.files_api import (
    create_files_router,
    LOCAL_USER_ID,
)

from file_manager.storage import (
    WorkspaceFileStore,
    XLSX_MIME_TYPE,
)

from tests.sandbox.test_03_docker_runtime import (
    INPUT_FILE,
    WORK_DIR,
    validate_excel,
)


TASK = """
请处理上传的 Excel 工作簿：

1. 在 Sales_Data 中新增 Revenue 列。
2. Revenue = Quantity * Price，保存计算后的数值。
3. 新建 Department_Summary 工作表。
4. 前两列为 Department 和 Total Revenue，
   每个部门一行，不需要额外总计行。
5. 添加 Excel 原生柱状图。
6. 保留原始四列及 Verification 工作表。
7. 保存为 /output/sales_processed.xlsx。
8. 完成必要检查后返回文件。

请真实执行任务。
"""


# ==================================================
# 1. HTTP 响应检查
# ==================================================

def require_status(response, expected):

    if response.status_code != expected:

        raise AssertionError(
            f"Expected HTTP {expected}, "
            f"got {response.status_code}: "
            f"{response.text[:2000]}"
        )


# ==================================================
# 2. 上传原始文件
# ==================================================

def test_upload(client, prefix, original):

    response = client.post(
        f"{prefix}/uploads",
        files={
            "file": (
                INPUT_FILE.name,
                original,
                XLSX_MIME_TYPE,
            )
        },
    )

    require_status(response, 201)

    metadata = response.json()

    assert metadata["size_bytes"] == len(original)

    print("[PASS] Upload API")
    print("[Local File ID]", metadata["file_id"])

    response = client.get(
        metadata["download_path"]
    )

    require_status(response, 200)

    assert response.content == original

    print("[PASS] Original file download")

    return metadata


# ==================================================
# 3. 执行真实 Workspace Task
# ==================================================

def test_create_task(client, prefix, upload):

    response = client.post(
        f"{prefix}/tasks",
        json={
            "task": TASK,
            "source": {
                "kind": "upload",
                "file_id": upload["file_id"],
            },
        },
    )

    require_status(response, 201)

    result = response.json()

    assert result["status"] == "success"

    artifact = result["artifact"]

    assert (
        artifact["type"]
        == "ailab_generated_files"
    )

    assert len(artifact["files"]) == 1

    print("[PASS] Real Workspace Task")

    print("\n[Agent Final Answer]")
    print(result["content"])

    print("\n[Task ID]", artifact["task_id"])

    return artifact


# ==================================================
# 4. 下载并独立校验真实产物
# ==================================================

def test_artifact_download(
    client,
    prefix,
    artifact,
):

    file = artifact["files"][0]

    response = client.get(
        file["download_path"]
    )

    require_status(response, 200)

    assert (
        response.headers["content-type"]
        .startswith(XLSX_MIME_TYPE)
    )

    assert (
        "attachment"
        in response.headers["content-disposition"]
    )

    content = response.content

    assert len(content) == file["size_bytes"]

    # 使用原有的确定性业务校验。
    # 不相信 Agent 自己报告的计算结果。
    validate_excel(content)

    output_path = (
        WORK_DIR
        / "sales_processed_service.xlsx"
    )

    output_path.write_bytes(content)

    print("[PASS] Artifact HTTP download")
    print("[PASS] Independent Excel validation")
    print("[Saved Artifact]", output_path)

    # 查询已持久化的任务
    response = client.get(
        f"{prefix}/tasks/{artifact['task_id']}"
    )

    require_status(response, 200)

    assert response.json() == artifact

    print("[PASS] Persistent artifact lookup")

    return content


# ==================================================
# 5. 权限及异常输入检查
# ==================================================

def test_access_control(
    client,
    prefix,
    artifact,
    upload,
):

    file = artifact["files"][0]

    wrong_thread = str(uuid.uuid4())

    wrong_url = (
        f"/workspace/threads/{wrong_thread}"
        f"/tasks/{artifact['task_id']}"
        f"/files/{file['file_id']}/download"
    )

    response = client.get(wrong_url)

    require_status(response, 404)

    # 伪造文件 ID，必须在调用 LLM 前失败
    response = client.post(
        f"{prefix}/tasks",
        json={
            "task": "Test invalid input",
            "source": {
                "kind": "upload",
                "file_id": uuid.uuid4().hex,
            },
        },
    )

    require_status(response, 404)

    # 错误鉴权 Token
    response = client.get(
        upload["download_path"],
        headers={
            "X-Workspace-Token": "invalid-token"
        },
    )

    require_status(response, 401)

    print("[PASS] Cross-thread access rejected")
    print("[PASS] Invalid file reference rejected")
    print("[PASS] Unauthorized request rejected")


# ==================================================
# 6. 可选：继续处理历史生成文件
# ==================================================

def test_followup(
    client,
    prefix,
    artifact,
    store,
    thread_id,
):

    file = artifact["files"][0]

    request = {
        "task": (
            "基于当前工作簿继续修改。"
            "保留已有三个工作表、所有数据和图表。"
            "新建 Followup 工作表，"
            "将 A1 设置为 AILAB-FOLLOWUP-OK。"
            "保存为 /output/sales_followup.xlsx。"
        ),
        "source": {
            "kind": "artifact",
            "task_id": artifact["task_id"],
            "file_id": file["file_id"],
        },
    }

    previous = store.get_manifest(
        LOCAL_USER_ID,
        thread_id,
        artifact["task_id"],
    )

    scripts = [
        item["virtual_path"]
        for item in previous["files"]
        if item["kind"] == "snapshot"
        and item["virtual_path"].startswith(
            "/workspace/"
        )
        and item["filename"].endswith(".py")
    ]

    # 如果上一轮生成了 Python 脚本，
    # 顺便验证任务服务中的按需恢复机制。
    if scripts:

        request["restore"] = {
            "task_id": artifact["task_id"],
            "paths": [scripts[0]],
        }

    response = client.post(
        f"{prefix}/tasks",
        json=request,
    )

    require_status(response, 201)

    result = response.json()

    new_artifact = result["artifact"]

    assert (
        new_artifact["task_id"]
        != artifact["task_id"]
    )

    assert len(new_artifact["files"]) == 1

    new_file = new_artifact["files"][0]

    response = client.get(
        new_file["download_path"]
    )

    require_status(response, 200)

    output_path = (
        WORK_DIR
        / "sales_followup_service.xlsx"
    )

    output_path.write_bytes(response.content)

    # 独立检查两次产物。
    old_response = client.get(
        file["download_path"]
    )

    require_status(old_response, 200)

    import io

    old_wb = load_workbook(
        io.BytesIO(old_response.content)
    )

    new_wb = load_workbook(output_path)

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

    manifest = store.get_manifest(
        LOCAL_USER_ID,
        thread_id,
        new_artifact["task_id"],
    )

    assert manifest["source_artifact"] == {
        "task_id": artifact["task_id"],
        "file_id": file["file_id"],
    }

    if scripts:

        assert (
            manifest["restored_from"]
            == request["restore"]
        )

        assert any(
            item["virtual_path"] == scripts[0]
            for item in manifest["files"]
        )

        print("[PASS] Historical snapshot restored")

    print("[PASS] Historical artifact reused")
    print("[PASS] Task lineage preserved")
    print("[PASS] Follow-up workbook validated")
    print("[Saved Artifact]", output_path)


# ==================================================
# 7. 主测试流程
# ==================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--followup",
        action="store_true",
    )

    args = parser.parse_args()

    print("=" * 60)
    print("AILab Workspace Service Test")
    print("=" * 60)

    original = INPUT_FILE.read_bytes()

    thread_id = str(uuid.uuid4())

    # 测试文件与正式用户文件分开存储
    store = WorkspaceFileStore(
        WORK_DIR / "phase07b_storage"
    )

    token = secrets.token_urlsafe(32)

    os.environ[
        "AILAB_WORKSPACE_API_TOKEN"
    ] = token

    app = FastAPI()

    app.include_router(
        create_files_router(store)
    )

    prefix = (
        f"/workspace/threads/{thread_id}"
    )

    with TestClient(app) as client:

        client.headers.update({
            "X-Workspace-Token": token,
        })

        upload = test_upload(
            client,
            prefix,
            original,
        )

        artifact = test_create_task(
            client,
            prefix,
            upload,
        )

        test_artifact_download(
            client,
            prefix,
            artifact,
        )

        test_access_control(
            client,
            prefix,
            artifact,
            upload,
        )

        if args.followup:

            test_followup(
                client,
                prefix,
                artifact,
                store,
                thread_id,
            )

    assert INPUT_FILE.read_bytes() == original

    print("[PASS] Original input preserved")

    print("\n[Thread ID]", thread_id)
    print("[Storage Root]", store.root)

    print("\n" + "=" * 60)
    print("ALL WORKSPACE SERVICE TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":

    main()
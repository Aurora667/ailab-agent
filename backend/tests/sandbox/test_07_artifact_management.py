"""Phase 07A - Artifact Management Test."""

import json
import uuid

from file_manager.storage import (
    WorkspaceFileStore,
)

from sandbox_manager.function_03_docker_backend import (
    DockerSandboxBackend,
    docker_control,
)

from sandbox_manager.function_05_artifact_exporter import (
    export_task,
    restore_snapshot,
)

from tests.sandbox.test_03_docker_runtime import (
    INPUT_FILE,
    WORK_DIR,
    PROCESS_CODE,
    validate_excel,
)


USER_ID = "local-demo"

THREAD_ID = str(uuid.uuid4())

SCRIPT_PATH = "/workspace/process.py"

CAPTURE_PATH = (
    "/large_tool_results/phase07_demo.txt"
)

EXPECTED_CAPTURE = "".join(

    f"row-{i:04d}: AILab Sandbox\n"

    for i in range(300)

).encode("utf-8")


# ==================================================
# 1. 预期拒绝测试
# ==================================================

def expect_rejected(function):

    try:

        function()

    except (
        ValueError,
        FileNotFoundError,
    ):

        return

    raise AssertionError(
        "Expected operation to be rejected"
    )


# ==================================================
# 2. 保存用户上传文件
# ==================================================

def test_upload(store):

    original = INPUT_FILE.read_bytes()

    metadata = store.save_upload(

        USER_ID,

        THREAD_ID,

        INPUT_FILE.name,

        original,
    )

    saved_meta, saved_data = store.read_upload(

        USER_ID,

        THREAD_ID,

        metadata["file_id"],
    )

    assert saved_data == original

    assert saved_meta == metadata

    print("[PASS] Persistent user upload")

    # 拒绝跨用户访问
    expect_rejected(

        lambda: store.read_upload(

            "another-user",

            THREAD_ID,

            metadata["file_id"],
        )
    )

    # 拒绝跨会话访问
    expect_rejected(

        lambda: store.read_upload(

            USER_ID,

            "another-thread",

            metadata["file_id"],
        )
    )

    # 拒绝不安全文件名
    expect_rejected(

        lambda: store.save_upload(

            USER_ID,

            THREAD_ID,

            "../evil.xlsx",

            original,
        )
    )

    # 拒绝伪造的 XLSX 文件
    expect_rejected(

        lambda: store.save_upload(

            USER_ID,

            THREAD_ID,

            "fake.xlsx",

            b"not a workbook",
        )
    )

    print("[PASS] User and thread scope checks")

    print("[PASS] Upload filename and format validation")

    return metadata, original


# ==================================================
# 3. 第一次 Sandbox 执行任务
# ==================================================

def run_first_sandbox(
    store,
    upload,
    original,
):

    backend = DockerSandboxBackend(

        input_files={

            upload["filename"]: original,
        }
    )

    with backend:

        print("\n[Sandbox A]", backend.id)

        result = backend.write(

            SCRIPT_PATH,

            PROCESS_CODE,
        )

        assert result.error is None, result

        result = backend.execute(

            "python /workspace/process.py"
        )

        assert result.exit_code == 0, result

        print(result.output)

        # 制造真实的原生 Offload 文件
        capture = backend.execute_with_offload(

            (
                "python -c \""
                "for i in range(300): "
                "print(f'row-{i:04d}: AILab Sandbox')"
                "\""
            ),

            CAPTURE_PATH,

            max_inline_bytes=512,

            max_capture_bytes=1024 * 1024,
        )

        assert capture.offloaded

        assert capture.response.exit_code == 0

        assert not capture.response.truncated

        print("[PASS] Native result offloaded")

        # 必须在容器销毁前导出
        manifest = export_task(

            backend,

            store,

            user_id=USER_ID,

            thread_id=THREAD_ID,

            source_upload_ids=[

                upload["file_id"],
            ],
        )

        paths = {

            item["virtual_path"]

            for item in manifest["files"]
        }

        assert {

            SCRIPT_PATH,

            CAPTURE_PATH,

            "/output/sales_processed.xlsx",

        }.issubset(paths)

        print("[PASS] Complete task persisted")

    # 此处第一次容器已经销毁
    remaining = docker_control(

        "ps",

        "-a",

        "--filter",

        f"name={backend.name}",

        "--format",

        "{{.Names}}",
    )

    assert (
        backend.name
        not in remaining.splitlines()
    )

    print("[PASS] Sandbox A destroyed")

    return manifest


# ==================================================
# 4. 容器销毁后读取真实文件
# ==================================================

def test_persistent_artifacts(
    store,
    manifest,
    original,
):

    task_id = manifest["task_id"]

    saved_manifest = store.get_manifest(

        USER_ID,

        THREAD_ID,

        task_id,
    )

    assert saved_manifest == manifest

    artifacts = store.list_artifacts(

        USER_ID,

        THREAD_ID,

        task_id,
    )

    assert len(artifacts) == 1

    artifact = artifacts[0]

    metadata, content = store.read_artifact(

        USER_ID,

        THREAD_ID,

        task_id,

        artifact["file_id"],
    )

    # 已知测试数据，使用之前的独立验证函数
    validate_excel(content)

    output_path = (

        WORK_DIR

        / "sales_processed_persisted.xlsx"
    )

    output_path.write_bytes(content)

    assert INPUT_FILE.read_bytes() == original

    print("[PASS] Persistent Excel artifact verified")

    print("[Saved Artifact]", output_path)

    # 最终产物跨用户、跨会话访问测试
    expect_rejected(

        lambda: store.read_artifact(

            "another-user",

            THREAD_ID,

            task_id,

            artifact["file_id"],
        )
    )

    expect_rejected(

        lambda: store.read_artifact(

            USER_ID,

            "another-thread",

            task_id,

            artifact["file_id"],
        )
    )

    snapshot = next(

        item

        for item in manifest["files"]

        if item["virtual_path"] == CAPTURE_PATH
    )

    # 内部上下文不能通过最终产物接口读取
    expect_rejected(

        lambda: store.read_artifact(

            USER_ID,

            THREAD_ID,

            task_id,

            snapshot["file_id"],
        )
    )

    _, saved_capture = store.read_snapshot(

        USER_ID,

        THREAD_ID,

        task_id,

        snapshot["file_id"],
    )

    assert saved_capture == EXPECTED_CAPTURE

    print("[PASS] Full offloaded result persisted")

    print("[PASS] Snapshot separated from artifact")

    return content


# ==================================================
# 5. 第二次 Sandbox 恢复历史上下文
# ==================================================

def test_restore(
    store,
    task_id,
):

    with DockerSandboxBackend() as backend:

        print("\n[Sandbox B]", backend.id)

        # 只恢复历史工具结果
        restored = restore_snapshot(

            backend,

            store,

            user_id=USER_ID,

            thread_id=THREAD_ID,

            task_id=task_id,

            paths=[CAPTURE_PATH],
        )

        assert restored == [
            CAPTURE_PATH,
        ]

        # 尚未恢复 Python 文件
        missing = backend.download_files([

            SCRIPT_PATH,

        ])[0]

        assert missing.error == "file_not_found"

        print("[PASS] Selective snapshot restore")

        # 使用原生 read 分页读取历史结果
        result = backend.read(

            CAPTURE_PATH,

            offset=150,

            limit=3,
        )

        assert result.error is None

        content = result.file_data["content"]

        for index in range(150, 153):

            assert f"row-{index:04d}" in content

        assert "row-0149" not in content

        assert "row-0153" not in content

        print("\n[Reloaded Historical Context]")

        print(content)

        print("[PASS] Native paginated history recovery")

        # 再按需恢复之前的 Python 代码
        restore_snapshot(

            backend,

            store,

            user_id=USER_ID,

            thread_id=THREAD_ID,

            task_id=task_id,

            paths=[SCRIPT_PATH],
        )

        downloaded = backend.download_files([

            SCRIPT_PATH,

        ])[0]

        assert downloaded.error is None

        assert (
            downloaded.content.decode("utf-8")
            == PROCESS_CODE
        )

        print("[PASS] Historical Python script restored")

        # 最终交付文件不能混入内部快照恢复接口
        expect_rejected(

            lambda: restore_snapshot(

                backend,

                store,

                user_id=USER_ID,

                thread_id=THREAD_ID,

                task_id=task_id,

                paths=[
                    "/output/sales_processed.xlsx"
                ],
            )
        )

    print("[PASS] Sandbox B cleanup")


# ==================================================
# 6. 测试失败时不发布残缺任务
# ==================================================

def test_atomic_publication(store):

    tasks_dir = (

        store.root

        / "users"

        / f"u_{USER_ID}"

        / "threads"

        / f"t_{THREAD_ID}"

        / "tasks"
    )

    before = set(tasks_dir.iterdir())

    expect_rejected(

        lambda: store.save_task(

            USER_ID,

            THREAD_ID,

            [
                (
                    "/workspace/partial.py",
                    b"print(1)",
                ),

                (
                    "/output/invalid.xlsx",
                    b"not a workbook",
                ),
            ],
        )
    )

    after = set(tasks_dir.iterdir())

    assert before == after

    print("[PASS] Atomic task publication")


# ==================================================
# 7. 文件完整性检查
# ==================================================

def test_integrity(store, workbook):

    import shutil

    # 使用独立的临时测试任务，
    # 不破坏之前真正保存的任务。
    manifest = store.save_task(

        USER_ID,

        THREAD_ID,

        [
            (
                "/output/integrity_test.xlsx",
                workbook,
            )
        ],
    )

    task_id = manifest["task_id"]

    artifact = manifest["files"][0]

    folder = (

        store.root

        / "users"

        / f"u_{USER_ID}"

        / "threads"

        / f"t_{THREAD_ID}"

        / "tasks"

        / task_id
    )

    blob = (

        folder

        / "blobs"

        / f"{artifact['file_id']}.bin"
    )

    try:

        # 修改文件内容但不修改 Metadata
        original = blob.read_bytes()

        changed = bytes([
            original[0] ^ 1
        ]) + original[1:]

        blob.write_bytes(changed)

        expect_rejected(

            lambda: store.read_artifact(

                USER_ID,

                THREAD_ID,

                task_id,

                artifact["file_id"],
            )
        )

        print("[PASS] SHA256 integrity check")

    finally:

        # 只删除本次专门用于破坏性测试的任务
        shutil.rmtree(folder)


# ==================================================
# 8. 主流程
# ==================================================

def main():

    print("=" * 60)

    print("AILab Artifact Management Test")

    print("=" * 60)

    # 测试数据与正式存储分开
    storage_root = (

        WORK_DIR

        / "phase07_storage"
    )

    store = WorkspaceFileStore(
        storage_root
    )

    upload, original = test_upload(
        store
    )

    manifest = run_first_sandbox(

        store,

        upload,

        original,
    )

    # 重新创建 Store 对象，
    # 验证不依赖之前的内存状态
    store = WorkspaceFileStore(
        storage_root
    )

    workbook = test_persistent_artifacts(

        store,

        manifest,

        original,
    )

    test_restore(

        store,

        manifest["task_id"],
    )

    test_atomic_publication(store)

    test_integrity(store, workbook)

    print("\n[Task Manifest]")

    print(

        json.dumps(

            manifest,

            ensure_ascii=False,

            indent=2,
        )
    )

    print("\n[Storage Root]", storage_root)

    print("[User ID]", USER_ID)

    print("[Thread ID]", THREAD_ID)

    print("[Task ID]", manifest["task_id"])

    print("\n" + "=" * 60)

    print("ALL ARTIFACT MANAGEMENT TESTS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    main()
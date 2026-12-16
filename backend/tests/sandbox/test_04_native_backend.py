"""Phase 04 - Native DeepAgents Sandbox Backend Test."""

import asyncio
import hashlib

from sandbox_manager.function_03_docker_backend import (
    DockerSandboxBackend,
    docker_control,
)

# 复用上一阶段已经测试的 Excel 代码和校验函数
from tests.sandbox.test_03_docker_runtime import (
    INPUT_FILE,
    WORK_DIR,
    PROCESS_CODE,
    validate_excel,
    verify_runtime,
    verify_container_config,
)


# ==========================================================
# 1. 原生 Execute 测试
# ==========================================================

def test_execute(backend):

    result = backend.execute(

        "python -c \"print('Hello Native Sandbox')\""
    )

    assert result.exit_code == 0

    assert not result.truncated

    assert (
        "Hello Native Sandbox"
        in result.output
    )

    print("[PASS] Native execute")

    # 测试非零退出状态
    result = backend.execute(

        "python -c \"raise SystemExit(7)\""
    )

    assert result.exit_code == 7

    print("[PASS] Non-zero exit code preserved")


# ==========================================================
# 2. 原生文件传输
# ==========================================================

def test_transfer(backend):

    content = "AILab Native Backend\n中文文件测试\n"

    binary_content = content.encode("utf-8")

    uploads = backend.upload_files([

        (
            "/workspace/demo/hello.txt",
            binary_content,
        ),

        (
            "/input/illegal.txt",
            b"must not write",
        ),
    ])

    assert uploads[0].error is None

    assert (
        uploads[1].error
        == "permission_denied"
    )

    downloads = backend.download_files([

        "/workspace/demo/hello.txt",

        "/workspace/not_found.txt",
    ])

    assert downloads[0].error is None

    assert (
        downloads[0].content
        == binary_content
    )

    assert (
        downloads[1].error
        == "file_not_found"
    )

    print("[PASS] Native file upload/download")

    print("[PASS] Partial batch success")

    print("[PASS] Read-only input protected")


# ==========================================================
# 3. 测试路径与符号链接
# ==========================================================

def test_invalid_paths(backend):

    result = backend.download_files([

        "/workspace/../etc/passwd",

        "E:\\Windows\\test.txt",

        "/etc/passwd",
    ])

    assert all(
        response.error is not None
        for response in result
    )

    # 创建符号链接，验证下载接口拒绝
    result = backend.execute(

        "ln -s /etc/passwd /output/link.txt"
    )

    assert result.exit_code == 0

    download = backend.download_files([

        "/output/link.txt",

    ])[0]

    assert download.error is not None

    print("[PASS] Invalid transfer paths rejected")

    print("[PASS] Symlink download rejected")


# ==========================================================
# 4. 测试 BaseSandbox 原生文件操作
# ==========================================================

def test_native_filesystem(backend):

    path = "/workspace/native_demo.py"

    # 原生 write
    result = backend.write(

        path,

        "message = 'Hello AILab'\n"
        "print(message)\n",
    )

    assert result.error is None, result

    print("[PASS] Native write")

    # 原生 read
    result = backend.read(path)

    assert result.error is None, result

    assert (
        "Hello AILab"
        in result.file_data["content"]
    )

    print("[PASS] Native read")

    # 原生 edit
    result = backend.edit(

        path,

        old_string="Hello AILab",

        new_string="Hello DeepAgents",
    )

    assert result.error is None, result

    assert result.occurrences == 1

    print("[PASS] Native edit")

    # 原生 ls
    result = backend.ls("/workspace")

    assert result.error is None, result

    assert any(

        item["path"].endswith("native_demo.py")

        for item in result.entries
    )

    print("[PASS] Native ls")

    # 原生 glob
    result = backend.glob(

        pattern="*.py",

        path="/workspace",
    )

    assert result.error is None, result

    assert any(

        item["path"].endswith("native_demo.py")

        for item in result.matches
    )

    print("[PASS] Native glob")

    # 原生 grep
    result = backend.grep(

        pattern="Hello DeepAgents",

        path="/workspace",
    )

    assert result.error is None, result

    assert result.matches

    print("[PASS] Native grep")

    # 执行经过 edit 修改后的文件
    result = backend.execute(

        "python /workspace/native_demo.py"
    )

    assert result.exit_code == 0

    assert "Hello DeepAgents" in result.output

    print("[PASS] Edited Python executed")


# ==========================================================
# 5. 测试原生异步接口
# ==========================================================

async def test_async_backend(backend):

    result = await backend.aexecute(

        "python -c \"print('Async OK')\""
    )

    assert result.exit_code == 0

    assert "Async OK" in result.output

    uploads = await backend.aupload_files([

        (
            "/workspace/async.txt",
            b"Async file transfer",
        )
    ])

    assert uploads[0].error is None

    downloads = await backend.adownload_files([

        "/workspace/async.txt",
    ])

    assert downloads[0].error is None

    assert (
        downloads[0].content
        == b"Async file transfer"
    )

    result = await backend.aread(

        "/workspace/async.txt"
    )

    assert result.error is None

    print("[PASS] Native async interfaces")


# ==========================================================
# 6. 原生 Capture-at-source Offload
# ==========================================================

def test_native_offload(backend):

    capture_path = (

        "/large_tool_results/test_capture.txt"
    )

    # 300 行测试结果
    expected = "".join(

        f"row-{i:04d}: AILab Sandbox\n"

        for i in range(300)
    )

    command = (

        "python -c \""

        "for i in range(300): "

        "print(f'row-{i:04d}: AILab Sandbox')"

        "\""
    )

    result = backend.execute_with_offload(

        command,

        capture_path,

        max_inline_bytes=512,

        max_capture_bytes=1024 * 1024,
    )

    assert result.offloaded is True, result

    assert result.response.exit_code == 0

    assert not result.response.truncated

    print("\n[Native Offload Preview]")

    print(result.response.output[:1500])

    # 从容器取回完整结果
    download = backend.download_files([

        capture_path,

    ])[0]

    assert download.error is None, download

    assert (

        download.content.decode("utf-8")

        == expected
    )

    print("[PASS] Full offloaded result preserved")

    # 使用原生分页读取重新加载指定部分
    read_result = backend.read(

        capture_path,

        offset=150,

        limit=3,
    )

    assert read_result.error is None

    assert (

        "row-0150"

        in read_result.file_data["content"]
    )

    print("\n[Reloaded Result]")

    print(read_result.file_data["content"])

    print("[PASS] Offloaded content reloaded by page")


# ==========================================================
# 7. 使用 Native Backend 处理 Excel
# ==========================================================

def test_excel_task(backend):

    result = backend.write(

        "/workspace/process.py",

        PROCESS_CODE,
    )

    assert result.error is None, result

    result = backend.execute(

        "python /workspace/process.py"
    )

    assert result.exit_code == 0, result

    print("\n[Excel Execution]")

    print(result.output)

    download = backend.download_files([

        "/output/sales_processed.xlsx",

    ])[0]

    assert download.error is None, download

    assert download.content is not None

    # 复用上一阶段的独立数据校验
    validate_excel(download.content)

    output_path = (

        WORK_DIR

        / "sales_processed_native.xlsx"
    )

    output_path.write_bytes(

        download.content
    )

    print("[PASS] Native Excel artifact exported")

    print("[Saved Artifact]", output_path)


# ==========================================================
# 8. 超时与清理测试
# ==========================================================

def test_timeout():

    backend = DockerSandboxBackend()

    with backend:

        result = backend.execute(

            "sleep 30",

            timeout=2,
        )

        assert result.exit_code == 124

        assert (

            "destroyed"

            in result.output
        )

        print("[PASS] Native execution timeout")

    remaining = docker_control(

        "ps",

        "-a",

        "--filter",

        f"name={backend.name}",

        "--format",

        "{{.Names}}",
    )

    assert backend.name not in remaining.splitlines()

    print("[PASS] Timed-out container destroyed")


# ==========================================================
# 9. 主流程
# ==========================================================

def main():

    print("=" * 60)

    print("AILab Native Sandbox Backend Test")

    print("=" * 60)

    original = INPUT_FILE.read_bytes()

    original_hash = hashlib.sha256(

        original

    ).hexdigest()

    backend = DockerSandboxBackend(

        input_files={

            "sales_demo.xlsx": original,
        }
    )

    with backend:

        print("\n[Sandbox ID]", backend.id)

        print("[Sandbox Name]", backend.name)

        verify_container_config(

            backend.name
        )

        verify_runtime(

            backend.name
        )

        test_execute(backend)

        test_transfer(backend)

        test_invalid_paths(backend)

        test_native_filesystem(backend)

        asyncio.run(

            test_async_backend(backend)
        )

        test_native_offload(backend)

        test_excel_task(backend)

        # 验证原始输入文件保持一致
        source = backend.download_files([

            "/input/sales_demo.xlsx",

        ])[0]

        assert source.error is None

        assert source.content == original

    remaining = docker_control(

        "ps",

        "-a",

        "--filter",

        f"name={backend.name}",

        "--format",

        "{{.Names}}",
    )

    assert backend.name not in remaining.splitlines()

    assert hashlib.sha256(

        INPUT_FILE.read_bytes()

    ).hexdigest() == original_hash

    print("[PASS] Original input unchanged")

    print("[PASS] Sandbox cleanup")

    test_timeout()

    print("\n" + "=" * 60)

    print("ALL NATIVE BACKEND TESTS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    main()
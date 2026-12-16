"""Phase 03 - Docker Sandbox Runtime Test.

测试：
1. 创建隔离容器。
2. 验证安全及资源配置。
3. 读取真实 Excel。
4. 在容器中写入并执行 Python。
5. 导出真实 Excel。
6. 在宿主机独立校验结果。
7. 测试超时及容器清理。

不调用 LLM，不执行模型生成的未知代码。
"""

import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import uuid

from pathlib import Path

from openpyxl import load_workbook


# ==================================================
# 1. 基础配置
# ==================================================

IMAGE_NAME = "ailab-sandbox:1.0"

WORK_DIR = (
    Path(__file__).resolve().parent
    / "_test_output"
)

INPUT_FILE = WORK_DIR / "sales_demo.xlsx"

MAX_ARTIFACT_BYTES = 50 * 1024 * 1024


# ==================================================
# 2. Docker CLI
# ==================================================

def docker(*args, data=None, timeout=60):

    result = subprocess.run(

        ["docker", *args],

        input=data,

        capture_output=True,

        timeout=timeout,

        shell=False,

    )

    if result.returncode != 0:

        raise RuntimeError(
            result.stderr.decode(
                "utf-8",
                errors="replace",
            )
        )

    return result.stdout


def sha256_file(path):

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


# ==================================================
# 3. 创建 Sandbox
# ==================================================

def create_sandbox(name, input_dir):

    container_id = docker(

        "run",

        "--detach",

        "--rm",

        "--init",

        "--name", name,

        "--label", "ailab.sandbox=smoke-test",

        "--network", "none",

        "--read-only",

        "--cap-drop", "ALL",

        "--security-opt",
        "no-new-privileges=true",

        "--cpus", "2",

        "--memory", "2g",

        "--pids-limit", "128",

        "--user", "10001:10001",

        # 仅挂载当前任务的输入目录
        "--mount",
        (
            "type=bind,"
            f"source={input_dir.resolve()},"
            "target=/input,"
            "readonly"
        ),

        # 容器内部可写的临时目录
        "--tmpfs",
        (
            "/workspace:rw,nosuid,nodev,"
            "size=128m,uid=10001,gid=10001,"
            "mode=0700"
        ),

        "--tmpfs",
        (
            "/context:rw,nosuid,nodev,"
            "size=128m,uid=10001,gid=10001,"
            "mode=0700"
        ),

        "--tmpfs",
        (
            "/output:rw,nosuid,nodev,"
            "size=64m,uid=10001,gid=10001,"
            "mode=0700"
        ),

        "--tmpfs",
        (
            "/tmp:rw,nosuid,nodev,"
            "size=128m,uid=10001,gid=10001,"
            "mode=0700"
        ),

        IMAGE_NAME,

    )

    print(
        "[PASS] Sandbox created:",
        container_id.decode().strip()[:12],
    )


# ==================================================
# 4. 检查 Docker 配置
# ==================================================

def verify_container_config(name):

    info = json.loads(
        docker("inspect", name)
    )[0]

    host_config = info["HostConfig"]

    assert host_config["ReadonlyRootfs"]

    assert host_config["NetworkMode"] == "none"

    assert host_config["Memory"] == (
        2 * 1024 ** 3
    )

    assert host_config["NanoCpus"] == (
        2_000_000_000
    )

    assert host_config["PidsLimit"] == 128

    assert "ALL" in host_config["CapDrop"]

    assert not host_config["Privileged"]

    assert info["Config"]["User"] == (
        "10001:10001"
    )

    input_mount = next(
        mount
        for mount in info["Mounts"]
        if mount["Destination"] == "/input"
    )

    assert input_mount["RW"] is False

    print("[PASS] Container security config")


# ==================================================
# 5. 检查实际运行环境
# ==================================================

def verify_runtime(name):

    code = """
import os
import socket
from pathlib import Path

assert os.getuid() == 10001

interfaces = {
    name
    for _, name in socket.if_nameindex()
}

assert interfaces == {"lo"}, interfaces

assert not Path("/var/run/docker.sock").exists()

assert "DEEPSEEK_API_KEY" not in os.environ

assert "LANGFUSE_SECRET_KEY" not in os.environ

# 原始输入目录禁止写入
try:
    Path("/input/write_probe.txt").write_text("test")
except OSError:
    print("[PASS] Input is read-only")
else:
    raise AssertionError("Input is writable")

# 系统根目录禁止写入
try:
    Path("/root_write_probe.txt").write_text("test")
except OSError:
    print("[PASS] Root filesystem write blocked")
else:
    raise AssertionError("Root filesystem writable")

# 指定工作目录允许写入
for directory in (
    "/workspace",
    "/context",
    "/output",
    "/tmp",
):
    path = Path(directory) / "probe.txt"
    path.write_text("Sandbox write test")
    assert path.read_text() == "Sandbox write test"
    path.unlink()

print("[PASS] Writable workspace directories")
print("[PASS] Non-root user")
print("[PASS] Loopback-only network")
print("[PASS] No API keys or Docker socket")
"""

    output = docker(

        "exec",

        "-i",

        name,

        "python",

        "-",

        data=code.encode("utf-8"),

    )

    print(
        output.decode("utf-8").strip()
    )


# ==================================================
# 6. 本次确定性的 Excel 处理代码
# ==================================================

PROCESS_CODE = """
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference

input_path = Path("/input/sales_demo.xlsx")
output_path = Path("/output/sales_processed.xlsx")

wb = load_workbook(input_path)

ws = wb["Sales_Data"]

headers = [
    cell.value
    for cell in ws[1]
]

assert headers == [
    "Department",
    "Product",
    "Quantity",
    "Price",
]

# 新增销售额列
ws["E1"] = "Revenue"

totals = {}

for row in range(2, ws.max_row + 1):

    department = ws.cell(row, 1).value
    quantity = ws.cell(row, 3).value
    price = ws.cell(row, 4).value

    revenue = quantity * price

    ws.cell(row, 5, revenue)

    totals[department] = (
        totals.get(department, 0)
        + revenue
    )

# 创建部门汇总表
summary = wb.create_sheet(
    "Department_Summary"
)

summary.append([
    "Department",
    "Total Revenue",
])

for department, revenue in totals.items():

    summary.append([
        department,
        revenue,
    ])

# 创建 Excel 原生图表
chart = BarChart()

chart.type = "col"

chart.title = "Department Revenue"

chart.y_axis.title = "Revenue"

chart.x_axis.title = "Department"

data = Reference(
    summary,
    min_col=2,
    min_row=1,
    max_row=summary.max_row,
)

categories = Reference(
    summary,
    min_col=1,
    min_row=2,
    max_row=summary.max_row,
)

chart.add_data(
    data,
    titles_from_data=True,
)

chart.set_categories(categories)

summary.add_chart(chart, "D2")

wb.save(output_path)

wb.close()

print("Department totals:", totals)

print("Total revenue:", sum(totals.values()))

print("Output:", output_path)
"""


# ==================================================
# 7. 写入 Python 文件并执行
# ==================================================

def execute_excel_task(name):

    # 模拟未来 DeepAgents 的 write_file
    docker(

        "exec",

        "-i",

        name,

        "python",

        "-c",

        (
            "import sys; "
            "from pathlib import Path; "
            "Path('/workspace/process.py')"
            ".write_bytes(sys.stdin.buffer.read())"
        ),

        data=PROCESS_CODE.encode("utf-8"),

    )

    print("[PASS] Python script written")

    # 模拟未来 DeepAgents 的 execute
    output = docker(

        "exec",

        name,

        "python",

        "/workspace/process.py",

        timeout=60,

    )

    print("\n[Execution Result]")

    print(output.decode("utf-8"))

    print("[PASS] Excel code executed")


# ==================================================
# 8. 导出真实二进制文件
# ==================================================

def export_excel(name):

    code = f"""
import sys
from pathlib import Path

path = Path("/output/sales_processed.xlsx")

assert path.is_file()

assert not path.is_symlink()

assert path.stat().st_size <= {MAX_ARTIFACT_BYTES}

sys.stdout.buffer.write(path.read_bytes())
"""

    # 不使用 TTY，避免破坏二进制数据
    content = docker(

        "exec",

        name,

        "python",

        "-c",

        code,

    )

    assert content.startswith(b"PK")

    assert len(content) <= MAX_ARTIFACT_BYTES

    print(
        "[PASS] Binary artifact exported:",
        len(content),
        "bytes",
    )

    return content


# ==================================================
# 9. 宿主机独立校验
# ==================================================

def validate_excel(content):

    source = load_workbook(
        INPUT_FILE,
        data_only=True,
    )

    result = load_workbook(
        io.BytesIO(content),
        data_only=True,
    )

    try:

        assert set(result.sheetnames) == {
            "Sales_Data",
            "Verification",
            "Department_Summary",
        }

        ws = result["Sales_Data"]

        assert ws["E1"].value == "Revenue"

        assert ws.max_row == 6

        # 验证原始数据未被篡改
        original_rows = list(
            source["Sales_Data"].values
        )

        output_rows = list(
            ws.values
        )

        assert [
            tuple(row[:4])
            for row in output_rows
        ] == original_rows

        # 独立验证每行销售额
        for row in output_rows[1:]:

            assert row[4] == row[2] * row[3]

        # 验证部门汇总
        summary = result[
            "Department_Summary"
        ]

        totals = dict(
            summary.iter_rows(
                min_row=2,
                max_col=2,
                values_only=True,
            )
        )

        assert totals == {
            "Sales": 2000,
            "R&D": 3100,
            "Marketing": 960,
        }

        assert sum(totals.values()) == 6060

        # 验证原始验证信息工作表
        assert (
            list(result["Verification"].values)
            == list(source["Verification"].values)
        )

        # 验证图表对象确实存在
        assert len(summary._charts) == 1

        print("[PASS] Original data preserved")
        print("[PASS] Revenue values correct")
        print("[PASS] Department totals correct")
        print("[PASS] Verification sheet preserved")
        print("[PASS] Excel chart exists")

    finally:

        source.close()

        result.close()


# ==================================================
# 10. 超时测试
# ==================================================

def test_timeout(name):

    try:

        docker(

            "exec",

            name,

            "python",

            "-c",

            "import time; time.sleep(30)",

            timeout=2,

        )

    except subprocess.TimeoutExpired:

        print("[PASS] Host execution timeout")

        # 注意：
        # Docker CLI 超时不代表容器内进程已停止。
        # 必须继续销毁容器。

        return

    raise AssertionError(
        "Execution timeout did not occur."
    )


# ==================================================
# 11. 容器清理
# ==================================================

def cleanup_sandbox(name):

    result = subprocess.run(

        ["docker", "rm", "-f", name],

        capture_output=True,

        timeout=30,

        shell=False,

    )

    if result.returncode != 0:

        error = result.stderr.decode(
            "utf-8",
            errors="replace",
        )

        # --rm 可能已经自动删除容器
        if "No such container" not in error:

            raise RuntimeError(error)

    remaining = docker(

        "ps",

        "-a",

        "--filter",

        f"name={name}",

        "--format",

        "{{.Names}}",

    ).decode("utf-8")

    assert name not in remaining.splitlines()

    print("[PASS] Sandbox destroyed")


# ==================================================
# 12. 主测试流程
# ==================================================

def main():

    print("=" * 60)

    print("AILab Docker Sandbox Runtime Test")

    print("=" * 60)

    if not INPUT_FILE.is_file():

        raise FileNotFoundError(
            f"Missing test Excel: {INPUT_FILE}"
        )

    original_hash = sha256_file(
        INPUT_FILE
    )

    task_id = uuid.uuid4().hex[:12]

    container_name = (
        f"ailab-sandbox-test-{task_id}"
    )

    # 每个任务创建独立输入目录
    with tempfile.TemporaryDirectory(
        prefix="ailab-sandbox-"
    ) as temp:

        input_dir = Path(temp)

        staged_file = (
            input_dir / INPUT_FILE.name
        )

        shutil.copy2(
            INPUT_FILE,
            staged_file,
        )

        try:

            create_sandbox(
                container_name,
                input_dir,
            )

            verify_container_config(
                container_name
            )

            verify_runtime(
                container_name
            )

            execute_excel_task(
                container_name
            )

            content = export_excel(
                container_name
            )

            validate_excel(content)

            assert sha256_file(
                staged_file
            ) == original_hash

            assert sha256_file(
                INPUT_FILE
            ) == original_hash

            print("[PASS] Input SHA256 unchanged")

            # 校验通过后才持久化最终产物
            output_path = (
                WORK_DIR
                / f"sales_processed_{task_id}.xlsx"
            )

            output_path.write_bytes(content)

            print(
                "\n[Saved Artifact]",
                output_path,
            )

            # 最后测试超时
            test_timeout(
                container_name
            )

        finally:

            cleanup_sandbox(
                container_name
            )

    print("\n" + "=" * 60)

    print("ALL DOCKER RUNTIME TESTS PASSED")

    print("=" * 60)


if __name__ == "__main__":
    main()
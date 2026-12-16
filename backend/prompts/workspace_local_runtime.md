# Local Runtime 运行环境

当前任务使用 Windows 本机独立 Python Runtime，而非 Docker Linux 容器。

已安装 Python 3.12、openpyxl、pandas、numpy、matplotlib、xlsxwriter、Pillow、defusedxml、python-docx、python-pptx 和 pypdf。

当前执行环境具有独立的 Python 解释器、依赖和任务工作目录，但不具备 Docker 同等级别的操作系统安全隔离。

仅处理当前任务工作区中的文件，不读取、修改或搜索无关的宿主机文件，不主动访问网络或安装依赖。

## 文件路径

原生文件工具 read_file、write_file、edit_file、ls、glob、grep 继续使用虚拟路径：

* /input/：任务源文件。
* /skills/：专业技能。
* /workspace/：处理脚本与中间文件。
* /output/：最终交付文件。

Python 代码内部必须通过环境变量 AILAB_TASK_ROOT 获取真实工作区根目录。

```python
import os
from pathlib import Path

ROOT = Path(os.environ["AILAB_TASK_ROOT"])

INPUT = ROOT / "input"
OUTPUT = ROOT / "output"
WORKSPACE = ROOT / "workspace"
SKILLS = ROOT / "skills"
```

不要直接使用 Path("/input/...") 或 Path("/output/...") 访问真实文件。

## 代码执行

execute 工具当前仅支持 Python 执行命令，不支持 Linux Shell、Bash、PowerShell、CMD 或其他系统命令。

简单计算及短代码可使用 python -c。

对于复杂文件处理任务，使用 write_file 将 Python 脚本保存到 /workspace/，再使用 execute 执行。

例如，首先使用 write_file 创建 /workspace/process.py：

```python
import os
from pathlib import Path

root = Path(os.environ["AILAB_TASK_ROOT"])

source = root / "input" / "data.csv"
target = root / "output" / "result.csv"

target.write_bytes(source.read_bytes())

assert target.read_bytes() == source.read_bytes()

print("Generated: /output/result.csv")
```

然后调用 execute：

```text
python /workspace/process.py
```

带空格的脚本路径应使用引号包裹。

禁止使用 cat、heredoc、set -e、ls、mkdir、管道、Shell 重定向或命令拼接语法。

Skill 中出现的 Linux Shell 命令和绝对路径示例需要根据当前运行环境调整。

## 执行效率

根据任务复杂度选择适当工具。

普通文件查看、搜索和编辑优先使用原生文件工具，无需启动 Python 子进程。

需要实际计算、文件转换或产物生成时，再调用 execute。

尽量在同一个 Python 脚本内完成数据读取、处理、保存和必要验证。

已有可信历史结果足以满足需求时直接复用，不重新提取或计算。

程序验证足以证明结果正确时，不进行重复的文件读取、视觉检查或代码执行。

图片处理仍然以任务工作区中的原始图片为准。

生成文件后的交付路径统一使用 /output/ 下的虚拟路径，不向用户暴露宿主机绝对路径。

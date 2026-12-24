# Local Runtime

当前任务运行在 Windows 独立 Python 3.12 Runtime，具有独立解释器、依赖和任务工作目录，不具备 Docker 同等级的操作系统隔离。只处理当前任务文件，不访问无关宿主机文件、网络或安装依赖。

可用库：openpyxl、pandas、numpy、matplotlib、xlsxwriter、Pillow、defusedxml、python-docx、python-pptx、pypdf 及标准库。

工具仍使用 /input/、/skills/、/workspace/、/output/ 虚拟路径。Python 内部通过环境变量定位真实工作区：

```python
import os
from pathlib import Path
root = Path(os.environ["AILAB_TASK_ROOT"])
source = root / "input" / "data.csv"
target = root / "output" / "result.csv"
```

Python 不直接使用 Path("/input/...") 或 Path("/output/...")。

execute 仅接受 `python -c <短代码>` 或 `python /workspace/process.py`（也支持 python3；含空格的脚本路径加引号）。复杂任务用 writeFile 写入虚拟脚本路径，再 execute；两步可在同一 PTC 中完成。

不使用 cat、heredoc、set -e、ls、mkdir、管道、Shell 重定向、命令拼接、Bash、PowerShell 或 CMD。Skill 中的 Linux 绝对路径和 shell 命令应调整为上述规则。对用户返回虚拟 /output/ 路径。

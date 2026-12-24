"""Windows AILab desktop service manager. No browser or network proxy required."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

import psutil


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "workspace_storage" / "service_manager"
PYTHON = Path(sys.executable).with_name("python.exe")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


@dataclass(frozen=True)
class Service:
    key: str
    name: str
    directory: Path
    port: int
    url: str
    compose: bool = False


SERVICES = (
    Service("milvus", "向量数据库 · Milvus", ROOT / "infrastructure" / "milvus", 19091,
            "http://127.0.0.1:19091/webui/", True),
    Service("langfuse", "Langfuse", Path(os.getenv("AILAB_LANGFUSE_DIR", "E:/langfuse")), 3000,
            os.getenv("AILAB_LANGFUSE_URL", "http://localhost:3000"), True),
    Service("backend", "Agent 后端", ROOT / "backend", 2025, "http://localhost:2025/docs"),
    Service("frontend", "Agent 前端", ROOT / "frontend", 3001,
            "http://localhost:3001/?chatHistoryOpen=true"),
)


def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def current_process(pid, started):
    try:
        proc = psutil.Process(pid)
        if proc.is_running() and abs(proc.create_time() - started) < 0.01:
            return proc
    except (psutil.Error, ValueError, TypeError):
        pass
    return None


def matches_service(process, service):
    try:
        if Path(process.cwd()).resolve() != service.directory.resolve():
            return False
        command = " ".join(process.cmdline()).lower()
        executable = process.name().lower()
        if service.key == "backend":
            return executable.startswith("python") and "langgraph_cli" in command and "dev" in command
        if service.key == "frontend":
            return executable.startswith("node") and (("next" in command and "dev" in command) or "next-server" in command or ("pnpm" in command and "dev" in command))
    except (psutil.Error, OSError):
        pass
    return False


def listening_service(service):
    """Recognize only a process in the project's directory, never an arbitrary port owner."""
    try:
        connections = psutil.net_connections(kind="tcp")
        for connection in connections:
            if connection.status != psutil.CONN_LISTEN or not connection.pid or connection.laddr.port != service.port:
                continue
            listener = psutil.Process(connection.pid)
            matches = [proc for proc in (listener, *listener.parents()) if matches_service(proc, service)]
            if matches:
                return matches[-1]
    except (psutil.Error, OSError):
        pass
    return None


def service_environment():
    prefix = PYTHON.parent
    env = os.environ.copy()
    env.update({"CONDA_PREFIX": str(prefix), "CONDA_DEFAULT_ENV": "langchain_ptc",
                "PYTHONUTF8": "1", "AILAB_TOOL_CALLING_MODE": "ptc", "AILAB_PTC_ARTIFACTS": "1"})
    env["PATH"] = os.pathsep.join([str(prefix), str(prefix / "Scripts"), str(prefix / "Library" / "bin"), env.get("PATH", "")])
    return env


class ServiceManager:
    def __init__(self, runtime=RUNTIME):
        self.runtime = runtime
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.state_file = runtime / "processes.json"
        self.lock = threading.Lock()
        self.docker_lock = threading.Lock()

    def log_path(self, service):
        return self.runtime / f"{service.key}.log"

    def _state(self):
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _remember(self, service, process=None):
        with self.lock:
            state = self._state()
            if process is None:
                state.pop(service.key, None)
            else:
                state[service.key] = {"pid": process.pid, "created": process.create_time()}
            temporary = self.state_file.with_suffix(".tmp")
            temporary.write_text(json.dumps(state), encoding="utf-8")
            temporary.replace(self.state_file)

    def _managed(self, service):
        with self.lock:
            entry = self._state().get(service.key, {})
        if not isinstance(entry, dict) or "pid" not in entry or "created" not in entry:
            return None
        process = current_process(entry["pid"], entry["created"])
        return process if process and matches_service(process, service) else None

    @staticmethod
    def _docker():
        executable = shutil.which("docker")
        if not executable:
            raise RuntimeError("未找到 Docker CLI，请检查 Docker Desktop 安装。")
        return executable

    def _compose(self, service, *args, timeout=120):
        if not service.directory.is_dir():
            raise RuntimeError(f"项目目录不存在：{service.directory}")
        return subprocess.run([self._docker(), "compose", *args], cwd=service.directory,
                              creationflags=NO_WINDOW, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)

    def _compose_status(self, service):
        result = self._compose(service, "ps", "--all", "--format", "json", timeout=8)
        if result.returncode:
            return "Docker 未就绪"
        raw = result.stdout.strip()
        if not raw:
            return "已停止"
        try:
            records = json.loads(raw) if raw.startswith("[") else [json.loads(line) for line in raw.splitlines() if line.strip()]
        except ValueError:
            return "运行中" if port_open(service.port) else "状态未知"
        running = [item for item in records if str(item.get("State", "")).lower() == "running"]
        if not running:
            return "已停止"
        if len(running) < len(records):
            return "部分运行"
        return "运行中" if port_open(service.port) else "启动中"

    def status(self, service):
        try:
            if service.compose:
                return self._compose_status(service)
            managed = self._managed(service)
            if port_open(service.port):
                return "运行中" if managed or listening_service(service) else "端口已占用"
            return "启动中" if managed else "已停止"
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            return "Docker 未就绪" if service.compose else "状态未知"

    def _engine_ready(self):
        try:
            result = subprocess.run([self._docker(), "info", "--format", "{{.ServerVersion}}"],
                                    creationflags=NO_WINDOW, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=8)
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _ensure_docker(self):
        with self.docker_lock:
            if self._engine_ready():
                return
            docker = Path(self._docker()).resolve()
            candidates = [docker.parents[2] / "Docker Desktop.exe",
                          Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Docker" / "Docker" / "Docker Desktop.exe"]
            desktop = next((path for path in candidates if path.is_file()), None)
            if desktop:
                subprocess.Popen([str(desktop)], creationflags=NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if self._engine_ready():
                    return
                if desktop is None:
                    break
                time.sleep(2)
            raise RuntimeError("Docker 引擎未就绪，请先打开 Docker Desktop 后重试。")

    def _local_command(self, service):
        if service.key == "backend":
            if not PYTHON.is_file():
                raise RuntimeError("未找到 langchain_ptc 的 Python 解释器。")
            return [str(PYTHON), "-m", "langgraph_cli", "dev", "--no-browser", "--port", str(service.port), "--allow-blocking"]
        node = shutil.which("node")
        pnpm = shutil.which("pnpm.cmd") or shutil.which("pnpm")
        if node and pnpm:
            pnpm_cli = Path(pnpm).parent / "node_modules" / "pnpm" / "bin" / "pnpm.cjs"
            if pnpm_cli.is_file():
                return [node, str(pnpm_cli), "dev", "--port", str(service.port)]
        next_cli = service.directory / "node_modules" / "next" / "dist" / "bin" / "next"
        if node and next_cli.is_file():
            return [node, str(next_cli), "dev", "--port", str(service.port)]
        raise RuntimeError("未找到前端 Node.js 或已安装的 Next.js 依赖。")

    def _log_result(self, service, result):
        with self.log_path(service).open("a", encoding="utf-8") as log:
            log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            log.write(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(f"Docker Compose 执行失败（退出码 {result.returncode}），请查看 {self.log_path(service)}")

    def start(self, service):
        if service.compose:
            self._ensure_docker()
            # Existing containers and persistent volumes are preserved.
            self._log_result(service, self._compose(service, "up", "-d", "--no-recreate", timeout=240))
            return
        if port_open(service.port):
            if self._managed(service) or listening_service(service):
                return
            raise RuntimeError(f"端口 {service.port} 已被其他或无法识别的程序占用。")
        if self._managed(service):
            return
        command = self._local_command(service)
        # A hidden, dedicated console lets the launcher later send Ctrl-C to
        # its own service without broadcasting to a user's terminal.
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        with self.log_path(service).open("ab") as log:
            log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n".encode())
            process = subprocess.Popen(command, cwd=service.directory, env=service_environment(),
                                       stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NEW_CONSOLE,
                                       startupinfo=startup)
        self._remember(service, psutil.Process(process.pid))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self._remember(service)
                raise RuntimeError(f"启动进程已退出（{process.returncode}），请查看 {self.log_path(service)}")
            if port_open(service.port):
                return
            time.sleep(0.5)

    def stop(self, service):
        if service.compose:
            self._log_result(service, self._compose(service, "stop", timeout=120))
            return
        managed = self._managed(service)
        process = managed or listening_service(service)
        if process is None:
            if port_open(service.port):
                raise RuntimeError("无法确认端口占用进程属于 AILab，未停止该进程。")
            self._remember(service)
            return
        children = process.children(recursive=True)
        if managed:
            # The helper attaches only to the dedicated console we created.
            try:
                subprocess.run([str(PYTHON), str(Path(__file__).resolve()), "--interrupt-console", str(process.pid)],
                               creationflags=NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                pass
            _, alive = psutil.wait_procs([process, *children], timeout=12)
        else:
            alive = [process, *children]
        # For manually started services, avoid interrupting their shared terminal.
        for item in reversed(alive):
            try:
                item.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(alive, timeout=5)
        for item in alive:
            try:
                item.kill()
            except psutil.NoSuchProcess:
                pass
        self._remember(service)


def interrupt_console(pid):
    import ctypes

    kernel = ctypes.windll.kernel32
    # A helper launched by a console Python can still inherit a console on
    # Windows. Detach it before attaching to the dedicated service console.
    kernel.FreeConsole()
    if not kernel.AttachConsole(pid):
        return 1
    try:
        kernel.SetConsoleCtrlHandler(None, True)
        return 0 if kernel.GenerateConsoleCtrlEvent(0, 0) else 1
    finally:
        time.sleep(0.2)
        kernel.FreeConsole()


class Launcher:
    def __init__(self, root, manager):
        self.root = root
        self.manager = manager
        self.busy = set()
        self.events = queue.Queue()
        self.polling = False
        root.title("AILab 服务管理")
        root.iconbitmap(default=str(ROOT / "scripts" / "assets" / "ailab-service.ico"))
        root.geometry("820x420")
        root.minsize(760, 390)
        root.configure(bg="#f4f5f7")
        style = ttk.Style(root)
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 18, "bold"), background="#f4f5f7", foreground="#242a33")
        style.configure("Row.TLabel", font=("Microsoft YaHei UI", 10), background="#ffffff")
        style.configure("State.TLabel", font=("Microsoft YaHei UI", 10), background="#ffffff", foreground="#606976")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("TButton", font=("Microsoft YaHei UI", 10))
        top = tk.Frame(root, bg="#f4f5f7")
        top.pack(fill="x", padx=22, pady=(20, 12))
        ttk.Label(top, text="AILab 服务管理", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="全部停止", command=lambda: self.action(False, tuple(reversed(SERVICES)))).pack(side="right", padx=(8, 0))
        ttk.Button(top, text="全部启动", command=lambda: self.action(True, SERVICES)).pack(side="right")
        self.rows = {}
        card = ttk.Frame(root, style="Card.TFrame", padding=(14, 7))
        card.pack(fill="both", expand=True, padx=22)
        card.columnconfigure(0, weight=1)
        for index, service in enumerate((SERVICES[3], SERVICES[2], SERVICES[1], SERVICES[0])):
            ttk.Label(card, text=service.name, style="Row.TLabel").grid(row=index * 2, column=0, sticky="w", pady=(12, 0))
            state = tk.StringVar(value="检查中…")
            ttk.Label(card, textvariable=state, style="State.TLabel", width=13).grid(row=index * 2, column=1, sticky="w", pady=(12, 0))
            link = tk.Label(card, text=f"localhost:{service.port}", fg="#2563a4", bg="#ffffff", cursor="hand2", font=("Microsoft YaHei UI", 10, "underline"))
            link.grid(row=index * 2, column=2, sticky="w", padx=8, pady=(12, 0))
            link.bind("<Button-1>", lambda _, s=service: webbrowser.open(s.url))
            start = ttk.Button(card, text="启动", width=7, command=lambda s=service: self.action(True, (s,)))
            stop = ttk.Button(card, text="停止", width=7, command=lambda s=service: self.action(False, (s,)))
            start.grid(row=index * 2, column=3, padx=4, pady=(12, 0))
            stop.grid(row=index * 2, column=4, padx=4, pady=(12, 0))
            ttk.Button(card, text="日志", width=7, command=lambda s=service: self.open_log(s)).grid(row=index * 2, column=5, padx=4, pady=(12, 0))
            ttk.Label(card, text=service.key if not service.compose else "Docker Compose", style="State.TLabel").grid(row=index * 2 + 1, column=0, sticky="w", pady=(0, 9))
            self.rows[service.key] = (state, start, stop)
        self.message = tk.StringVar(value="可单独启停；关闭管理窗口时服务继续运行。")
        ttk.Label(root, textvariable=self.message, wraplength=770).pack(anchor="w", padx=22, pady=12)
        root.after(100, self.drain)
        root.after(200, self.refresh)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.busy:
            messagebox.showinfo("操作进行中", "请等待当前服务启停操作结束。")
        else:
            self.root.destroy()

    def open_log(self, service):
        path = self.manager.log_path(service)
        if path.is_file():
            os.startfile(path)
        else:
            messagebox.showinfo("日志", "当前服务尚无管理器日志；手动启动的服务请查看原终端。")

    def action(self, start, services):
        selected = [service for service in services if service.key not in self.busy]
        self.busy.update(service.key for service in selected)
        for service in selected:
            self.set_status(service.key, "启动中…" if start else "停止中…")
        if not selected:
            return

        def work():
            for service in selected:
                try:
                    (self.manager.start if start else self.manager.stop)(service)
                    self.events.put(("done", service.key, self.manager.status(service), ""))
                except Exception as error:
                    self.events.put(("done", service.key, self.manager.status(service), str(error)))

        threading.Thread(target=work, daemon=True).start()

    def set_status(self, key, status):
        state, start, stop = self.rows[key]
        state.set(status)
        busy = key in self.busy
        start.configure(state="disabled" if busy or status in {"运行中", "启动中"} else "normal")
        stop.configure(state="disabled" if busy or status in {"已停止", "Docker 未就绪"} else "normal")

    def refresh(self):
        if not self.polling:
            self.polling = True
            def poll():
                for service in SERVICES:
                    self.events.put(("status", service.key, self.manager.status(service), ""))
                self.events.put(("polled", "", "", ""))
            threading.Thread(target=poll, daemon=True).start()
        self.root.after(3000, self.refresh)

    def drain(self):
        while not self.events.empty():
            kind, key, status, error = self.events.get_nowait()
            if kind == "polled":
                self.polling = False
                continue
            if kind == "done":
                self.busy.discard(key)
                self.message.set(error or f"{next(s.name for s in SERVICES if s.key == key)}：{status}")
            if key not in self.busy:
                self.set_status(key, status)
        self.root.after(100, self.drain)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--start-all", action="store_true")
    parser.add_argument("--check-ui", action="store_true")
    parser.add_argument("--interrupt-console", type=int)
    args = parser.parse_args()
    if args.interrupt_console:
        return interrupt_console(args.interrupt_console)
    manager = ServiceManager()
    if args.status:
        for service in SERVICES:
            print(service.name, service.port, manager.status(service))
        return 0
    root = tk.Tk()
    if args.check_ui:
        root.withdraw()
    launcher = Launcher(root, manager)
    if args.start_all:
        root.after(400, lambda: launcher.action(True, SERVICES))
    if args.check_ui:
        root.update_idletasks()
        assert len(launcher.rows) == 4
        root.destroy()
        print("Launcher UI created successfully")
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

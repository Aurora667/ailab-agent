"""Durable lifecycle and replay records for delegated Agent tool calls."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import os
import socket
import sqlite3
import threading
import time
from uuid import uuid4

import psutil

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from file_manager.storage import DEFAULT_STORAGE_ROOT


LEASE_SECONDS = 30
HEARTBEAT_SECONDS = 5
SERDE = JsonPlusSerializer()
OWNER_HOST = socket.gethostname()


def _owner_exited(row):
    if row["owner_host"] != OWNER_HOST or row["owner_pid"] is None:
        return False
    try:
        process = psutil.Process(row["owner_pid"])
        return not process.is_running() or process.create_time() != row["owner_started"]
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False


class TaskAlreadyRunning(RuntimeError):
    pass


class TaskJournal:
    def __init__(self, path=DEFAULT_STORAGE_ROOT / "task_runs.sqlite3"):
        self.path = path
        self._ready = False
        self._lock = threading.Lock()

    @contextmanager
    def connect(self):
        with self._lock:
            if not self._ready:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(self.path, timeout=15)) as db:
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("""
                        CREATE TABLE IF NOT EXISTS task_runs (
                            task_id TEXT PRIMARY KEY,
                            thread_id TEXT NOT NULL,
                            tool_call_id TEXT NOT NULL,
                            tool_name TEXT NOT NULL,
                            run_id TEXT,
                            execution_plan TEXT,
                            fingerprint TEXT NOT NULL,
                            status TEXT NOT NULL,
                            phase TEXT NOT NULL,
                            attempt INTEGER NOT NULL,
                            created_at REAL NOT NULL,
                            updated_at REAL NOT NULL,
                            owner TEXT,
                            owner_host TEXT,
                            owner_pid INTEGER,
                            owner_started REAL,
                            lease_until REAL,
                            result_type TEXT,
                            result BLOB,
                            checkpoint_type TEXT,
                            checkpoint BLOB,
                            workspace_graph_thread_id TEXT,
                            graph_thread_id TEXT,
                            checkpoint_step INTEGER NOT NULL DEFAULT 0
                        )
                    """)
                    db.execute("CREATE INDEX IF NOT EXISTS task_runs_thread ON task_runs(thread_id, created_at)")
                    columns = {row[1] for row in db.execute("PRAGMA table_info(task_runs)")}
                    for name, column_type in {
                        "execution_plan": "TEXT", "owner_host": "TEXT",
                        "owner_pid": "INTEGER", "owner_started": "REAL",
                        "workspace_graph_thread_id": "TEXT",
                        "graph_thread_id": "TEXT",
                    }.items():
                        if name not in columns:
                            db.execute(f"ALTER TABLE task_runs ADD COLUMN {name} {column_type}")
                    db.execute("""
                        CREATE TABLE IF NOT EXISTS workspace_snapshots (
                            task_id TEXT NOT NULL,
                            snapshot_id TEXT NOT NULL,
                            manifest TEXT NOT NULL,
                            created_at REAL NOT NULL,
                            PRIMARY KEY (task_id, snapshot_id)
                        )
                    """)
                    db.execute("""
                        CREATE TABLE IF NOT EXISTS workspace_snapshot_blobs (
                            task_id TEXT NOT NULL,
                            digest TEXT NOT NULL,
                            content BLOB NOT NULL,
                            PRIMARY KEY (task_id, digest)
                        )
                    """)
                    db.execute("""
                        CREATE TABLE IF NOT EXISTS execution_events (
                            seq INTEGER PRIMARY KEY AUTOINCREMENT,
                            task_id TEXT NOT NULL,
                            attempt INTEGER NOT NULL,
                            event_id TEXT NOT NULL,
                            kind TEXT NOT NULL,
                            timestamp REAL NOT NULL,
                            payload TEXT NOT NULL
                        )
                    """)
                    db.execute("CREATE INDEX IF NOT EXISTS execution_events_task ON execution_events(task_id, seq)")
                    db.commit()
                self._ready = True
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def claim(self, thread_id, tool_call_id, tool_name, args, run_id=None, provider=None, execution_plan=None):
        task_id = hashlib.sha256(f"{thread_id}\0{tool_name}\0{tool_call_id}".encode()).hexdigest()[:32]
        fingerprint = hashlib.sha256(json.dumps(
            {"args": args, "provider": provider, "execution_plan": execution_plan}, sort_keys=True, ensure_ascii=False,
        ).encode()).hexdigest()
        now = time.time()
        owner = uuid4().hex
        owner_pid = os.getpid()
        owner_started = psutil.Process(owner_pid).create_time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT fingerprint, status, lease_until, result_type, result,
                    owner_host, owner_pid, owner_started FROM task_runs WHERE task_id=?
            """, (task_id,)).fetchone()
            if row:
                if row["fingerprint"] != fingerprint:
                    raise ValueError("Task identity was reused with different arguments")
                if row["status"] == "succeeded":
                    return TaskExecution(self, task_id, owner, tool_name, True, SERDE.loads_typed((row["result_type"], row["result"])))
                if row["status"] == "running" and row["lease_until"] > now and not _owner_exited(row):
                    raise TaskAlreadyRunning("This task is already running")
                db.execute("""
                    UPDATE task_runs SET status='running', phase='resuming',
                        run_id=?, attempt=attempt+1, owner=?, owner_host=?, owner_pid=?,
                        owner_started=?, lease_until=?, updated_at=?
                    WHERE task_id=?
                """, (run_id, owner, OWNER_HOST, owner_pid, owner_started, now + LEASE_SECONDS, now, task_id))
            else:
                db.execute("""
                    INSERT INTO task_runs (task_id, thread_id, tool_call_id, tool_name,
                        run_id, execution_plan, fingerprint, status, phase, attempt, created_at,
                        updated_at, owner, owner_host, owner_pid, owner_started, lease_until)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'running', 'starting', 1, ?, ?, ?, ?, ?, ?, ?)
                """, (task_id, thread_id, tool_call_id, tool_name, run_id, execution_plan, fingerprint, now, now, owner, OWNER_HOST, owner_pid, owner_started, now + LEASE_SECONDS))
        return TaskExecution(self, task_id, owner, tool_name)

    def list(self, thread_id, limit=100):
        with self.connect() as db:
            rows = db.execute("""
                SELECT task_id, tool_call_id, tool_name, run_id, execution_plan, status, phase, attempt,
                    checkpoint_step, workspace_graph_thread_id, graph_thread_id, created_at, updated_at, lease_until,
                    owner_host, owner_pid, owner_started
                FROM task_runs WHERE thread_id=? ORDER BY created_at DESC LIMIT ?
            """, (thread_id, limit)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            if item["status"] == "running" and (item["lease_until"] <= time.time() or _owner_exited(row)):
                item["status"] = "interrupted"
            for key in ("lease_until", "owner_host", "owner_pid", "owner_started"):
                item.pop(key)
            result.append(item)
        return result

    def list_events(self, thread_id, after=0):
        with self.connect() as db:
            rows = db.execute("""
                SELECT e.*, t.tool_call_id AS root_tool_call_id
                FROM execution_events e JOIN task_runs t ON t.task_id=e.task_id
                WHERE t.thread_id=? AND e.seq>? ORDER BY e.seq LIMIT 100
            """, (thread_id, after)).fetchall()
        return [{**dict(row), "payload": json.loads(row["payload"])} for row in rows]


@dataclass
class TaskExecution:
    journal: TaskJournal
    task_id: str
    owner: str
    tool_name: str
    replay: bool = False
    result: object = None

    def _update(self, statement, values):
        with self.journal.connect() as db:
            cursor = db.execute(statement, (*values, self.task_id, self.owner))
            if cursor.rowcount != 1:
                raise RuntimeError("Task lease is no longer owned")

    def phase(self, phase):
        self._update("UPDATE task_runs SET phase=?, updated_at=? WHERE task_id=? AND owner=?", (phase, time.time()))

    def record_event(self, event_id, kind, payload):
        with self.journal.connect() as db:
            cursor = db.execute("""
                INSERT INTO execution_events (task_id, attempt, event_id, kind, timestamp, payload)
                SELECT task_id, attempt, ?, ?, ?, ? FROM task_runs
                WHERE task_id=? AND owner=? AND status='running'
            """, (event_id, kind, time.time(), json.dumps(payload, ensure_ascii=False), self.task_id, self.owner))
            if cursor.rowcount != 1:
                raise RuntimeError("Task lease is no longer owned")

    def heartbeat(self):
        self._update("UPDATE task_runs SET lease_until=? WHERE task_id=? AND owner=?", (time.time() + LEASE_SECONDS,))

    @contextmanager
    def keep_alive(self):
        stopped = threading.Event()

        def pulse():
            while not stopped.wait(HEARTBEAT_SECONDS):
                try:
                    self.heartbeat()
                except RuntimeError:
                    # A later operation still checks lease ownership before committing.
                    return
                except sqlite3.Error:
                    # A transient database lock must not abandon the next renewal.
                    continue

        worker = threading.Thread(target=pulse, daemon=True)
        worker.start()
        try:
            yield
        finally:
            stopped.set()
            worker.join()

    def finish(self, status, result=None):
        result_type, payload = SERDE.dumps_typed(result) if status == "succeeded" else (None, None)
        self._update("""
            UPDATE task_runs SET status=?, phase=?, result_type=?, result=?,
                updated_at=?, owner=NULL, owner_host=NULL, owner_pid=NULL, owner_started=NULL, lease_until=NULL,
                checkpoint_type=CASE WHEN ?='succeeded' THEN NULL ELSE checkpoint_type END,
                checkpoint=CASE WHEN ?='succeeded' THEN NULL ELSE checkpoint END
            WHERE task_id=? AND owner=?
        """, (status, status, result_type, payload, time.time(), status, status))

    def save_checkpoint(self, data):
        kind, payload = SERDE.dumps_typed(data)
        self._update("""
            UPDATE task_runs SET checkpoint_type=?, checkpoint=?, checkpoint_step=checkpoint_step+1,
                phase='checkpoint_saved', updated_at=? WHERE task_id=? AND owner=?
        """, (kind, payload, time.time()))

    def load_checkpoint(self):
        with self.journal.connect() as db:
            row = db.execute("SELECT checkpoint_type, checkpoint FROM task_runs WHERE task_id=?", (self.task_id,)).fetchone()
        return SERDE.loads_typed((row["checkpoint_type"], row["checkpoint"])) if row and row["checkpoint_type"] else None

    def record_checkpoint_step(self):
        self._update(
            "UPDATE task_runs SET checkpoint_step=checkpoint_step+1, phase='checkpoint_saved', updated_at=? WHERE task_id=? AND owner=?",
            (time.time(),),
        )

    def bind_child_graph(self, prefix: str):
        """Use a stable, private LangGraph thread for a delegated child graph."""
        child_thread_id = f"{prefix}-{self.task_id}"
        if prefix == "workspace":
            self._update(
                "UPDATE task_runs SET workspace_graph_thread_id=?, graph_thread_id=? WHERE task_id=? AND owner=?",
                (child_thread_id, child_thread_id),
            )
        else:
            self._update(
                "UPDATE task_runs SET graph_thread_id=? WHERE task_id=? AND owner=?",
                (child_thread_id,),
            )
        return child_thread_id

    def bind_workspace_graph(self):
        """Use a stable, private LangGraph thread for this Workspace invocation."""
        return self.bind_child_graph("workspace")

    def save_workspace_snapshot(self, files, *, initial=False):
        """Store a file manifest and only content hashes that have not been stored."""
        manifest = []
        blobs = {}
        for path, data in sorted(files, key=lambda item: item[0]):
            digest = hashlib.sha256(data).hexdigest()
            manifest.append({"path": path, "digest": digest, "size": len(data)})
            blobs[digest] = data
        manifest_json = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
        snapshot_id = hashlib.sha256(manifest_json.encode()).hexdigest()
        with self.journal.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            owned = db.execute(
                "SELECT 1 FROM task_runs WHERE task_id=? AND owner=? AND status='running'",
                (self.task_id, self.owner),
            ).fetchone()
            if not owned:
                raise RuntimeError("Task lease is no longer owned")
            db.executemany(
                "INSERT OR IGNORE INTO workspace_snapshot_blobs VALUES (?, ?, ?)",
                [(self.task_id, digest, data) for digest, data in blobs.items()],
            )
            db.execute(
                "INSERT OR IGNORE INTO workspace_snapshots VALUES (?, ?, ?, ?)",
                (self.task_id, snapshot_id, manifest_json, time.time()),
            )
            if not initial:
                db.execute(
                    "UPDATE task_runs SET checkpoint_step=checkpoint_step+1, phase='checkpoint_saved', updated_at=? WHERE task_id=? AND owner=?",
                    (time.time(), self.task_id, self.owner),
                )
        return snapshot_id

    def load_workspace_snapshot(self, snapshot_id):
        with self.journal.connect() as db:
            row = db.execute(
                "SELECT manifest FROM workspace_snapshots WHERE task_id=? AND snapshot_id=?",
                (self.task_id, snapshot_id),
            ).fetchone()
            if not row:
                raise FileNotFoundError("Workspace file snapshot does not exist")
            if hashlib.sha256(row["manifest"].encode()).hexdigest() != snapshot_id:
                raise RuntimeError("Workspace snapshot manifest failed integrity check")
            files = []
            for item in json.loads(row["manifest"]):
                blob = db.execute(
                    "SELECT content FROM workspace_snapshot_blobs WHERE task_id=? AND digest=?",
                    (self.task_id, item["digest"]),
                ).fetchone()
                if not blob or len(blob["content"]) != item["size"] or hashlib.sha256(blob["content"]).hexdigest() != item["digest"]:
                    raise RuntimeError("Workspace snapshot file failed integrity check")
                files.append((item["path"], blob["content"]))
        return files


task_journal = TaskJournal()
active_task: ContextVar[TaskExecution | None] = ContextVar("ailab_active_task", default=None)


def get_active_task(tool_name):
    task = active_task.get()
    return task if task is not None and task.tool_name == tool_name else None

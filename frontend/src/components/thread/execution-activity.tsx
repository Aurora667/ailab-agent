"use client";

import { useEffect, useState } from "react";
import { Braces, ChevronRight, FilePenLine, FileText, Loader2, Search, Terminal, Wrench } from "lucide-react";
import type { TaskRun } from "./task-runs";

type EventPayload = {
  name?: string;
  parent_event_id?: string | null;
  args?: Record<string, string>;
  python?: string;
  source_path?: string;
  status?: "completed" | "error" | "interrupted";
  exit_code?: number | null;
  output?: string;
  truncated?: boolean;
};

type ExecutionEvent = {
  seq: number;
  task_id: string;
  attempt: number;
  event_id: string;
  root_tool_call_id: string;
  kind: "start" | "end";
  timestamp: number;
  payload: EventPayload;
};

type Span = EventPayload & {
  id: string;
  taskId: string;
  rootId: string;
  attempt: number;
  start: number;
  end?: number;
};

type Trace = { spans: Span[]; tasks: TaskRun[] };
const emptyTrace: Trace = { spans: [], tasks: [] };

export function useExecutionActivity(threadId: string | null) {
  const [data, setData] = useState<{ threadId: string; trace: Trace } | null>(null);

  useEffect(() => {
    if (!threadId) return;
    const controller = new AbortController();
    const spans = new Map<string, Span>();
    let cursor = 0;
    let timer: ReturnType<typeof setTimeout>;

    async function refresh() {
      let delay = 900;
      try {
        const query = new URLSearchParams({ threadId: threadId!, view: "execution-events", after: String(cursor) });
        const response = await fetch(`/api/workspace?${query}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) return;
        const page = await response.json() as { events: ExecutionEvent[]; tasks: TaskRun[] };
        for (const event of page.events) {
          cursor = Math.max(cursor, event.seq);
          if (event.kind === "start") {
            spans.set(event.event_id, { ...event.payload, id: event.event_id, taskId: event.task_id,
              rootId: event.root_tool_call_id, start: event.timestamp, attempt: event.attempt });
          } else {
            const span = spans.get(event.event_id);
            if (span) spans.set(event.event_id, { ...span, ...event.payload, end: event.timestamp });
          }
        }
        if (!controller.signal.aborted) setData({ threadId: threadId!, trace: { spans: [...spans.values()], tasks: page.tasks } });
        if (page.events.length === 100) delay = 0;
        else if (!page.tasks.some(task => task.status === "running")) delay = 1800;
      } catch {
        // Reuse the cursor when a request fails, including during backend restarts.
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, delay);
      }
    }

    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [threadId]);

  return data?.threadId === threadId ? data.trace : emptyTrace;
}

function DetailBlock({ title, content }: { title: string; content: string }) {
  return <section className="min-w-0 space-y-1">
    <div className="text-xs text-gray-500">{title}</div>
    <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-all rounded-md bg-gray-50 px-3 py-2 font-mono text-xs leading-5 text-gray-700">{content}</pre>
  </section>;
}

const toolLabels: Record<string, string> = {
  run_code: "代码",
  execute: "运行命令",
  read_file: "读取",
  read_text_file: "读取文本",
  write_file: "写入",
  edit_file: "修改",
  ls: "列出目录",
  glob: "查找文件",
  grep: "搜索内容",
};

const toolIcons = { run_code: Braces, execute: Terminal, read_file: FileText, read_text_file: FileText, write_file: FilePenLine, edit_file: FilePenLine, ls: FileText, glob: Search, grep: Search };

export function oneLine(value: string) {
  const text = value.replace(/\s+/g, " ").trim();
  return text.length > 240 ? `${text.slice(0, 240)}…` : text;
}

export function getExecutionPreview(span: Span) {
  const name = span.name ?? "tool";
  const args = span.args ?? {};
  const detail = name === "run_code" ? args.code : args.command ?? args.file_path ?? args.path ?? args.query ?? args.question ?? args.task ?? args.pattern;
  const title = toolLabels[name] ?? `工具调用 · ${name}`;
  return { title, detail: oneLine(detail ?? "") };
}

function SpanRow({ span, children, tasks, ptcNumber }: { span: Span; children: Map<string, Span[]>; tasks: Map<string, TaskRun>; ptcNumber?: number }) {
  const [childrenOpen, setChildrenOpen] = useState(true);
  const [detailOpen, setDetailOpen] = useState(false);
  const task = tasks.get(span.taskId);
  const stale = task && (task.attempt > span.attempt || task.status !== "running");
  const status = span.status ?? (task?.status === "waiting_approval" && task.attempt === span.attempt ? "waiting" : stale ? "interrupted" : "running");
  const name = span.name ?? "tool";
  const isPtc = name === "run_code";
  const Icon = status === "running" ? Loader2 : toolIcons[name as keyof typeof toolIcons] ?? Wrench;
  const args = span.args ?? {};
  const { title, detail: preview } = getExecutionPreview(span);
  const nested = children.get(span.id) ?? [];
  const hasChildren = isPtc || nested.length > 0;
  const hasDetails = Object.keys(args).length > 0 || span.python !== undefined || !!span.output;
  const failed = status === "error" || (span.exit_code != null && span.exit_code !== 0);
  const statusText = span.exit_code != null ? `退出码 ${span.exit_code}` : status === "completed" ? "" : status === "error" ? "执行失败" : status === "running" ? "运行中" : status === "waiting" ? "等待审批" : "已中断";
  const attemptText = span.attempt > 1 || (task?.attempt ?? 1) > 1 ? `第 ${span.attempt} 次` : "";
  const heading = <>
    <Icon className={`size-3.5 shrink-0 text-gray-400 ${status === "running" ? "animate-spin" : ""}`} aria-hidden="true" />
    <span className="min-w-0 shrink-0 text-gray-500">{title}</span>
    {isPtc && <span className="shrink-0 text-gray-400">· PTC {ptcNumber ?? 1}</span>}
    {preview && <span className="min-w-0 flex-1 truncate text-left text-gray-500" title={preview}>· {preview}</span>}
    {hasChildren && <ChevronRight className={`size-3 shrink-0 text-gray-400 transition-transform ${childrenOpen ? "rotate-90" : ""}`} aria-hidden="true" />}
  </>;

  return <div className="min-w-0">
    <div className="flex h-7 min-w-0 items-center gap-2 rounded-sm text-[13px] text-gray-500 hover:bg-gray-50/70">
      {hasChildren || hasDetails ? <button type="button" className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden text-left" aria-expanded={hasChildren ? childrenOpen : detailOpen} onClick={() => hasChildren ? setChildrenOpen(!childrenOpen) : setDetailOpen(!detailOpen)}>{heading}</button> : <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden">{heading}</div>}
      {attemptText && <span className="shrink-0 text-xs text-gray-400">{attemptText}</span>}
      {statusText && <span className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-1.5 text-[11px] ${failed ? "bg-gray-100 text-gray-600" : "text-gray-400"}`}>
        {failed && <span className="size-1.5 rounded-full bg-red-400" />}{statusText}
      </span>}
      {span.end !== undefined && <span className="shrink-0 text-[11px] tabular-nums text-gray-400">{Math.max(0, span.end - span.start).toFixed(1)}s</span>}
      {hasChildren && hasDetails && <button type="button" aria-expanded={detailOpen} onClick={() => setDetailOpen(!detailOpen)} className="shrink-0 rounded px-1 text-xs text-gray-400 hover:text-gray-700" title="查看代码及输出">{detailOpen ? "收起详情" : "详情"}</button>}
    </div>
    {detailOpen && <div className="my-1 ml-5 min-w-0 space-y-2 border-l border-gray-200 py-1 pl-3">
      {args.code !== undefined && <DetailBlock title="PTC JavaScript" content={args.code} />}
      {args.command !== undefined && <DetailBlock title="完整命令" content={args.command} />}
      {span.python !== undefined && <DetailBlock title={`实际执行的 Python · ${span.source_path ?? ""}`} content={span.python} />}
      {args.content !== undefined && <DetailBlock title="写入内容" content={args.content} />}
      {args.new_string !== undefined && <DetailBlock title="代码修改" content={`修改前\n${args.old_string ?? ""}\n\n修改后\n${args.new_string}`} />}
      {Object.entries(args).filter(([key]) => !["code", "command", "content", "old_string", "new_string"].includes(key)).map(([key, value]) => <DetailBlock key={key} title={key} content={value} />)}
      {span.output && <DetailBlock title={`${failed ? "错误日志" : "运行输出"}${span.truncated ? "（已截断）" : ""}`} content={span.output} />}
    </div>}
    {childrenOpen && nested.length > 0 && <div className="ml-1.5 min-w-0 border-l border-gray-200 pl-3">
      {nested.map(child => <SpanRow key={child.id} span={child} children={children} tasks={tasks} />)}
    </div>}
  </div>;
}

export function ExecutionActivity({ trace, toolCallId }: { trace: Trace; toolCallId: string }) {
  const spans = trace.spans.filter(span => span.rootId === toolCallId);
  if (!spans.length) return null;
  const ids = new Set(spans.map(span => span.id));
  const children = new Map<string, Span[]>();
  const roots: Span[] = [];
  for (const span of spans) {
    if (span.parent_event_id && ids.has(span.parent_event_id)) {
      const list = children.get(span.parent_event_id) ?? [];
      list.push(span);
      children.set(span.parent_event_id, list);
    } else roots.push(span);
  }
  const tasks = new Map(trace.tasks.map(task => [task.task_id, task]));
  let ptcNumber = 0;
  return <div className="ml-1.5 min-w-0 border-l border-gray-200 pl-3">
      {roots.map(span => <SpanRow key={span.id} span={span} children={children} tasks={tasks} ptcNumber={span.name === "run_code" ? ++ptcNumber : undefined} />)}
    </div>;
}

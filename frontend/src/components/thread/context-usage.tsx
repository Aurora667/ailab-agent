"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { Message } from "@langchain/langgraph-sdk";
import { X } from "lucide-react";

const DEFAULT_CAPACITY = 500_000;

const CATEGORIES = [
  { key: "system", label: "系统提示词", color: "#6478d8" },
  { key: "tools", label: "工具及子智能体", color: "#14a38b" },
  { key: "messages", label: "对话消息", color: "#e6a23a" },
  { key: "mcp", label: "连接器及 MCP", color: "#936bc9" },
  { key: "skills", label: "技能", color: "#d86f9e" },
] as const;

type Category = (typeof CATEGORIES)[number]["key"];

interface ContextUsage {
  capacity: number;
  input_tokens: number;
  categories: Record<Category, number> | null;
  measured: boolean;
}

function isTokenCount(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function readContextUsage(messages: Message[]): ContextUsage | null {
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index];
    if (message.type !== "ai") continue;

    const raw = message.response_metadata?.ailab_context_usage;
    if (raw && typeof raw === "object") {
      const value = raw as Partial<ContextUsage>;
      const categories = value.categories;
      if (
        isTokenCount(value.capacity) && value.capacity > 0 &&
        isTokenCount(value.input_tokens) && categories &&
        CATEGORIES.every(({ key }) => isTokenCount(categories[key]))
      ) {
        return {
          capacity: value.capacity,
          input_tokens: value.input_tokens,
          categories,
          measured: value.measured === true,
        };
      }
    }

    // Existing conversations may have provider usage without a category snapshot.
    const inputTokens = message.usage_metadata?.input_tokens;
    if (isTokenCount(inputTokens) && inputTokens > 0) {
      return {
        capacity: DEFAULT_CAPACITY,
        input_tokens: inputTokens,
        categories: null,
        measured: true,
      };
    }
  }
  return null;
}

function formatTokens(tokens: number) {
  return tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}K` : tokens.toLocaleString();
}

function formatPercent(value: number) {
  if (value > 0 && value < 0.1) return "<0.1%";
  return `${value.toFixed(1)}%`;
}

export function ContextUsageIndicator({ messages }: { messages: Message[] }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const [position, setPosition] = useState({ left: 0, bottom: 0, maxHeight: 0, width: 330 });
  const usage = readContextUsage(messages);
  const capacity = usage?.capacity ?? DEFAULT_CAPACITY;
  const used = usage?.input_tokens ?? 0;
  const percentage = used / capacity * 100;

  useEffect(() => {
    if (!open) return;
    function handlePointer(event: PointerEvent) {
      const target = event.target as Node;
      if (!rootRef.current?.contains(target) && !panelRef.current?.contains(target)) setOpen(false);
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", handlePointer);
    document.addEventListener("keydown", handleKey);
    window.addEventListener("resize", updatePosition);
    return () => {
      document.removeEventListener("pointerdown", handlePointer);
      document.removeEventListener("keydown", handleKey);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open]);

  function updatePosition() {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const width = Math.min(330, window.innerWidth - 24);
    const maxHeight = Math.min(400, window.innerHeight - 24);
    const bottom = Math.max(12, Math.min(window.innerHeight - rect.top + 10, window.innerHeight - maxHeight - 12));
    setPosition({ left: Math.max(12, Math.min(rect.right - width, window.innerWidth - width - 12)), bottom, maxHeight, width });
  }

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        ref={triggerRef}
        type="button"
        aria-label="上下文用量"
        aria-expanded={open}
        aria-haspopup="dialog"
        title="查看上下文用量"
        onClick={() => { updatePosition(); setOpen((previous) => !previous); }}
        className="flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-gray-600 transition-colors hover:bg-gray-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-gray-400"
      >
        <span
          aria-hidden="true"
          className="grid size-4 place-items-center rounded-full"
          style={{ background: `conic-gradient(${percentage >= 90 ? "#dc6b63" : "#6478d8"} ${Math.min(percentage, 100)}%, #e5e7eb 0)` }}
        >
          <span className="size-2.5 rounded-full bg-white" />
        </span>
        <span className="tabular-nums">{usage ? formatPercent(percentage) : "500K"}</span>
      </button>
      {open && createPortal(
        <section
          ref={panelRef}
          role="dialog"
          aria-label="上下文用量详情"
          style={position}
          className="fixed z-[100] overflow-y-auto rounded-xl border border-gray-200 bg-white p-4 text-gray-900 shadow-xl"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold">上下文用量</h3>
            <button type="button" aria-label="关闭上下文用量" onClick={() => { setOpen(false); triggerRef.current?.focus(); }} className="rounded-md p-1 text-gray-500 hover:bg-gray-100">
              <X className="size-4" />
            </button>
          </div>
          <div className="mt-3 flex items-baseline justify-between gap-3">
            <strong className="text-2xl font-semibold tracking-tight tabular-nums">
              {usage ? formatPercent(percentage) : "—"}
            </strong>
            <span className="text-xs text-gray-500 tabular-nums">
              {usage ? `${formatTokens(used)} / ` : "容量 "}{formatTokens(capacity)}
            </span>
          </div>
          <div className="mt-3 flex h-2.5 w-full overflow-hidden rounded-full bg-gray-100" aria-hidden="true">
            {usage?.categories ? CATEGORIES.map(({ key, color }) => (
              <span key={key} style={{ backgroundColor: color, width: `${usage.categories![key] / Math.max(capacity, used) * 100}%` }} className="shrink-0" />
            )) : usage && <span className="bg-gray-400" style={{ width: `${Math.min(percentage, 100)}%` }} />}
          </div>
          <div className="mt-4 space-y-3">
            {CATEGORIES.map(({ key, label, color }) => {
              const tokens = usage?.categories?.[key];
              return (
                <div key={key} className="grid grid-cols-[12px_1fr_auto_auto] items-center gap-2 text-xs">
                  <span className="size-2.5 rounded-full" style={{ backgroundColor: color }} />
                  <span className="font-medium">{label}</span>
                  <span className="text-gray-500 tabular-nums">{tokens === undefined ? "—" : formatTokens(tokens)}</span>
                  <span className="w-11 text-right text-gray-500 tabular-nums">{tokens === undefined ? "—" : formatPercent(tokens / capacity * 100)}</span>
                </div>
              );
            })}
          </div>
          <p className="mt-4 border-t border-gray-100 pt-3 text-[11px] leading-relaxed text-gray-500">
            {!usage ? "首次模型调用完成后显示用量。" : !usage.categories ? "该历史会话只保存了总用量，下一次模型调用将生成分类统计。" : usage.measured ? "最近一次主 Agent 模型请求 · 总量来自模型，分类为估算。" : "最近一次主 Agent 模型请求 · Token 用量为估算。"}
          </p>
        </section>,
        document.body,
      )}
    </div>
  );
}

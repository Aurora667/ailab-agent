"use client";

import { useState } from "react";
import type { Message } from "@langchain/langgraph-sdk";
import { toast } from "sonner";
import { useStreamContext } from "@/providers/Stream";
import { durableRunOptions } from "@/lib/durable-run-options";

type TaskStatus = "running" | "waiting_approval" | "succeeded" | "failed" | "interrupted";

export interface TaskRun {
  task_id: string;
  tool_call_id: string;
  tool_name: string;
  status: TaskStatus;
  phase: string;
  attempt: number;
  checkpoint_step: number;
  execution_plan: "docker" | "local_runtime" | null;
}

export function useTaskRecovery(threadId: string | null) {
  const stream = useStreamContext();
  const [resuming, setResuming] = useState<string | null>(null);

  async function resumeTask(record: TaskRun) {
    if (!threadId || stream.isLoading || stream.interrupt || resuming) return;
    setResuming(record.task_id);
    try {
      const runs = await stream.client.runs.list(threadId, { limit: 5 });
      if (runs.some((run) => run.status === "pending" || run.status === "running")) {
        toast.error("当前会话仍有任务执行中");
        return;
      }
      const history = await stream.client.threads.getHistory<{ messages: Message[] }>(threadId, { limit: 100 });
      const checkpoint = history.find((state) => {
        if (!state.next.includes("tools")) return false;
        const message = state.values.messages?.at(-1);
        return message?.type === "ai" && message.tool_calls?.length === 1 && message.tool_calls[0].id === record.tool_call_id;
      })?.checkpoint;
      if (!checkpoint) {
        toast.error("未找到该任务可独立恢复的图执行断点");
        return;
      }
      await stream.submit(undefined, {
        checkpoint,
        streamMode: ["values", "messages-tuple", "updates"],
        streamSubgraphs: false,
        ...durableRunOptions,
        ...(record.execution_plan ? { config: { configurable: { workspace_execution_plan: record.execution_plan } } } : {}),
      });
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "任务恢复失败");
    } finally {
      setResuming(null);
    }
  }

  return { resumeTask, resuming, disabled: stream.isLoading || !!stream.interrupt || !!resuming };
}

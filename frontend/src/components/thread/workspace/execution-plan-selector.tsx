"use client";

import { ShieldCheck, Monitor } from "lucide-react";

export type WorkspaceExecutionPlan =
  | "docker"
  | "local_runtime";

interface ExecutionPlanSelectorProps {
  value: WorkspaceExecutionPlan;
  onChange: (value: WorkspaceExecutionPlan) => void;
  disabled?: boolean;
}

export function ExecutionPlanSelector({
  value,
  onChange,
  disabled = false,
}: ExecutionPlanSelectorProps) {
  return (
    <div className="flex items-center gap-1.5 rounded-lg border px-2 py-1.5 text-xs">
      {value === "docker" ? (
        <ShieldCheck className="h-4 w-4 text-muted-foreground" />
      ) : (
        <Monitor className="h-4 w-4 text-muted-foreground" />
      )}

      <select
        aria-label="Workspace 执行环境"
        value={value}
        disabled={disabled}
        onChange={(event) => {
          const selected = event.target.value;

          if (
            selected === "docker" ||
            selected === "local_runtime"
          ) {
            onChange(selected);
          }
        }}
        className="cursor-pointer bg-transparent text-xs outline-none disabled:cursor-not-allowed disabled:opacity-50"
        title={
          value === "docker"
            ? "在 Docker 隔离容器中执行"
            : "在后端宿主机的独立 Python Runtime 中执行，仅限可信本机任务"
        }
      >
        <option value="docker">
          Docker Sandbox
        </option>

        <option value="local_runtime">
          Local Runtime
        </option>
      </select>
    </div>
  );
}
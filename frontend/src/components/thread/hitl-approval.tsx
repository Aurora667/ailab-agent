
"use client";

import { useRef, useState } from "react";
import {
  ShieldCheck,
  CornerDownLeft,
  LoaderCircle,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useStreamContext } from "@/providers/Stream";
import { durableRunOptions } from "@/lib/durable-run-options";


// ==========================================================
// HITL 类型定义
// ==========================================================

type Decision = "approve" | "reject";

interface TrainingAction {
  name: string;
  args: Record<string, unknown>;
  description?: string;
}

interface TrainingReviewConfig {
  action_name: string;
  allowed_decisions: string[];
}

interface TrainingInterrupt {
  id?: string;
  value: {
    action_requests: TrainingAction[];
    review_configs: TrainingReviewConfig[];
  };
}


// ==========================================================
// 判断对象是否合法
// ==========================================================

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value)
  );
}


// ==========================================================
// 判断是否为训练审批
// ==========================================================

function isTrainingInterrupt(
  item: unknown,
): item is TrainingInterrupt {

  if (!isRecord(item)) {
    return false;
  }

  if (
    item.id !== undefined &&
    typeof item.id !== "string"
  ) {
    return false;
  }

  const value = item.value;

  if (!isRecord(value)) {
    return false;
  }

  const actions = value.action_requests;
  const configs = value.review_configs;

  if (
    !Array.isArray(actions) ||
    actions.length === 0 ||
    !Array.isArray(configs) ||
    configs.length === 0
  ) {
    return false;
  }

  const validConfigs = configs.every(
    (config: unknown) =>
      isRecord(config) &&
      typeof config.action_name === "string" &&
      Array.isArray(config.allowed_decisions) &&
      config.allowed_decisions.every(
        (decision: unknown) =>
          typeof decision === "string",
      ),
  );

  if (!validConfigs) {
    return false;
  }

  return actions.every((action: unknown) => {

    if (
      !isRecord(action) ||
      action.name !== "train_model" ||
      !isRecord(action.args)
    ) {
      return false;
    }

    if (
      action.description !== undefined &&
      typeof action.description !== "string"
    ) {
      return false;
    }

    return configs.some((config: unknown) => {

      if (!isRecord(config)) {
        return false;
      }

      const allowed = config.allowed_decisions;

      return (
        config.action_name === action.name &&
        Array.isArray(allowed) &&
        allowed.includes("approve") &&
        allowed.includes("reject")
      );
    });
  });
}


// ==========================================================
// 获取当前待审批的训练任务
// ==========================================================

export function getTrainingApprovals(
  interrupt: unknown,
): TrainingInterrupt[] | null {

  const interrupts: unknown[] =
    Array.isArray(interrupt)
      ? interrupt
      : [interrupt];

  if (
    interrupts.length === 0 ||
    !interrupts.every(isTrainingInterrupt)
  ) {
    return null;
  }

  if (
    interrupts.length > 1 &&
    interrupts.some((item) => !item.id)
  ) {
    return null;
  }

  return interrupts;
}


export function HITLApproval() {
  const stream = useStreamContext();

  const [decision, setDecision] =
    useState<Decision | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const submittingRef = useRef(false);

  const interrupts = getTrainingApprovals(
    stream.interrupt
  );

  if (!interrupts) {
    return null;
  }

  const actions = interrupts.flatMap(
    (item) => item.value.action_requests
  );

  const disabled = submitting || stream.isLoading;


  const handleConfirm = async () => {
    if (
      !decision ||
      disabled ||
      submittingRef.current
    ) {
      return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    setError("");

    const buildResponse = (count: number) => ({
      decisions: Array.from(
        { length: count },
        () =>
          decision === "approve"
            ? { type: "approve" as const }
            : {
                type: "reject" as const,
                message:
                  "用户拒绝本次训练。停止相关训练任务，" +
                  "不要自动重试或重新申请审批。"
              }
      )
    });

    const resume =
      interrupts.length === 1
        ? buildResponse(
            interrupts[0].value.action_requests.length
          )
        : Object.fromEntries(
            interrupts.map((item) => [
              item.id!,
              buildResponse(
                item.value.action_requests.length
              )
            ])
          );

    try {
      await stream.submit(undefined, {
        command: {
          resume
        },
        streamMode: [
          "values",
          "messages-tuple",
          "updates"
        ],
        streamSubgraphs: false,
        ...durableRunOptions,
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "提交审批失败，请重试。"
      );
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };


  return (
    <section
      aria-label="训练任务审批"
      className="w-full rounded-2xl border bg-white p-4 shadow-sm"
    >
      {/* 审批标题 */}

      <div className="mb-4 flex items-start gap-3">
        <ShieldCheck className="mt-0.5 size-5 shrink-0 text-gray-600" />

        <div>
          <div className="text-sm font-semibold">
            是否允许执行以下建模任务？
          </div>

          <div className="mt-1 text-xs text-gray-500">
            Agent 已暂停，等待你的确认后继续。
          </div>
        </div>
      </div>

      {/* 待审批工具参数 */}

      <div className="max-h-64 space-y-3 overflow-y-auto">
        {actions.map((action, index) => {
          const args = action.args;

          return (
            <div
              key={index}
              className="rounded-lg bg-gray-50 p-3 text-sm"
            >
              <div className="mb-2 font-medium">
                {index + 1}. 模拟模型训练
              </div>

              <div className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">

                <span className="text-gray-500">
                  模型
                </span>
                <span className="text-right">
                  {String(args.model_name ?? "未指定")}
                </span>

                <span className="text-gray-500">
                  任务类型
                </span>
                <span className="text-right">
                  {String(args.task_type ?? "未指定")}
                </span>

                <span className="text-gray-500">
                  数据集
                </span>
                <span className="break-all text-right">
                  {String(
                    args.dataset_name ??
                    "按任务类型选择 Demo"
                  )}
                </span>

                <span className="text-gray-500">
                  执行模式
                </span>
                <span className="text-right">
                  Mock
                </span>

              </div>

              <div className="mt-3 border-t pt-2">
                <div className="mb-1 text-xs text-gray-500">
                  本次传入的参数
                </div>

                <pre className="whitespace-pre-wrap break-all text-xs leading-relaxed">
                  {JSON.stringify(
                    args.parameters ?? {},
                    null,
                    2
                  )}
                </pre>

                <div className="mt-2 text-xs text-gray-500">
                  未指定的参数由后端补充默认值。
                </div>
              </div>

              <details className="mt-3 border-t pt-2">
                <summary className="cursor-pointer text-xs text-gray-500">
                  查看完整工具调用
                </summary>

                <pre className="mt-2 whitespace-pre-wrap break-all text-xs">
                  {JSON.stringify(action, null, 2)}
                </pre>
              </details>
            </div>
          );
        })}
      </div>

      {/* 审批选项 */}

      <fieldset
        disabled={disabled}
        className="mt-4 space-y-1"
      >
        {(["approve", "reject"] as const).map((value) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={decision === value}
            onClick={() => setDecision(value)}
            className={cn(
              "flex w-full items-center gap-3",
              "rounded-lg px-3 py-2.5 text-left text-sm",
              "transition-colors",
              decision === value
                ? "bg-gray-100 ring-1 ring-gray-300"
                : "hover:bg-gray-50"
            )}
          >
            <span className="text-gray-400">
              {value === "approve" ? "1." : "2."}
            </span>

            <span>
              {value === "approve"
                ? "Yes，允许本次执行"
                : "No，拒绝执行"}
              {actions.length > 1
                ? `（全部 ${actions.length} 项）`
                : ""}
            </span>
          </button>
        ))}
      </fieldset>

      {error && (
        <div className="mt-2 text-xs text-red-600">
          {error}
        </div>
      )}

      {/* 底部确认按钮 */}

      <div className="mt-4 flex items-center justify-between">
        <span className="text-xs text-gray-400">
          仅适用于本次审批
        </span>

        <Button
          type="button"
          size="sm"
          disabled={!decision || disabled}
          onClick={handleConfirm}
          className="gap-2"
        >
          {submitting ? (
            <LoaderCircle className="size-4 animate-spin" />
          ) : (
            <>
              确认
              <CornerDownLeft className="size-3.5" />
            </>
          )}
        </Button>
      </div>
    </section>
  );
}

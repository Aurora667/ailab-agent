import type {
  Checkpoint,
  Message,
} from "@langchain/langgraph-sdk";

import {
  ChevronRight,
  Loader2,
  Check,
  AlertCircle,
  Clock3,
} from "lucide-react";

import { HumanMessage } from "./messages/human";
import { AssistantMessage } from "./messages/ai";


// ============================================================
// 1. 类型定义
// ============================================================

type ToolActivityItem = {
  id: string;
  name: string;
  args: Record<string, unknown>;
  state: "pending" | "returned" | "error";
};

type ConversationTurn = {
  key: string;
  human?: Message;
  replies: Message[];
};


// ============================================================
// 2. 将 Messages State 划分成不同对话轮次
// ============================================================

function groupTurns(
  messages: Message[]
): ConversationTurn[] {
  const turns: ConversationTurn[] = [];

  messages.forEach((message, index) => {
    if (message.type === "human") {

      // 每条 HumanMessage 开启一个新的对话轮次
      turns.push({
        key: message.id || `human-${index}`,
        human: message,
        replies: [],
      });

    } else {

      if (turns.length === 0) {
        turns.push({
          key: "initial",
          replies: [],
        });
      }

      turns[turns.length - 1].replies.push(message);
    }
  });

  return turns;
}


// ============================================================
// 3. 从 Messages 中提取工具调用状态
// ============================================================

function getToolActivities(
  messages: Message[]
): ToolActivityItem[] {

  const activities = new Map<string, ToolActivityItem>();

  messages.forEach((message, messageIndex) => {

    // AIMessage：模型发起工具调用
    if (
      message.type === "ai" &&
      "tool_calls" in message &&
      Array.isArray(message.tool_calls)
    ) {

      message.tool_calls.forEach((call, callIndex) => {

        if (!call.name) return;

        const id =
          call.id ||
          `${message.id || messageIndex}-${callIndex}`;

        activities.set(id, {
          id,
          name: call.name,
          args: call.args ?? {},
          state: "pending",
        });
      });
    }


    // ToolMessage：工具结果已经返回
    if (
      message.type === "tool" &&
      "tool_call_id" in message
    ) {

      const callId = message.tool_call_id;

      if (typeof callId !== "string") return;

      const activity = activities.get(callId);

      if (activity) {

        const failed =
          "status" in message &&
          message.status === "error";

        activity.state = failed
          ? "error"
          : "returned";
      }
    }
  });

  return Array.from(activities.values());
}


// ============================================================
// 4. 将工具名称转换成用户友好的描述
// ============================================================

function getActivityText(
  activity: ToolActivityItem
): string {

  const city =
    typeof activity.args.city === "string"
      ? activity.args.city.slice(0, 32)
      : "";

  switch (activity.name) {

    case "get_weather":
      return city
        ? `查询${city}的天气`
        : "查询天气";

    case "recommend_transport":
      return "推荐出行方式";

    case "estimate_travel_cost":
      return "估算出行费用";

    case "write_todos":
      return "更新任务计划";

    case "read_file":
      return "读取文件";

    case "write_file":
      return "写入文件";

    case "edit_file":
      return "编辑文件";

    case "ls":
      return "查看文件目录";

    case "glob":
      return "查找文件";

    case "grep":
      return "搜索文件内容";

    case "task":
      return "委派子任务";

    case "execute":
      return "执行命令";

    default:
      return `调用 ${activity.name}`;
  }
}


// ============================================================
// 5. 灰色动态状态组件
// ============================================================

function ToolActivity({
  messages,
  active,
  interrupted,
  failed,
}: {
  messages: Message[];
  active: boolean;
  interrupted: boolean;
  failed: boolean;
}) {

  const activities = getToolActivities(messages);

  const pending = activities.filter(
    (item) => item.state === "pending"
  );

  const returned = activities.filter(
    (item) => item.state !== "pending"
  ).length;

  const errors = activities.filter(
    (item) => item.state === "error"
  ).length;


  // 普通对话结束后，不保留空的工具调用状态
  if (!active && activities.length === 0) {
    return null;
  }


  // 根据真实的工具状态生成提示文字
  let statusText = "";

  if (!active && interrupted) {

    statusText = "等待人工确认…";

  } else if (active && pending.length > 0) {

    if (pending.length === 1) {

      statusText =
        `正在${getActivityText(pending[0])}…`;

    } else {

      statusText =
        `正在处理 ${pending.length} 项工具调用…`;
    }

  } else if (active && activities.length > 0) {

    statusText =
      `已返回 ${returned} 次工具结果，正在继续处理…`;

  } else if (active) {

    statusText = "正在处理…";

  } else if (pending.length > 0) {

    statusText =
      `已发起 ${activities.length} 次工具调用` +
      ` · ${pending.length} 次未返回`;

  } else {

    statusText =
      `已调用 ${activities.length} 次工具`;

    if (errors > 0) {
      statusText += ` · ${errors} 次报错`;
    }
  }

  if (!active && failed) {
    statusText += " · 本轮执行异常";
  }


  // 灰色状态文字
  const statusLabel = (
    <span
      role="status"
      aria-live="polite"
      className="inline-flex min-w-0 items-center gap-1.5"
    >
      {active && (
        <Loader2
          className="size-3.5 shrink-0 animate-spin"
          aria-hidden="true"
        />
      )}

      <span>{statusText}</span>
    </span>
  );


  // Agent 刚开始运行，还没有工具调用时
  if (activities.length === 0) {

    return (
      <div className="mb-1 text-[13px] leading-5 text-gray-500">
        {statusLabel}
      </div>
    );
  }


  // 有工具调用时，支持点击展开
  return (
    <details className="group/activity mb-2 w-full text-[13px] leading-5 text-gray-500">

      <summary
        className="
          flex w-fit cursor-pointer list-none
          items-center gap-1 rounded-sm py-0.5
          transition-colors
          hover:text-gray-700
          [&::-webkit-details-marker]:hidden
        "
      >

        {statusLabel}

        <ChevronRight
          className="
            size-3.5 shrink-0
            transition-transform duration-150
            group-open/activity:rotate-90
          "
        />

      </summary>


      {/* 展开的工具调用时间线 */}
      <div className="mt-2 space-y-3 border-l border-gray-200 pb-2 pl-3">

        {activities.map((activity) => (

          <div
            key={activity.id}
            className="flex min-w-0 items-center gap-2"
          >

            {activity.state === "returned" ? (

              <Check className="size-3.5 shrink-0" />

            ) : activity.state === "error" ? (

              <AlertCircle className="size-3.5 shrink-0 text-red-500" />

            ) : active ? (

              <Loader2 className="size-3.5 shrink-0 animate-spin" />

            ) : (

              <Clock3 className="size-3.5 shrink-0" />

            )}

            <span className="min-w-0 flex-1 break-words">
              {getActivityText(activity)}
            </span>

            <span className="shrink-0 text-xs text-gray-400">

              {activity.state === "returned"
                ? "已返回"
                : activity.state === "error"
                  ? "报错"
                  : active
                    ? "等待结果"
                    : "未返回"}

            </span>

          </div>

        ))}

      </div>

    </details>
  );
}


// ============================================================
// 6. 渲染完整的对话轮次
// ============================================================

export function ConversationTurns({
  messages,
  isLoading,
  interrupted,
  hasError,
  handleRegenerate,
}: {
  messages: Message[];
  isLoading: boolean;
  interrupted: boolean;
  hasError: boolean;

  handleRegenerate: (
    parentCheckpoint: Checkpoint | null | undefined
  ) => void;
}) {

  const turns = groupTurns(messages);

  if (turns.length === 0 && isLoading) {
    return (
      <ToolActivity
        messages={[]}
        active={true}
        interrupted={false}
        failed={false}
      />
    );
  }

  return (
    <>

      {turns.map((turn, index) => {

        const isLatestTurn =
          index === turns.length - 1;

        return (

          <div
            key={turn.key}
            className="flex w-full flex-col gap-4"
          >

            {/* 用户消息 */}
            {turn.human?.type === "human" && (

              <HumanMessage
                message={turn.human}
                isLoading={isLoading}
              />

            )}


            {/* Agent 回复区域 */}
            <div className="flex w-full flex-col">

              {/* 灰色工具动态状态 */}
              <ToolActivity
                messages={turn.replies}
                active={isLatestTurn && isLoading}
                interrupted={isLatestTurn && interrupted}
                failed={isLatestTurn && hasError}
              />


              {/* 正常 AI 回复 */}
              {turn.replies.map((message, messageIndex) => (

                <AssistantMessage
                  key={
                    message.id ||
                    `${message.type}-${messageIndex}`
                  }
                  message={message}
                  isLoading={isLoading}
                  handleRegenerate={handleRegenerate}
                  compactTools={true}
                />

              ))}

            </div>

          </div>
        );
      })}

    </>
  );
}
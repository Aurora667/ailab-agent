import { useMemo } from "react";

import {
  extractWorkspaceArtifacts,
} from "@/lib/workspace-artifacts";

import {
  WorkspaceFileCard,
} from "../workspace/workspace-file-card";

import {
  extractCitationMap,
} from "../citations/citation-parser";
import { parsePartialJson } from "@langchain/core/output_parsers";
import { useStreamContext } from "@/providers/Stream";
import { AIMessage, Checkpoint, Message } from "@langchain/langgraph-sdk";
import { useStream } from "@langchain/langgraph-sdk/react";
import { getContentString } from "../utils";
import { BranchSwitcher, CommandBar } from "./shared";
import { StreamingMarkdown } from "../streaming-markdown";
import { LoadExternalComponent } from "@langchain/langgraph-sdk/react-ui";
import { cn } from "@/lib/utils";
import { ToolCalls, ToolResult } from "./tool-calls";
import { MessageContentComplex } from "@langchain/core/messages";
import { Fragment } from "react/jsx-runtime";
import { isAgentInboxInterruptSchema } from "@/lib/agent-inbox-interrupt";
import { ThreadView } from "../agent-inbox";
import { useQueryState, parseAsBoolean } from "nuqs";
import { GenericInterruptView } from "./generic-interrupt";
import { useArtifact } from "../artifact";
import { getTrainingApprovals } from "../hitl-approval";
function CustomComponent({
  message,
  thread,
}: {
  message: Message;
  thread: ReturnType<typeof useStreamContext>;
}) {
  const artifact = useArtifact();
  const { values } = useStreamContext();
  const customComponents = values.ui?.filter(
    (ui) => ui.metadata?.message_id === message.id,
  );

  if (!customComponents?.length) return null;
  return (
    <Fragment key={message.id}>
      {customComponents.map((customComponent) => (
        <LoadExternalComponent
          key={customComponent.id}
          stream={thread as unknown as ReturnType<typeof useStream>}
          message={customComponent}
          meta={{ ui: customComponent, artifact }}
        />
      ))}
    </Fragment>
  );
}

function parseAnthropicStreamedToolCalls(
  content: MessageContentComplex[],
): AIMessage["tool_calls"] {
  const toolCallContents = content.filter((c) => c.type === "tool_use" && c.id);

  return toolCallContents.map((tc) => {
    const toolCall = tc as Record<string, any>;
    let json: Record<string, any> = {};
    if (toolCall?.input) {
      try {
        json = parsePartialJson(toolCall.input) ?? {};
      } catch {
        // Pass
      }
    }
    return {
      name: toolCall.name ?? "",
      id: toolCall.id ?? "",
      args: json,
      type: "tool_call",
    };
  });
}

interface InterruptProps {
  interrupt?: unknown;
  isLastMessage: boolean;
  hasNoAIOrToolMessages: boolean;
}

function Interrupt({
  interrupt,
  isLastMessage,
  hasNoAIOrToolMessages,
}: InterruptProps) {

  // 训练审批由底部 HITL 面板负责展示
  if (getTrainingApprovals(interrupt)) {
    return null;
  }

  const fallbackValue = Array.isArray(interrupt)
    ? (interrupt as Record<string, any>[])
    : (((interrupt as { value?: unknown } | undefined)?.value ??
        interrupt) as Record<string, any>);

  return (
    <>
      {isAgentInboxInterruptSchema(interrupt) &&
        (isLastMessage || hasNoAIOrToolMessages) && (
          <ThreadView interrupt={interrupt} />
        )}

      {interrupt &&
      !isAgentInboxInterruptSchema(interrupt) &&
      (isLastMessage || hasNoAIOrToolMessages) ? (
        <GenericInterruptView interrupt={fallbackValue} />
      ) : null}
    </>
  );
}

export function AssistantMessage({
  message,
  isLoading,
  handleRegenerate,
  compactTools = false,
}: {
  message: Message | undefined;
  isLoading: boolean;

  handleRegenerate: (
    parentCheckpoint: Checkpoint | null | undefined
  ) => void;

  // 新增：是否使用紧凑的工具展示模式
  compactTools?: boolean;
}) {

  const content = message?.content ?? [];

  // 判断当前 AIMessage 是否包含工具调用
  const isIntermediateToolMessage =
    message?.type === "ai" &&
    "tool_calls" in message &&
    !!message.tool_calls?.length;

  // 紧凑模式下隐藏工具调用过程中附带的文本
  const contentString =
    compactTools && isIntermediateToolMessage
      ? ""
      : getContentString(content);

  const [hideToolCalls] = useQueryState(
    "hideToolCalls",
    parseAsBoolean.withDefault(false),
  );

  const thread = useStreamContext();

  const [threadId] = useQueryState("threadId");


  // ==========================================================
  // 新增：定位当前 AIMessage
  // ==========================================================

  const messageIndex = thread.messages.findIndex(
    (item) =>
      item === message ||
      (
        message?.id != null &&
        item.id === message.id
      )
  );

  const generatedFiles = useMemo(() => {
    return extractWorkspaceArtifacts(
      thread.messages,
      messageIndex,
      threadId,
    );
  }, [
    thread.messages,
    messageIndex,
    threadId,
  ]);


  // ==========================================================
  // 新增：提取当前回答之前可用的引用证据
  // ==========================================================

  const citationMap = useMemo(() => {

    if (
      !message ||
      messageIndex < 0
    ) {
      return {};
    }

    const availableMessages =
      thread.messages.slice(
        0,
        messageIndex
      );

    return extractCitationMap(
      availableMessages
    );

  }, [
    thread.messages,
    messageIndex,
    message,
  ]);


  // ==========================================================
  // 新增：知识库文件下载服务地址
  // ==========================================================

  const citationApiBaseUrl =
    process.env.NEXT_PUBLIC_KNOWLEDGE_API_URL ||
    (
      /^https?:\/\/[^/]+\/?$/i.test(thread.apiUrl)
        ? thread.apiUrl
        : "http://127.0.0.1:2025"
    );


  // 原有逻辑保持不变
  const isLastMessage =
    thread.messages[thread.messages.length - 1]?.id ===
    message?.id;

  const hasNoAIOrToolMessages = !thread.messages.find(
    (m) => m.type === "ai" || m.type === "tool",
  );

  const meta = message
    ? thread.getMessagesMetadata(message)
    : undefined;

  const threadInterrupt = thread.interrupt;

  const parentCheckpoint =
    meta?.firstSeenState?.parent_checkpoint;

  const anthropicStreamedToolCalls =
    Array.isArray(content)
      ? parseAnthropicStreamedToolCalls(content)
      : undefined;


  // 判断是否存在工具调用
  const hasToolCalls =
    message &&
    "tool_calls" in message &&
    message.tool_calls &&
    message.tool_calls.length > 0;

  const toolCallsHaveContents =
    hasToolCalls &&
    message.tool_calls?.some(
      (tc) => tc.args && Object.keys(tc.args).length > 0,
    );

  const hasAnthropicToolCalls =
    !!anthropicStreamedToolCalls?.length;

  const isToolResult =
    message?.type === "tool";


  // ==========================================================
  // 新增：紧凑模式下保留 HITL 和自定义 UI
  // ==========================================================

  const hasCustomUI =
    !!message &&
    !!thread.values.ui?.some(
      (ui) => ui.metadata?.message_id === message.id
    );

  const showInterrupt =
    !!threadInterrupt &&
    (isLastMessage || hasNoAIOrToolMessages);


  // 紧凑模式下隐藏原始 Tool Result 卡片
  // 但如果存在人工审批，仍然保留审批组件
  if (
    isToolResult &&
    (compactTools ? !showInterrupt : hideToolCalls)
  ) {
    return null;
  }


  // 纯工具调用且没有文本内容的 AIMessage 不再单独渲染
  // 避免留下空白区域和没有意义的复制、重新生成按钮
  if (
    compactTools &&
    message?.type === "ai" &&
    !contentString.trim() &&
    generatedFiles.length === 0 &&
    !hasCustomUI &&
    !showInterrupt
  ) {
    return null;
  }


  return (

    <div className="group mr-auto flex w-full items-start gap-2">

      <div className="flex w-full flex-col gap-2">

        {isToolResult ? (

          <>

            {/* 普通模式保留原始工具结果卡片 */}
            {!compactTools && (
              <ToolResult message={message} />
            )}

            {/* HITL 保留 */}
            <Interrupt
              interrupt={threadInterrupt}
              isLastMessage={isLastMessage}
              hasNoAIOrToolMessages={hasNoAIOrToolMessages}
            />

          </>

        ) : (

          <>

            {/* 正常模型回复：实时 Markdown 渲染 */}

            {contentString.length > 0 && (

              <div className="py-1 min-w-0">

                <StreamingMarkdown
                  content={contentString}
                  isStreaming={isLoading && isLastMessage}
                  citationMap={citationMap}
                  apiBaseUrl={citationApiBaseUrl}
                />

              </div>

            )}

            {generatedFiles.length > 0 &&
              !(isLoading && isLastMessage) && (

                <div className="my-2 flex flex-col gap-3">

                  <div className="text-sm font-medium text-gray-600">
                    生成文件
                  </div>

                  <div className="flex flex-wrap gap-3">

                    {generatedFiles.map((file) => (

                      <WorkspaceFileCard
                        key={`${file.task_id}:${file.file_id}`}
                        file={file}
                      />

                    ))}

                  </div>

                </div>

            )}


            {/* 只有非紧凑模式才展示原来的工具调用卡片 */}
            {!compactTools && !hideToolCalls && (

              <>

                {(hasToolCalls && toolCallsHaveContents && (

                  <ToolCalls
                    toolCalls={message.tool_calls}
                  />

                )) ||

                  (hasAnthropicToolCalls && (

                    <ToolCalls
                      toolCalls={anthropicStreamedToolCalls}
                    />

                  )) ||

                  (hasToolCalls && (

                    <ToolCalls
                      toolCalls={message.tool_calls}
                    />

                  ))}

              </>

            )}


            {/* 保留原版自定义 UI */}
            {message && (

              <CustomComponent
                message={message}
                thread={thread}
              />

            )}


            {/* 保留 HITL */}
            <Interrupt
              interrupt={threadInterrupt}
              isLastMessage={isLastMessage}
              hasNoAIOrToolMessages={hasNoAIOrToolMessages}
            />


            {/* 保留复制、重新生成及分支切换功能 */}
            {(!compactTools || contentString.trim().length > 0) && (

              <div
                className={cn(
                  "mr-auto flex items-center gap-2 transition-opacity",
                  "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100",
                )}
              >

                <BranchSwitcher
                  branch={meta?.branch}
                  branchOptions={meta?.branchOptions}
                  onSelect={(branch) =>
                    thread.setBranch(branch)
                  }
                  isLoading={isLoading}
                />

                <CommandBar
                  content={contentString}
                  isLoading={isLoading}
                  isAiMessage={true}
                  handleRegenerate={() =>
                    handleRegenerate(parentCheckpoint)
                  }
                />

              </div>

            )}

          </>

        )}

      </div>

    </div>
  );
}

export function AssistantMessageLoading() {
  return (
    <div className="mr-auto flex items-start gap-2">
      <div className="bg-muted flex h-8 items-center gap-1 rounded-2xl px-4 py-2">
        <div className="bg-foreground/50 h-1.5 w-1.5 animate-[pulse_1.5s_ease-in-out_infinite] rounded-full"></div>
        <div className="bg-foreground/50 h-1.5 w-1.5 animate-[pulse_1.5s_ease-in-out_0.5s_infinite] rounded-full"></div>
        <div className="bg-foreground/50 h-1.5 w-1.5 animate-[pulse_1.5s_ease-in-out_1s_infinite] rounded-full"></div>
      </div>
    </div>
  );
}

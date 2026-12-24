import { v4 as uuidv4 } from "uuid";
import {
  ExecutionPlanSelector,
  type WorkspaceExecutionPlan,
} from "./workspace/execution-plan-selector";
import {
  ReactNode,
  useEffect,
  useRef,
  useLayoutEffect,
  type RefObject,
} from "react";
import SkillsMarketplace from "./skills-marketplace";
import {
  type WorkspaceAttachment,
  MAX_WORKSPACE_FILE_BYTES,
  uploadWorkspaceFile,
  buildWorkspaceMessageText,
  isWorkspaceFilename,
  WORKSPACE_FILE_ACCEPT,
} from "@/lib/workspace-files";

import {
  WorkspaceFileCard,
} from "./workspace/workspace-file-card";
import {
  HITLApproval,
  getTrainingApprovals
} from "./hitl-approval";
import { cn } from "@/lib/utils";
import { useStreamContext } from "@/providers/Stream";
import { useState, FormEvent } from "react";
import { Button } from "../ui/button";
import { Checkpoint, Message } from "@langchain/langgraph-sdk";
import { AssistantMessage } from "./messages/ai";
import { ConversationTurns } from "./turn-activity";
import { ContextUsageIndicator } from "./context-usage";
import { durableRunOptions } from "@/lib/durable-run-options";
import {
  DO_NOT_RENDER_ID_PREFIX,
  ensureToolCallsHaveResponses,
} from "@/lib/ensure-tool-responses";
import { AILabBrand, ResearchWelcome } from "./research-brand";
import {
  ArrowDown,
  ArrowUp,
  Paperclip,
  Server,
  LoaderCircle,
  PanelRightOpen,
  PanelRightClose,
  SquarePen,
  XIcon,
} from "lucide-react";
import { useQueryState, parseAsBoolean } from "nuqs";
import ThreadHistory from "./history";
import { toast } from "sonner";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { GitHubSVG } from "../icons/github";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "../ui/tooltip";
import { useFileUpload } from "@/hooks/use-file-upload";
import { ContentBlocksPreview } from "./ContentBlocksPreview";
import {
  useArtifactOpen,
  ArtifactContent,
  ArtifactTitle,
  useArtifactContext,
} from "./artifact";

function StickyToBottomContent(props: {
  content: ReactNode;
  footer?: ReactNode;
  className?: string;
  contentClassName?: string;
  scrollRef: RefObject<HTMLDivElement | null>;
}) {
  return (
    <div
      ref={props.scrollRef}
      style={{ width: "100%", height: "100%" }}
      className={props.className}
    >
      <div className={props.contentClassName}>
        {props.content}
      </div>

      {props.footer}
    </div>
  );
}

function ScrollToBottom(props: {
  className?: string;
  scrollRef: RefObject<HTMLDivElement | null>;
}) {
  const [isAtBottom, setIsAtBottom] = useState(true);

  useEffect(() => {
    const el = props.scrollRef.current;
    if (!el) return;

    const updateScrollState = () => {
      const distance =
        el.scrollHeight -
        el.scrollTop -
        el.clientHeight;

      setIsAtBottom(distance <= 24);
    };

    el.addEventListener("scroll", updateScrollState, {
      passive: true,
    });

    const observer = new ResizeObserver(updateScrollState);

    observer.observe(el);

    if (el.firstElementChild) {
      observer.observe(el.firstElementChild);
    }

    if (el.lastElementChild) {
      observer.observe(el.lastElementChild);
    }

    updateScrollState();

    return () => {
      el.removeEventListener("scroll", updateScrollState);
      observer.disconnect();
    };
  }, [props.scrollRef]);

  if (isAtBottom) return null;

  return (
    <Button
      type="button"
      variant="outline"
      size="icon"
      className={cn(
        "rounded-full bg-white shadow-sm",
        props.className
      )}
      title="滚动到底部"
      aria-label="滚动到底部"
      onClick={() => {
        const el = props.scrollRef.current;

        el?.scrollTo({
          top: el.scrollHeight,
          behavior: "smooth",
        });
      }}
    >
      <ArrowDown className="size-4" />
    </Button>
  );
}

function OpenGitHubRepo() {
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <a
            href="https://github.com/Aurora667/ailab-agent"
            rel="noreferrer"
            target="_blank"
            className="flex size-9 items-center justify-center rounded-lg text-[#597276] transition-colors hover:bg-[#eaf2ef] hover:text-[#17776e]"
          >
            <GitHubSVG
              width="19"
              height="19"
            />
          </a>
        </TooltipTrigger>
        <TooltipContent side="left">
          <p>AILab 项目源码</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

function ConnectedHost({ apiUrl }: { apiUrl: string }) {
  let host: string;
  try {
    host = new URL(apiUrl).host;
  } catch {
    host = apiUrl;
  }

  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <span className="hidden items-center gap-2 rounded-full border border-[#dce8e4] bg-[#f8fbfa] px-3 py-1.5 text-xs text-[#577276] sm:flex">
            <Server className="size-3.5" />
            <span className="max-w-36 truncate">{host}</span>
          </span>
        </TooltipTrigger>
        <TooltipContent side="bottom">
          <p>Agent 服务 · {apiUrl}</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

export function Thread() {
  const [
    workspaceExecutionPlan,
    setWorkspaceExecutionPlan,
  ] = useState<WorkspaceExecutionPlan>("docker");
  const [artifactContext, setArtifactContext] = useArtifactContext();
  const [artifactOpen, closeArtifact] = useArtifactOpen();
  // 新增：工作台视图状态
  const [view, setView] = useQueryState("view");
  const isSkillsView = view === "skills";

  const [threadId, _setThreadId] = useQueryState("threadId");
  const [, setAssistantId] =
    useQueryState("assistantId");
  const [chatHistoryOpen, setChatHistoryOpen] = useQueryState(
    "chatHistoryOpen",
    parseAsBoolean.withDefault(false),
  );

  const [input, setInput] = useState("");
  const messageInputRef = useRef<HTMLTextAreaElement>(null);
  const [
    workspaceAttachment,
    setWorkspaceAttachment,
  ] = useState<WorkspaceAttachment | null>(null);

  const [
    workspaceUploading,
    setWorkspaceUploading,
  ] = useState(false);

  const workspaceUploadRef =
    useRef<AbortController | null>(null);
  const fileInputRef =
    useRef<HTMLInputElement>(null);
  const {
    contentBlocks,
    setContentBlocks,
    handleFileUpload,
    dropRef,
    removeBlock,
    resetBlocks: _resetBlocks,
    dragOver,
    handlePaste,
  } = useFileUpload({
    onFiles: routeWorkspaceFiles,
  });
  const isLargeScreen = useMediaQuery("(min-width: 1024px)");

  const stream = useStreamContext();
  const messages = stream.messages;
  const isLoading = stream.isLoading;


  const isVllmMode =
    stream.configuredAssistantId === "ailab_agent_vllm";

  const isApiMode =
    stream.configuredAssistantId === "ailab_agent";

  const isAILabGraph =
    isApiMode || isVllmMode;

  // Both AILab graphs support Workspace.
  const workspaceEnabled =
    isAILabGraph &&
    [
      "http://127.0.0.1:2025",
      "http://localhost:2025",
      process.env.NEXT_PUBLIC_WORKSPACE_STREAM_URL,
    ].some(
      (url) =>
        !!url &&
        url.replace(/\/+$/, "") ===
          stream.apiUrl.replace(/\/+$/, "")
    );
  // Pass the user's execution choice through run config, not message text.
  const workspaceRunOptions = workspaceEnabled
    ? {
        config: {
          configurable: {
            workspace_execution_plan:
              workspaceExecutionPlan,
          },
        },
      }
    : {};

  const hasTrainingApproval = !!getTrainingApprovals(
    stream.interrupt
  );

  useEffect(() => {
    console.log("[Workspace UI]", {
      assistantId: stream.configuredAssistantId,
      apiUrl: stream.apiUrl,
      workspaceEnabled,
      isLoading,
      workspaceUploading,
      hasTrainingApproval,
    });
  }, [
    stream.configuredAssistantId,
    stream.apiUrl,
    workspaceEnabled,
    isLoading,
    workspaceUploading,
    hasTrainingApproval,
  ]);

  const scrollRef = useRef<HTMLDivElement>(null);

  const latestHumanId = [...messages]
    .reverse()
    .find((message) => message.type === "human")
    ?.id;

  useLayoutEffect(() => {
    if (!latestHumanId) return;

    const el = scrollRef.current;

    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [latestHumanId]);

  const lastError = useRef<string | undefined>(undefined);

  const setThreadId = (id: string | null) => {
    _setThreadId(id);

    // close artifact and reset artifact context
    closeArtifact();
    setArtifactContext({});
  };
  // Cancel unfinished uploads and prevent cross-thread attachments.
  useLayoutEffect(() => {

    workspaceUploadRef.current?.abort();

    workspaceUploadRef.current = null;

    setWorkspaceUploading(false);

    setWorkspaceAttachment((previous) => {

      if (
        isSkillsView ||
        !workspaceEnabled ||
        previous?.thread_id !== threadId
      ) {

        return null;
      }

      return previous;
    });

  }, [
    threadId,
    isSkillsView,
    workspaceEnabled,
    stream.apiUrl,
  ]);


  // Cancel when the chat component unmounts.
  useEffect(() => {

    return () => {

      workspaceUploadRef.current?.abort();

      workspaceUploadRef.current = null;
    };

  }, []);
  useEffect(() => {
    if (!stream.error) {
      lastError.current = undefined;
      return;
    }
    try {
      const message = (stream.error as any).message;
      if (!message || lastError.current === message) {
        // Message has already been logged. do not modify ref, return early.
        return;
      }

      // Message is defined, and it has not been logged yet. Save it, and send the error
      lastError.current = message;
      toast.error("An error occurred. Please try again.", {
        description: (
          <p>
            <strong>Error:</strong> <code>{message}</code>
          </p>
        ),
        richColors: true,
        closeButton: true,
      });
    } catch {
      // no-op
    }
  }, [stream.error]);
  async function routeWorkspaceFiles(
    files: File[],
  ): Promise<boolean> {

    // 禁止在不合适的状态下接收文件
    if (
      isSkillsView ||
      isLoading ||
      hasTrainingApproval ||
      workspaceUploadRef.current
    ) {
      return true;
    }

    // 非 AILab 连接继续使用原来的上传逻辑
    if (!workspaceEnabled) {
      return false;
    }

    const hasWorkspaceFile = files.some(
      (file) => isWorkspaceFilename(file.name)
    );

    // 当前 AILab 连接统一使用 Workspace 上传
    if (!hasWorkspaceFile) {

      toast.error("当前文件类型暂不支持");

      return true;
    }

    // 保留单文件限制
    if (
      files.length !== 1 ||
      !isWorkspaceFilename(files[0].name)
    ) {

      toast.error(
        "目前每次仅支持上传一个 Workspace 文件"
      );

      return true;
    }

    if (contentBlocks.length > 0) {

      toast.error(
        "请先移除其他附件，再上传文件"
      );

      return true;
    }

    const file = files[0];

    if (
      file.size <= 0 ||
      file.size > MAX_WORKSPACE_FILE_BYTES
    ) {
      toast.error(
        "文件大小必须在 20 MiB 以内"
      );

      return true;
    }

    // ==================================================
    // 3. 创建上传任务
    // ==================================================

    const controller = new AbortController();

    workspaceUploadRef.current = controller;

    setWorkspaceUploading(true);

    const isCurrentUpload = () =>

      workspaceUploadRef.current === controller &&

      !controller.signal.aborted;

    try {

      let targetThreadId = threadId;


      // ==================================================
      // 4. 新会话提前创建 Thread
      // ==================================================

      if (!targetThreadId) {

        const createdThread =
          await stream.client.threads.create({

            metadata: {
              graph_id: stream.configuredAssistantId,
            },

          });

        if (!isCurrentUpload()) {
          return true;
        }

        targetThreadId = createdThread.thread_id;
      }


      // ==================================================
      // 5. 上传完整原始文件
      // ==================================================

      const attachment = await uploadWorkspaceFile(

        file,

        targetThreadId,

        controller.signal,
      );

      if (!isCurrentUpload()) {
        return true;
      }

      setWorkspaceAttachment(attachment);

      if (targetThreadId !== threadId) {

        setThreadId(targetThreadId);
      }

      console.log("[Workspace Upload]", {

        threadId: attachment.thread_id,

        fileId: attachment.file_id,

        filename: attachment.filename,
      });

      toast.success("文件上传完成");

    } catch (error) {

      if (isCurrentUpload()) {

        toast.error(

          error instanceof Error

            ? error.message

            : "文件上传失败"
        );
      }

    } finally {

      if (
        workspaceUploadRef.current === controller
      ) {

        workspaceUploadRef.current = null;

        setWorkspaceUploading(false);
      }
    }

    return true;
  }
  const handleSubmit = (e: FormEvent) => {

    e.preventDefault();

    if (
      hasTrainingApproval ||
      isLoading ||
      workspaceUploading ||
      workspaceUploadRef.current
    ) {
      return;
    }

    if (
      !input.trim() &&
      contentBlocks.length === 0 &&
      !workspaceAttachment
    ) {
      return;
    }

    // ----------------------------------------------
    // Validate the Workspace attachment.
    // ----------------------------------------------

    if (workspaceAttachment) {

      if (
        !workspaceEnabled ||
        workspaceAttachment.thread_id !== threadId ||
        stream.isThreadLoading
      ) {

        toast.error(
          "附件所属会话尚未准备完成"
        );

        return;
      }

      if (contentBlocks.length > 0) {

        toast.error(
          "Workspace 附件暂不支持与其他附件混合发送"
        );

        return;
      }

      if (!input.trim()) {

        toast.error(
          "请说明需要对文件进行什么分析或操作"
        );

        return;
      }
    }

    // ----------------------------------------------
    // Encode only the reference, not the file bytes.
    // ----------------------------------------------

    const messageText = workspaceAttachment

      ? buildWorkspaceMessageText(
          input,
          workspaceAttachment,
        )

      : input;

    const newHumanMessage: Message = {

      id: uuidv4(),

      type: "human",

      content: [

        ...(messageText.trim().length > 0

          ? [
              {
                type: "text",
                text: messageText,
              },
            ]

          : []),

        ...contentBlocks,

      ] as Message["content"],
    };

    const toolMessages =
      ensureToolCallsHaveResponses(stream.messages);

    const context =

      Object.keys(artifactContext).length > 0

        ? artifactContext

        : undefined;

    if (hasTrainingApproval) return;

    stream.submit(

      {
        messages: [
          ...toolMessages,
          newHumanMessage,
        ],

        context,
      },

      {
        streamMode: [
          "values",
          "messages-tuple",
          "updates",
        ],

        streamSubgraphs: false,

        ...durableRunOptions,

        ...workspaceRunOptions,

        optimisticValues: (prev) => ({

          ...prev,

          context,

          messages: [

            ...(prev.messages ?? []),

            ...toolMessages,

            newHumanMessage,
          ],
        }),
      },
    );

    setInput("");

    setContentBlocks([]);

    setWorkspaceAttachment(null);
  };

  const handleRegenerate = (
    parentCheckpoint: Checkpoint | null | undefined,
  ) => {
    stream.submit(undefined, {
      checkpoint: parentCheckpoint,
      streamMode: [
        "values",
        "messages-tuple",
        "updates"
      ],
      streamSubgraphs: false,
      ...durableRunOptions,
      ...workspaceRunOptions,
    });
  };

  const handleNewThread = () => {

    if (isLoading) return;

    workspaceUploadRef.current?.abort();

    workspaceUploadRef.current = null;

    setWorkspaceUploading(false);

    setWorkspaceAttachment(null);

    void setView(null);

    setThreadId(null);

    setInput("");

    setContentBlocks([]);
  };

  const chatStarted = !!threadId || !!messages.length;
  const providerSwitchDisabled =
      chatStarted ||
      isLoading ||
      workspaceUploading ||
      stream.isThreadLoading ||
      !!stream.interrupt ||
      !!workspaceAttachment ||
      contentBlocks.length > 0 ||
      input.trim().length > 0;

  const handleProviderChange = async (
      provider: "api" | "vllm",
  ) => {
      if (providerSwitchDisabled) {
          return;
      }

      const nextAssistantId =
          provider === "vllm"
              ? "ailab_agent_vllm"
              : "ailab_agent";

      if (
          nextAssistantId ===
          stream.configuredAssistantId
      ) {
          return;
      }

      await setAssistantId(nextAssistantId);
  };
  const hasNoAIOrToolMessages = !messages.find(
    (m) => m.type === "ai" || m.type === "tool",
  );

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-background">
      <div className={cn("relative hidden shrink-0 overflow-hidden transition-[width] duration-200 lg:flex", chatHistoryOpen ? "w-[300px]" : "w-0")}>
        <div className="ailab-sidebar h-full w-[300px] shrink-0">
          <ThreadHistory onNewThread={handleNewThread} />
        </div>
      </div>

      <div
        className={cn(
          "grid min-h-0 min-w-0 flex-1 transition-all duration-300",
          artifactOpen && !isSkillsView
            ? "grid-cols-[minmax(0,3fr)_minmax(0,2fr)]"
            : "grid-cols-[minmax(0,1fr)]",
        )}
      >
        <div
          className={cn(
            "relative flex min-w-0 flex-1 flex-col overflow-hidden",
            !chatStarted && "grid-rows-[1fr]",
          )}
        >

          {/* ========================================= */}
          {/* 技能商城视图 */}
          {/* ========================================= */}

          {isSkillsView && (

            <section className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">

              {/* 侧边栏折叠后，仍然能够重新打开 */}
              {(!chatHistoryOpen || !isLargeScreen) && (

                <div className="flex shrink-0 items-center border-b bg-white px-4 py-2">

                  <Button
                    type="button"
                    variant="ghost"
                    title="切换侧边栏"
                    aria-label="切换侧边栏"
                    className="hover:bg-gray-100"
                    onClick={() =>
                      setChatHistoryOpen((p) => !p)
                    }
                  >

                    {chatHistoryOpen ? (
                      <PanelRightOpen className="size-5" />
                    ) : (
                      <PanelRightClose className="size-5" />
                    )}

                  </Button>

                </div>

              )}

              {/* 商城独立滚动区域 */}
              <div className="min-h-0 flex-1 overflow-hidden">

                <SkillsMarketplace />

              </div>

            </section>

          )}


          {/* ========================================= */}
          {/* 原有聊天视图 */}
          {/* ========================================= */}

          <div
            className={cn(
              "relative min-h-0 min-w-0 flex-1 flex-col overflow-hidden",
              isSkillsView ? "hidden" : "flex",
            )}
          >

          <header className="relative z-10 flex h-[65px] shrink-0 items-center justify-between gap-3 border-b border-[#e2ebe7] bg-white/80 px-4 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <Button variant="ghost" size="icon" title="切换侧边栏" aria-label="切换侧边栏" className={cn(chatHistoryOpen && "lg:hidden")} onClick={() => setChatHistoryOpen((p) => !p)}>
                  {chatHistoryOpen ? <PanelRightOpen className="size-5" /> : <PanelRightClose className="size-5" />}
              </Button>
              {!chatHistoryOpen && (
                <Button type="button" variant="ghost" size="icon" title="创建新聊天" aria-label="创建新聊天" disabled={isLoading} onClick={handleNewThread}>
                  <SquarePen className="size-5" />
                </Button>
              )}
              <button type="button" onClick={handleNewThread} disabled={isLoading} className={cn("shrink-0 cursor-pointer text-[#23494d] disabled:cursor-not-allowed", chatHistoryOpen && "lg:hidden")}>
                <AILabBrand compact />
              </button>
              <span className={cn("hidden h-6 w-px shrink-0 bg-[#dce8e4] sm:block", chatHistoryOpen && "lg:hidden")} />
              <span className={cn("hidden truncate text-sm text-[#688084] md:inline", chatHistoryOpen && "lg:hidden")}>组学科研工作台</span>
              {chatHistoryOpen && (
                <span className="hidden truncate text-base font-semibold tracking-tight text-[#23494d] lg:inline">组学科研工作台</span>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <ConnectedHost apiUrl={stream.apiUrl} />
              <OpenGitHubRepo />
            </div>
          </header>

          <div className="relative flex-1 overflow-hidden">
            <StickyToBottomContent
              scrollRef={scrollRef}
              className={cn(
                "absolute inset-0 overflow-y-scroll px-4 [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-gray-300 [&::-webkit-scrollbar-track]:bg-transparent",
                !chatStarted && "ailab-empty-scroll flex flex-col items-stretch py-8",
                chatStarted && "grid grid-rows-[1fr_auto]",
              )}
              contentClassName={cn("mx-auto flex w-full max-w-3xl flex-col gap-5", chatStarted ? "pt-8 pb-16" : "empty:hidden")}
              content={
                <>
                  <ConversationTurns
                    threadId={isAILabGraph ? threadId : null}
                    messages={messages.filter(
                      (message) =>
                        !message.id?.startsWith(DO_NOT_RENDER_ID_PREFIX)
                    )}
                    isLoading={isLoading}
                    interrupted={!!stream.interrupt}
                    hasError={!!stream.error}
                    handleRegenerate={handleRegenerate}
                  />
                  {/* Special rendering case where there are no AI/tool messages, but there is an interrupt.
                    We need to render it outside of the messages list, since there are no messages to render */}
                  {hasNoAIOrToolMessages && !!stream.interrupt && (
                    <AssistantMessage
                      key="interrupt-msg"
                      message={undefined}
                      isLoading={isLoading}
                      handleRegenerate={handleRegenerate}
                      compactTools={true}
                    />
                  )}
                </>
              }
              footer={
                <div className={cn("mx-auto flex w-full max-w-3xl flex-col items-center gap-5", chatStarted ? "sticky bottom-0 bg-background/95 pt-3 backdrop-blur-md" : "relative")}>
                  {!chatStarted && (
                    <ResearchWelcome onPrompt={(prompt) => { setInput(prompt); messageInputRef.current?.focus(); }} />
                  )}

                  <ScrollToBottom
                    scrollRef={scrollRef}
                    className="animate-in fade-in-0 zoom-in-95 absolute bottom-full left-1/2 mb-4 -translate-x-1/2"
                  />

                  <div
                    ref={dropRef}
                    className={cn(
                      "ailab-composer relative z-10 mx-auto mb-6 w-full max-w-3xl rounded-2xl transition-all",
                      dragOver
                        ? "border-primary border-2 border-dotted"
                        : "border border-solid",
                    )}
                  >
                    {hasTrainingApproval ? (
                      <HITLApproval />
                    ) : (
                    <form
                      onSubmit={handleSubmit}
                      className="mx-auto grid max-w-3xl grid-rows-[1fr_auto] gap-2"
                    >
                      <ContentBlocksPreview
                        blocks={contentBlocks}
                        onRemove={removeBlock}
                      />
        
                      {(workspaceAttachment || workspaceUploading) && (

                        <div className="flex flex-wrap gap-2 px-3 pt-3">

                          {workspaceAttachment && (

                            <WorkspaceFileCard

                              file={workspaceAttachment}

                              onRemove={() =>
                                setWorkspaceAttachment(null)
                              }

                            />
                          )}

                          {workspaceUploading && (

                            <div
                              className="
                                flex items-center gap-2
                                rounded-xl border bg-white
                                px-4 py-3 text-sm text-gray-500
                              "
                            >

                              <LoaderCircle
                                className="size-4 animate-spin"
                              />

                              正在上传文件...

                            </div>
                          )}

                        </div>
                      )}
                      <textarea
                        ref={messageInputRef}
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        onPaste={handlePaste}
                        onKeyDown={(e) => {
                          if (
                            e.key === "Enter" &&
                            !e.shiftKey &&
                            !e.metaKey &&
                            !e.nativeEvent.isComposing
                          ) {
                            e.preventDefault();
                            const el = e.target as HTMLElement | undefined;
                            const form = el?.closest("form");
                            form?.requestSubmit();
                          }
                        }}
                        placeholder="输入研究问题，或上传实验数据、图片及文献…"
                        className="field-sizing-content min-h-[62px] max-h-48 resize-none border-none bg-transparent px-4 pt-4 pb-0 text-[15px] leading-6 shadow-none ring-0 outline-none placeholder:text-[#8a9e9e] focus:ring-0 focus:outline-none"
                      />

                      <div className="flex flex-wrap items-center gap-2 px-3 pb-3 pt-3 sm:gap-3">
                        {isAILabGraph && (
                          <div
                            className="
                              flex shrink-0 items-center gap-0.5
                              rounded-lg border border-[#e0e9e5] bg-[#eef4f1] p-0.5
                            "
                            title={
                              providerSwitchDisabled
                                ? "请新建空白会话后切换模型"
                                : "选择模型服务"
                            }
                          >
                            <button
                              type="button"
                              aria-pressed={isApiMode}
                              disabled={providerSwitchDisabled}
                              onClick={() => {
                                void handleProviderChange("api");
                              }}
                              className={cn(
                                "rounded-md px-3 py-1.5 text-xs font-medium transition-all",
                                isApiMode
                                  ? "bg-white text-[#176d64] shadow-sm"
                                  : "text-[#718482] hover:text-[#345a58]",
                                "disabled:cursor-not-allowed",
                              )}
                            >
                              API
                            </button>

                            <button
                              type="button"
                              aria-pressed={isVllmMode}
                              disabled={providerSwitchDisabled}
                              onClick={() => {
                                void handleProviderChange("vllm");
                              }}
                              className={cn(
                                "rounded-md px-3 py-1.5 text-xs font-medium transition-all",
                                isVllmMode
                                  ? "bg-white text-[#176d64] shadow-sm"
                                  : "text-[#718482] hover:text-[#345a58]",
                                "disabled:cursor-not-allowed",
                              )}
                            >
                              vLLM
                            </button>
                          </div>
                        )}

                        {isVllmMode && (
                          <span className="text-xs text-gray-500">
                            Qwen4 · Multimodal
                          </span>
                        )}
                        <button
                          type="button"
                          disabled={
                            isLoading ||
                            workspaceUploading ||
                            hasTrainingApproval
                          }
                          onClick={() => {
                            console.log("[Workspace UI] Upload button clicked");
                            fileInputRef.current?.click();
                          }}
                          className={cn(
                            "flex cursor-pointer items-center gap-2",
                            "rounded-lg px-2 py-1",
                            "hover:bg-gray-100",
                            "disabled:cursor-not-allowed disabled:opacity-50",
                          )}
                          title="上传文件"
                          aria-label="上传文件"
                        >
                          <Paperclip className="size-4 text-[#577b76]" />

                          <span className="text-sm text-gray-600">
                            {workspaceEnabled
                              ? "上传文件"
                              : "上传文献或图片"}
                          </span>
                        </button>

                        <input
                          ref={fileInputRef}
                          id="file-input"
                          type="file"
                          onChange={handleFileUpload}
                          multiple
                          accept={
                            workspaceEnabled
                              ? WORKSPACE_FILE_ACCEPT
                              : "image/jpeg,image/png,image/gif,image/webp,application/pdf"
                          }
                          disabled={
                            isLoading ||
                            workspaceUploading ||
                            hasTrainingApproval
                          }
                          className="hidden"
                        />

                        {workspaceEnabled && (
                          <ExecutionPlanSelector
                            value={workspaceExecutionPlan}
                            onChange={setWorkspaceExecutionPlan}
                            disabled={
                              isLoading ||
                              workspaceUploading ||
                              stream.isThreadLoading ||
                              hasTrainingApproval ||
                              !!stream.interrupt
                            }
                          />
                        )}

                        {isAILabGraph && <ContextUsageIndicator messages={messages} />}

                        {stream.isLoading ? (
                          <Button
                            key="stop"
                            onClick={() => stream.stop()}
                            className="ml-auto rounded-xl"
                          >
                            <LoaderCircle className="h-4 w-4 animate-spin" />
                            停止
                          </Button>
                        ) : (
                          <Button
                            type="submit"
                            className="ml-auto h-9 gap-1.5 rounded-xl px-3.5 shadow-sm transition-all"
                            disabled={
                              isLoading ||
                              (!input.trim() && contentBlocks.length === 0)
                            }
                          >
                            <ArrowUp className="size-4" />
                            发送
                          </Button>
                        )}
                      </div>
                    </form>
                    )}
                  </div>
                </div>
              }
            />
          </div>

          {/* 结束原有聊天视图容器 */}
          </div>

        </div>

        <div
          className={cn(
            "relative min-w-0 flex-col overflow-hidden border-l bg-white",
            artifactOpen && !isSkillsView ? "flex" : "hidden",
          )}
        >
          <div className="absolute inset-0 flex min-w-0 flex-col">
            <div className="grid grid-cols-[1fr_auto] border-b p-4">
              <ArtifactTitle className="truncate overflow-hidden" />
              <button
                onClick={closeArtifact}
                className="cursor-pointer"
              >
                <XIcon className="size-5" />
              </button>
            </div>
            <ArtifactContent className="relative flex-grow" />
          </div>
        </div>
      </div>
    </div>
  );
}

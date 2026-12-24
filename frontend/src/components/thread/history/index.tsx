import { Button } from "@/components/ui/button";
import { AILabBrand } from "../research-brand";
import { useThreads } from "@/providers/Thread";
import { useStreamContext } from "@/providers/Stream";
import { Thread } from "@langchain/langgraph-sdk";
import { useEffect, useRef, useState } from "react";
import { Store } from "lucide-react";
import { getContentString } from "../utils";
import { useQueryState, parseAsBoolean } from "nuqs";
import Link from "next/link";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";

import { Skeleton } from "@/components/ui/skeleton";

import {
  PanelRightOpen,
  PanelRightClose,
  Trash2,
  X,
  Loader2,
  SquarePen,
  MessageSquare,
} from "lucide-react";

import { useMediaQuery } from "@/hooks/useMediaQuery";
import { toast } from "sonner";

// 使用项目已有的 Radix Dialog
import * as Dialog from "@radix-ui/react-dialog";


// ============================================================
// 1. 历史会话列表
// ============================================================

function ThreadList({
  threads,
  onThreadClick,
}: {
  threads: Thread[];
  onThreadClick?: (threadId: string) => void;
}) {
  const [threadId, setThreadId] = useQueryState("threadId");
  const [view, setView] = useQueryState("view");
  const { deleteThread } = useThreads();
  const { isLoading } = useStreamContext();

  // 当前准备删除的会话
  const [pendingDelete, setPendingDelete] = useState<{
    id: string;
    title: string;
  } | null>(null);

  // 当前是否正在执行删除请求
  const [deletingId, setDeletingId] = useState<string | null>(
    null
  );

  const cancelButtonRef = useRef<HTMLButtonElement>(null);
  const deleteTriggerRef = useRef<HTMLButtonElement | null>(
    null
  );

  // 真正执行删除操作
  const handleDelete = async () => {
    if (!pendingDelete || deletingId !== null || isLoading) {
      return;
    }

    const id = pendingDelete.id;

    setDeletingId(id);

    try {
      // 1. 调用后端 API
      await deleteThread(id);

      // 2. 如果删除的是当前会话，回到新建聊天页面
      await setThreadId((currentId) =>
        currentId === id ? null : currentId
      );

      // 3. 关闭弹窗
      setPendingDelete(null);

      // 4. 显示成功提示
      toast.success("会话已删除");

    } catch (error) {
      console.error("删除会话失败：", error);
      toast.error("删除会话失败，请重试");

    } finally {
      setDeletingId(null);
    }
  };

  return (
    <>
      {/* 历史会话列表 */}
      <div className="flex h-full w-full flex-col items-start justify-start gap-1 overflow-y-auto [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-[#41636a] [&::-webkit-scrollbar-track]:bg-transparent">

        {threads.map((t) => {
          let itemText = t.thread_id;

          // 获取第一条消息作为会话标题
          if (
            typeof t.values === "object" &&
            t.values &&
            "messages" in t.values &&
            Array.isArray(t.values.messages) &&
            t.values.messages?.length > 0
          ) {
            const firstMessage = t.values.messages[0];

            itemText =
              getContentString(firstMessage.content) ||
              t.thread_id;
          }

          return (
            <div
              key={t.thread_id}
              className={`
                group
                flex w-full min-w-0 items-center gap-1
                rounded-lg px-1
                transition-colors duration-150
                hover:bg-[#26474e]
                ${view !== "skills" && threadId === t.thread_id
                  ? "bg-[#28565a] text-white"
                  : "text-[#bad0cf]"}
              `}
            >

              {/* 会话标题 */}
              <Button
                type="button"
                variant="ghost"
                className="
                  min-w-0 flex-1
                  items-center justify-start
                  text-left text-[13px] font-normal text-inherit
                  hover:bg-transparent hover:text-white
                "
                disabled={deletingId !== null}
                onClick={(e) => {

                  e.preventDefault();

                  // 无论点击哪个历史会话，都退出技能商城
                  void setView(null);

                  onThreadClick?.(t.thread_id);

                  if (t.thread_id === threadId) return;

                  void setThreadId(t.thread_id);

                }}
              >
                <MessageSquare className="size-3.5 shrink-0 opacity-65" strokeWidth={1.7} />
                <p className="min-w-0 truncate text-ellipsis">
                  {itemText}
                </p>
              </Button>

              {/* 鼠标悬浮时显示删除按钮 */}
              <Button
                type="button"
                variant="ghost"
                size="icon"
                title="删除会话"
                aria-label="删除会话"
                disabled={
                  deletingId !== null ||
                  isLoading ||
                  t.status === "busy"
                }
                className="
                  h-8 w-8 shrink-0

                  opacity-0
                  pointer-events-none

                  group-hover:opacity-100
                  group-hover:pointer-events-auto

                  focus-visible:opacity-100
                  focus-visible:pointer-events-auto

                  [@media(hover:none)]:opacity-100
                  [@media(hover:none)]:pointer-events-auto

                  transition-opacity duration-150

                  text-[#9ab8b7]
                  hover:bg-[#573e43]
                  hover:text-[#ffb7b7]
                "
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();

                  deleteTriggerRef.current = e.currentTarget;

                  // 不直接删除，而是打开确认弹窗
                  setPendingDelete({
                    id: t.thread_id,
                    title: itemText,
                  });
                }}
              >
                <Trash2 className="h-4 w-4" />
              </Button>

            </div>
          );
        })}

      </div>


      {/* ================================================= */}
      {/* 2. 自定义删除确认弹窗                              */}
      {/* ================================================= */}

      <Dialog.Root
        open={pendingDelete !== null}
        onOpenChange={(open) => {
          if (!open && deletingId === null) {
            setPendingDelete(null);
          }
        }}
      >
        <Dialog.Portal>

          {/* 全屏半透明背景遮罩 */}
          <Dialog.Overlay
            className="
              fixed inset-0 z-[100]
              bg-black/35
              backdrop-blur-[2px]

              data-[state=open]:animate-in
              data-[state=closed]:animate-out
              data-[state=open]:fade-in-0
              data-[state=closed]:fade-out-0

              duration-200
            "
          />

          {/* 位于屏幕正中央的弹窗 */}
          <Dialog.Content
            className="
              fixed
              left-1/2 top-1/2
              z-[101]
              -translate-x-1/2 -translate-y-1/2

              w-[calc(100%-32px)]
              max-w-[420px]

              rounded-2xl
              border border-gray-200
              bg-white
              p-6
              shadow-2xl
              outline-none

              data-[state=open]:animate-in
              data-[state=closed]:animate-out
              data-[state=open]:fade-in-0
              data-[state=closed]:fade-out-0
              data-[state=open]:zoom-in-95
              data-[state=closed]:zoom-out-95

              duration-200
            "
            onOpenAutoFocus={(e) => {
              e.preventDefault();
              cancelButtonRef.current?.focus();
            }}
            onCloseAutoFocus={(e) => {
              e.preventDefault();

              if (deleteTriggerRef.current?.isConnected) {
                deleteTriggerRef.current.focus();
              }
            }}
            onEscapeKeyDown={(e) => {
              if (deletingId !== null) {
                e.preventDefault();
              }
            }}
            onPointerDownOutside={(e) => {
              // 避免误触遮罩关闭删除确认框
              e.preventDefault();
            }}
          >

            {/* 顶部图标及关闭按钮 */}
            <div className="mb-5 flex items-start justify-between">

              <div className="
                flex h-12 w-12
                items-center justify-center
                rounded-xl bg-red-50
                text-red-600
              ">
                <Trash2 className="h-6 w-6" />
              </div>

              <Dialog.Close asChild>
                <button
                  type="button"
                  disabled={deletingId !== null}
                  aria-label="关闭弹窗"
                  className="
                    rounded-lg p-2
                    text-gray-400
                    transition-colors
                    hover:bg-gray-100
                    hover:text-gray-700
                    disabled:opacity-50
                  "
                >
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>

            </div>


            {/* 弹窗标题 */}
            <Dialog.Title className="
              text-xl font-semibold
              tracking-tight text-gray-900
            ">
              删除会话？
            </Dialog.Title>


            {/* 弹窗描述 */}
            <Dialog.Description className="
              mt-2 text-sm
              leading-relaxed text-gray-500
            ">
              确定要删除以下会话吗？
              删除后，所有聊天记录将无法恢复。
            </Dialog.Description>


            {/* 显示即将删除的会话名称 */}
            <div className="
              mt-4
              rounded-xl
              border border-gray-100
              bg-gray-50
              px-4 py-3
            ">

              <p className="mb-1 text-xs text-gray-400">
                会话名称
              </p>

              <p className="
                line-clamp-2
                break-all
                text-sm font-medium
                text-gray-700
              ">
                {pendingDelete?.title}
              </p>

            </div>


            {/* 底部操作按钮 */}
            <div className="
              mt-6 flex
              items-center justify-end
              gap-3
            ">

              {/* 取消 */}
              <Dialog.Close asChild>
                <Button
                  ref={cancelButtonRef}
                  type="button"
                  variant="outline"
                  disabled={deletingId !== null}
                  className="
                    h-10 rounded-lg
                    px-5 font-medium
                  "
                >
                  取消
                </Button>
              </Dialog.Close>


              {/* 确认删除 */}
              <Button
                type="button"
                disabled={deletingId !== null || isLoading}
                onClick={() => void handleDelete()}
                className="
                  h-10 rounded-lg
                  bg-red-600 px-5
                  font-medium text-white
                  transition-colors
                  hover:bg-red-700
                  disabled:opacity-60
                "
              >

                {deletingId !== null ? (
                  <>
                    <Loader2 className="
                      mr-2 h-4 w-4 animate-spin
                    " />
                    删除中...
                  </>
                ) : (
                  "删除会话"
                )}

              </Button>

            </div>

          </Dialog.Content>

        </Dialog.Portal>
      </Dialog.Root>
    </>
  );
}


// ============================================================
// 3. 历史会话加载动画
// ============================================================

function ThreadHistoryLoading() {
  return (
    <div className="flex h-full w-full flex-col items-start justify-start gap-1 overflow-y-auto [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-[#41636a] [&::-webkit-scrollbar-track]:bg-transparent">

      {Array.from({ length: 30 }).map((_, i) => (
        <Skeleton
          key={`skeleton-${i}`}
          className="h-10 w-[280px]"
        />
      ))}

    </div>
  );
}


// ============================================================
// 4. 历史会话侧边栏
// ============================================================

export default function ThreadHistory({
  onNewThread,
}: {
  onNewThread: () => void;
}) {
  const isLargeScreen = useMediaQuery("(min-width: 1024px)");

  const [chatHistoryOpen, setChatHistoryOpen] = useQueryState(
    "chatHistoryOpen",
    parseAsBoolean.withDefault(false),
  );
  const [view, setView] = useQueryState("view");

  const isSkillsView = view === "skills";
  const { isLoading } = useStreamContext();

  const {
    getThreads,
    threads,
    setThreads,
    threadsLoading,
    setThreadsLoading,
  } = useThreads();

  // 初始化历史会话列表
  useEffect(() => {
    if (typeof window === "undefined") return;

    setThreadsLoading(true);

    getThreads()
      .then(setThreads)
      .catch(console.error)
      .finally(() => setThreadsLoading(false));
  }, []);

  // 创建新会话
  const handleNewThread = () => {

    if (isLoading) return;

    // 退出技能商城
    void setView(null);

    // 继续使用原有的新建聊天逻辑
    onNewThread();

    // 移动端自动关闭侧边栏
    if (!isLargeScreen) {
      void setChatHistoryOpen(false);
    }

  };

  // 新建聊天按钮：桌面端和移动端共用
  const newThreadButton = (
    <Button
      type="button"
      variant="ghost"
      disabled={isLoading}
      onClick={handleNewThread}
      className="
        h-11 w-full
        justify-start gap-3
        rounded-lg px-3
        text-sm font-semibold
        bg-[#2d8176] text-white
        transition-colors duration-150
        hover:bg-[#399489] hover:text-white
      "
    >
      <SquarePen className="size-[18px] shrink-0" />

      <span>创建新聊天</span>
    </Button>
  );
  // 技能商城按钮：桌面端和移动端共用

// 打开技能商城
const handleOpenSkills = () => {

  void setView("skills");

  // 桌面端保持侧边栏打开
  // 移动端自动收起抽屉
  void setChatHistoryOpen(isLargeScreen);

};


// 技能商城按钮
const skillMarketButton = (
  <Button
    type="button"
    variant="ghost"
    aria-current={isSkillsView ? "page" : undefined}
    onClick={handleOpenSkills}
    className={`
      mt-2 h-11 w-full
      justify-start gap-3
      rounded-lg px-3
      text-sm font-medium
      text-[#d3e6e3]
      transition-colors duration-150
      hover:bg-[#2a5258] hover:text-white
      ${isSkillsView ? "bg-[#2a5258] text-white" : ""}
    `}
  >

    <Store className="size-[18px] shrink-0" />

    <span>插件商城</span>

  </Button>
);
  return (
    <>
      {/* ============================================= */}
      {/* 桌面端侧边栏                                  */}
      {/* ============================================= */}

      <div
        className="
          hidden h-screen w-[300px] shrink-0
          flex-col overflow-hidden
          ailab-sidebar border-r border-[#2b494e]
          lg:flex
        "
      >
        {/* 固定顶部区域 */}
        <div className="shrink-0 px-4 pt-5 pb-3">

          {/* 顶部品牌和折叠按钮 */}
          <div
            className="
              mb-7 flex items-center
              justify-between gap-3 px-1
            "
          >
            <AILabBrand />

            <Button
              type="button"
              variant="ghost"
              size="icon"
              title="收起侧边栏"
              aria-label="收起侧边栏"
              className="
                h-8 w-8 rounded-lg
                text-[#a5c0c0]
                hover:bg-[#2b5056]
                hover:text-white
              "
              onClick={() =>
                setChatHistoryOpen((p) => !p)
              }
            >
              {chatHistoryOpen ? (
                <PanelRightOpen className="size-[18px]" />
              ) : (
                <PanelRightClose className="size-[18px]" />
              )}
            </Button>
          </div>

          {/* 新建聊天入口 */}
          {newThreadButton}

          {skillMarketButton}

        </div>

        {/* 历史会话区域标题 */}
        <div className="shrink-0 px-5 pt-4 pb-3">
          <h2 className="text-[11px] font-medium tracking-wide text-[#8cafae]">
            历史会话
          </h2>
        </div>

        {/* 独立滚动的历史会话区域 */}
        <div className="min-h-0 flex-1 px-3 pb-5">
          {threadsLoading ? (
            <ThreadHistoryLoading />
          ) : threads.length === 0 ? (
            <div className="px-3 py-6 text-center text-sm text-[#8cafae]">
              暂无历史会话
            </div>
          ) : (
            <ThreadList threads={threads} />
          )}
        </div>
      </div>


      {/* ============================================= */}
      {/* 移动端侧边栏                                  */}
      {/* ============================================= */}

      <div className="lg:hidden">
        <Sheet
          open={!!chatHistoryOpen && !isLargeScreen}
          onOpenChange={(open) => {
            if (isLargeScreen) return;
            setChatHistoryOpen(open);
          }}
        >
          <SheetContent
            side="left"
            className="
              flex h-full flex-col
              gap-0 overflow-hidden
              ailab-sidebar
              lg:hidden
            "
          >
            <SheetHeader>
              <SheetTitle className="text-white"><AILabBrand /></SheetTitle>
            </SheetHeader>

            {/* 新建聊天入口 */}
            <div className="shrink-0 px-2 pt-4">
              {newThreadButton}

              {skillMarketButton}
            </div>

            {/* 历史会话标题 */}
            <div className="shrink-0 px-5 pt-6 pb-2">
              <h2 className="text-[11px] font-medium tracking-wide text-[#8cafae]">
                历史会话
              </h2>
            </div>

            {/* 历史会话列表 */}
            <div className="min-h-0 flex-1 overflow-hidden">
              {threadsLoading ? (
                <ThreadHistoryLoading />
              ) : threads.length === 0 ? (
                <div className="px-3 py-6 text-center text-sm text-[#8cafae]">
                  暂无历史会话
                </div>
              ) : (
                <ThreadList
                  threads={threads}
                  onThreadClick={() =>
                    setChatHistoryOpen(false)
                  }
                />
              )}
            </div>

          </SheetContent>
        </Sheet>
      </div>
    </>
  );
}
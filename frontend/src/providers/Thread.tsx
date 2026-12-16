import { validate } from "uuid";
import { getApiKey } from "@/lib/api-key";
import { resolveApiUrl } from "@/lib/resolve-api-url";
import { Thread } from "@langchain/langgraph-sdk";
import { useQueryState } from "nuqs";
import {
  createContext,
  useContext,
  ReactNode,
  useCallback,
  useState,
  Dispatch,
  SetStateAction,
} from "react";
import { createClient } from "./client";

interface ThreadContextType {
  getThreads: () => Promise<Thread[]>;

  // 新增：删除会话接口
  deleteThread: (threadId: string) => Promise<void>;

  threads: Thread[];
  setThreads: Dispatch<SetStateAction<Thread[]>>;
  threadsLoading: boolean;
  setThreadsLoading: Dispatch<SetStateAction<boolean>>;
}

const ThreadContext = createContext<ThreadContextType | undefined>(
  undefined
);

function getThreadSearchMetadata(
  assistantId: string,
): { graph_id: string } | { assistant_id: string } {
  if (validate(assistantId)) {
    return { assistant_id: assistantId };
  } else {
    return { graph_id: assistantId };
  }
}

export function ThreadProvider({ children }: { children: ReactNode }) {
  const envApiUrl: string | undefined =
    process.env.NEXT_PUBLIC_API_URL;

  const envAssistantId: string | undefined =
    process.env.NEXT_PUBLIC_ASSISTANT_ID;

  const envAuthScheme: string | undefined =
    process.env.NEXT_PUBLIC_AUTH_SCHEME;

  const [apiUrl] = useQueryState("apiUrl", {
    defaultValue: envApiUrl || "",
  });

  const [assistantId] = useQueryState("assistantId");

  const [authScheme] = useQueryState("authScheme", {
    defaultValue: envAuthScheme || "",
  });

  const [threads, setThreads] = useState<Thread[]>([]);
  const [threadsLoading, setThreadsLoading] = useState(false);

  // 查询会话列表
  const getThreads = useCallback(async (): Promise<Thread[]> => {
    const finalApiUrl = resolveApiUrl(apiUrl, envApiUrl);
    const resolvedAssistantId = assistantId || envAssistantId;

    if (!finalApiUrl || !resolvedAssistantId) return [];

    const client = createClient(
      finalApiUrl,
      getApiKey(finalApiUrl) ?? undefined,
      authScheme || undefined,
    );

    const threads = await client.threads.search({
      metadata: {
        ...getThreadSearchMetadata(resolvedAssistantId),
      },
      limit: 100,
    });

    return threads;
  }, [apiUrl, envApiUrl, assistantId, authScheme, envAssistantId]);

  // 新增：删除指定会话
  const deleteThread = useCallback(
    async (threadId: string): Promise<void> => {
      const finalApiUrl = resolveApiUrl(apiUrl, envApiUrl);

      if (!finalApiUrl) {
        throw new Error("未配置后端 API 地址");
      }

      const client = createClient(
        finalApiUrl,
        getApiKey(finalApiUrl) ?? undefined,
        authScheme || undefined,
      );

      // 1. 调用 LangGraph Server 删除会话
      await client.threads.delete(threadId);

      // 2. 后端删除成功后，更新前端会话列表
      setThreads((prev) =>
        prev.filter((thread) => thread.thread_id !== threadId)
      );
    },
    [apiUrl, envApiUrl, authScheme],
  );

  const value = {
    getThreads,
    deleteThread,
    threads,
    setThreads,
    threadsLoading,
    setThreadsLoading,
  };

  return (
    <ThreadContext.Provider value={value}>
      {children}
    </ThreadContext.Provider>
  );
}

export function useThreads() {
  const context = useContext(ThreadContext);

  if (context === undefined) {
    throw new Error("useThreads must be used within a ThreadProvider");
  }

  return context;
}
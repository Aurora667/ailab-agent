"use client";

import { useEffect, useState } from "react";

import type {
  CitationMap,
} from "../../components/thread/citations/types";

import {
  extractCitationMap,
  parseCitationText,
} from "../../components/thread/citations/citation-parser";

import {
  CitationChip,
} from "../../components/thread/citations/citation-chip";


// ============================================================
// 1. 测试配置
// ============================================================

const API_BASE_URL = "http://127.0.0.1:2025";

const THREAD_ID =
  "01a265bc-fb25-74c0-9a38-ee73b6ec9157";


// ============================================================
// 2. 使用真实历史引用编号
// ============================================================

const TEST_TEXTS = [
  {
    title: "一、训练集与测试集划分",

    content:
      "分类任务默认采用80%训练集和20%测试集，并使用分层抽样。[[Sab5214cea5f2_1]]",
  },

  {
    title: "二、防止数据泄漏",

    content:
      "防止数据泄漏的核心原则是先划分数据集，再在训练集上拟合预处理器，测试集保持独立。[[Sf7800d1f6aad_1,Sab5214cea5f2_1]]",
  },
];


// ============================================================
// 3. 测试页面
// ============================================================

export default function CitationTestPage() {

  const [citationMap, setCitationMap] =
    useState<CitationMap>({});

  const [loading, setLoading] =
    useState(true);

  const [error, setError] =
    useState("");

  const [messageCount, setMessageCount] =
    useState(0);


  // ----------------------------------------------------------
  // 4. 获取历史会话
  // ----------------------------------------------------------

  useEffect(() => {

    const controller = new AbortController();

    async function loadHistory() {

      try {

        const response = await fetch(
          `${API_BASE_URL}/threads/${THREAD_ID}/state`,
          {
            signal: controller.signal,
            cache: "no-store",
          }
        );

        if (!response.ok) {

          throw new Error(
            `HTTP ${response.status}`
          );
        }

        const state = await response.json();

        const messages = state.values?.messages;

        if (!Array.isArray(messages)) {

          throw new Error(
            "历史消息格式不正确"
          );
        }

        // 提取真实 Citation Artifact
        const citations =
          extractCitationMap(messages);

        setMessageCount(messages.length);

        setCitationMap(citations);

        // 浏览器控制台调试信息
        console.log(
          "History Messages:",
          messages
        );

        console.log(
          "Citation Map:",
          citations
        );

        console.log(
          "Citation Count:",
          Object.keys(citations).length
        );

      } catch (err) {

        if (!controller.signal.aborted) {

          setError(
            err instanceof Error
              ? err.message
              : String(err)
          );
        }

      } finally {

        if (!controller.signal.aborted) {

          setLoading(false);
        }
      }
    }

    loadHistory();

    return () => controller.abort();

  }, []);


  // ----------------------------------------------------------
  // 5. 将普通文本和引用分别渲染
  // ----------------------------------------------------------

  function renderCitationText(text: string) {

    const segments = parseCitationText(
      text,
      citationMap
    );

    return segments.map((segment, index) => {

      if (segment.type === "text") {

        return (
          <span key={index}>
            {segment.text}
          </span>
        );
      }

      return (
        <CitationChip
          key={index}
          documents={segment.documents}
          apiBaseUrl={API_BASE_URL}
        />
      );
    });
  }


  // ----------------------------------------------------------
  // 6. 页面 UI
  // ----------------------------------------------------------

  return (
    <main className="mx-auto max-w-3xl px-6 py-16">

      <h1 className="text-2xl font-semibold">
        AILab Citation Test
      </h1>

      <p className="mt-2 text-sm text-zinc-500">
        历史引用恢复与前端渲染测试
      </p>

      {/* 测试状态 */}

      <div
        className="
          mt-6 rounded-lg border
          border-zinc-200 p-4 text-sm
          dark:border-zinc-700
        "
      >

        <p>
          Thread ID: {THREAD_ID}
        </p>

        <p className="mt-2">
          Messages: {messageCount}
        </p>

        <p>
          Available Citations: {
            Object.keys(citationMap).length
          }
        </p>

        <p>
          Status: {
            loading
              ? "Loading..."
              : error
                ? "Failed"
                : "Loaded"
          }
        </p>

        {error && (
          <p className="mt-2 text-red-500">
            {error}
          </p>
        )}

      </div>

      {/* 引用组件测试 */}

      {!loading && !error && (

        <div className="mt-8 space-y-8">

          {TEST_TEXTS.map((item) => (

            <section key={item.title}>

              <h2 className="text-lg font-semibold">
                {item.title}
              </h2>

              <p className="mt-3 leading-8">

                {renderCitationText(
                  item.content
                )}

              </p>

            </section>

          ))}

        </div>

      )}

    </main>
  );
}
"use client";

import {
  memo,
  createContext,
  useContext,
  type ComponentPropsWithoutRef,
} from "react";

import {
  Streamdown,
  defaultRehypePlugins,
} from "streamdown";

import { code } from "@streamdown/code";
import { math } from "@streamdown/math";
import { cjk } from "@streamdown/cjk";

import type { CitationMap } from "./citations/types";

import {
  parseCitationIds,
  parseCitationText,
} from "./citations/citation-parser";

import { CitationChip } from "./citations/citation-chip";
import { CitationFigures } from "./citations/citation-popover";

import "katex/dist/katex.min.css";


// ============================================================
// 1. 组件参数
// ============================================================

interface StreamingMarkdownProps {
  content: string;

  isStreaming: boolean;

  citationMap?: CitationMap;

  apiBaseUrl?: string;
}


const EMPTY_CITATIONS: CitationMap = {};


// ============================================================
// 2. Citation Context
// ============================================================

interface CitationContextValue {
  citationMap: CitationMap;

  apiBaseUrl: string;

  isStreaming: boolean;
}


const CitationContext =
  createContext<CitationContextValue>({
    citationMap: EMPTY_CITATIONS,
    apiBaseUrl: "http://127.0.0.1:2025",
    isStreaming: false,
  });


// ============================================================
// 3. Markdown AST 节点结构
// ============================================================

interface AstNode {
  type: string;

  tagName?: string;

  value?: string;

  properties?: Record<string, unknown>;

  children?: AstNode[];
}


// 不应该解析引用的 HTML 节点
const EXCLUDED_TAGS = new Set([
  "code",
  "pre",
  "a",
  "math",
  "svg",
  "script",
  "style",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
]);


// ============================================================
// 4. 判断是否需要跳过当前节点
// ============================================================

function shouldSkipNode(
  node: AstNode
): boolean {

  if (
    node.tagName &&
    EXCLUDED_TAGS.has(node.tagName)
  ) {
    return true;
  }

  const className =
    node.properties?.className;

  const classes = Array.isArray(className)
    ? className.map(String)
    : typeof className === "string"
      ? className.split(/\s+/)
      : [];

  return classes.some(
    (name) =>
      name === "katex" ||
      name === "katex-display" ||
      name === "math-inline" ||
      name === "math-display" ||
      name === "language-math"
  );
}


// ============================================================
// 5. 将普通文本中的引用转换为 AST 节点
// ============================================================

function transformCitationText(
  text: string
): AstNode[] {

  const nodes: AstNode[] = [];

  const pattern =
    /\[\[(S[0-9a-f]{12}\\?_[1-9]\d*(?:\s*,\s*S[0-9a-f]{12}\\?_[1-9]\d*)*)\]\]|(?<!\[)\[(S[0-9a-f]{12}\\?_[1-9]\d*(?:\s*,\s*S[0-9a-f]{12}\\?_[1-9]\d*)*)\](?!\])/g;

  let lastIndex = 0;

  for (const match of text.matchAll(pattern)) {

    const startIndex = match.index;

    if (startIndex === undefined) {
      continue;
    }

    const raw = match[0];

    if (startIndex > lastIndex) {

      nodes.push({
        type: "text",
        value: text.slice(
          lastIndex,
          startIndex
        ),
      });
    }

    // 兼容双中括号与单中括号
    const citationBody =
      match[1] ?? match[2] ?? "";

    // 恢复被 Markdown 转义的下划线
    const normalizedBody =
      citationBody.replace(/\\_/g, "_");

    const ids = parseCitationIds(
      normalizedBody
    );

    if (ids.length > 0) {

      // 创建引用专用 span 节点
      nodes.push({
        type: "element",

        tagName: "span",

        properties: {
          dataAilabCitation: ids.join(","),
        },

        children: [
          {
            type: "text",
            value: raw,
          },
        ],
      });

    } else {

      // 普通双中括号文本不做特殊处理
      nodes.push({
        type: "text",
        value: raw,
      });
    }

    lastIndex =
      startIndex + raw.length;
  }


  // ----------------------------------------------------------
  // 处理剩余文本及未完成的流式引用
  // ----------------------------------------------------------

  const tail = text.slice(lastIndex);

  const pendingMatch = tail.match(
    /\[\[S[0-9a-f]{0,12}(?:\\?_\d*)?(?:,\s*(?:S[0-9a-f]{0,12}(?:\\?_\d*)?)?)*\]?$/
  );

  if (
    pendingMatch &&
    pendingMatch.index !== undefined
  ) {

    const before = tail.slice(
      0,
      pendingMatch.index
    );

    if (before) {
      nodes.push({
        type: "text",
        value: before,
      });
    }

    nodes.push({
      type: "element",

      tagName: "span",

      properties: {
        dataAilabPendingCitation: "true",
      },

      children: [
        {
          type: "text",
          value: pendingMatch[0],
        },
      ],
    });

  } else if (tail) {

    nodes.push({
      type: "text",
      value: tail,
    });
  }

  return nodes;
}


// ============================================================
// 6. Rehype Citation Plugin
// ============================================================

function rehypeAilabCitations() {

  return (tree: unknown) => {

    function walk(node: AstNode) {

      // 不处理代码、链接、公式等节点
      if (shouldSkipNode(node)) {
        return;
      }

      if (!node.children) {
        return;
      }

      const nextChildren: AstNode[] = [];

      for (const child of node.children) {

        if (
          child.type === "text" &&
          typeof child.value === "string"
        ) {

          if (child.value.includes("[")) {

            nextChildren.push(
              ...transformCitationText(
                child.value
              )
            );

          } else {

            nextChildren.push(child);
          }

        } else {

          walk(child);

          nextChildren.push(child);
        }
      }

      node.children = nextChildren;
    }

    walk(tree as AstNode);
  };
}


// ============================================================
// 7. Citation Span 渲染组件
// ============================================================

type CitationSpanProps =
  ComponentPropsWithoutRef<"span"> & {
    node?: {
      properties?: Record<string, unknown>;
    };
  };


function CitationSpan({
  node,
  children,
  ...props
}: CitationSpanProps) {

  const {
    citationMap,
    apiBaseUrl,
    isStreaming,
  } = useContext(CitationContext);

  const citationIds =
    node?.properties?.dataAilabCitation;

  const pending =
    node?.properties?.dataAilabPendingCitation;


  // ----------------------------------------------------------
  // 尚未生成完整的引用标记
  // ----------------------------------------------------------

  if (pending === "true") {

    // 流式过程中隐藏尚未完成的编号
    if (isStreaming) {
      return null;
    }

    // 最终仍不完整时保留原文，便于排查
    return (
      <span>
        {children}
      </span>
    );
  }


  // ----------------------------------------------------------
  // 完整 Citation 标记
  // ----------------------------------------------------------

  if (typeof citationIds === "string") {

    const segments = parseCitationText(
      `[[${citationIds}]]`,
      citationMap
    );

    const citation = segments.find(
      (segment) =>
        segment.type === "citation"
    );

    if (
      citation &&
      citation.type === "citation"
    ) {

      return (
        <>
          <CitationChip documents={citation.documents} apiBaseUrl={apiBaseUrl} />
          <CitationFigures documents={citation.documents} apiBaseUrl={apiBaseUrl} />
        </>
      );
    }

    // 引用编号已生成，但 Artifact 可能尚未到达
    if (isStreaming) {
      return null;
    }

    // 无法匹配真实证据，不生成虚假引用
    return (
      <span>
        {children}
      </span>
    );
  }


  // ----------------------------------------------------------
  // 普通 Markdown span，维持原有行为
  // ----------------------------------------------------------

  return (
    <span {...props}>
      {children}
    </span>
  );
}


// ============================================================
// 8. Streamdown 配置
// ============================================================

// 保留原有代码高亮、数学公式和中文支持
const plugins = {
  code,
  math,
  cjk,
};


// 保留 Streamdown 默认安全处理插件
// 在默认处理完成之后再转换 Citation 节点
const rehypePlugins = [
  ...Object.values(defaultRehypePlugins),
  rehypeAilabCitations,
];


// 注册自定义 span 渲染器
const components = {
  span: CitationSpan,
};


// ============================================================
// 9. Streaming Markdown 主组件
// ============================================================

export const StreamingMarkdown = memo(
  function StreamingMarkdown({
    content,
    isStreaming,
    citationMap = EMPTY_CITATIONS,
    apiBaseUrl = "http://127.0.0.1:2025",
  }: StreamingMarkdownProps) {

    return (

      <CitationContext.Provider
        value={{
          citationMap,
          apiBaseUrl,
          isStreaming,
        }}
      >

        <div className="min-w-0 w-full break-words">

          <Streamdown
            mode="streaming"
            isAnimating={isStreaming}
            parseIncompleteMarkdown={isStreaming}
            plugins={plugins}
            rehypePlugins={rehypePlugins}
            components={components}
            className="leading-7"
          >
            {content}
          </Streamdown>

        </div>

      </CitationContext.Provider>
    );
  }
);

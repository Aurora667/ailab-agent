"use client";

import { useEffect, useRef, useState } from "react";

import {
  Plug,
  Globe,
  Plus,
  X,
  Trash2,
  Loader2,
  RefreshCw,
  CheckCircle2,
} from "lucide-react";


// ==================================================
// 1. 数据结构
// ==================================================

interface ServerConfig {
  name: string;
  transport: string;
  url: string;
}

interface ParsedServer extends ServerConfig {
  approved: boolean;
}

interface MCPTool {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
}

interface Discovery {
  server: ServerConfig;
  tools: MCPTool[];
  discovery_ms: number;
  discovery_token: string;
  selectable_tools: string[];
}

interface InstalledServer {
  config: ServerConfig;
  enabled: boolean;
  allowed_tools: string[];
  selectable_tools: string[];
  tools: MCPTool[];
  installed_at: string;
  updated_at: string;
}


// ==================================================
// 2. 示例配置
// ==================================================

const EXAMPLE = JSON.stringify(
  {
    mcpServers: {
      "langchain-docs": {
        type: "http",
        url: "https://docs.langchain.com/mcp",
      },
    },
  },
  null,
  2,
);

const API = "/api/mcp-manager";


// ==================================================
// 3. 通用 API 请求
// ==================================================

async function apiRequest<T>(
  path = "",
  method = "GET",
  body?: unknown,
): Promise<T> {

  const response = await fetch(
    `${API}${path}`,
    {
      method,

      cache: "no-store",

      headers: body !== undefined
        ? { "Content-Type": "application/json" }
        : undefined,

      body: body !== undefined
        ? JSON.stringify(body)
        : undefined,
    },
  );

  const data = await response.json();

  if (!response.ok) {

    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "MCP 请求失败",
    );

  }

  return data as T;

}


// ==================================================
// 4. MCP 商城主组件
// ==================================================

export default function MCPMarketplace() {

  const dialogRef =
    useRef<HTMLDialogElement | null>(null);

  const deleteDialogRef =
    useRef<HTMLDialogElement | null>(null);

  const [servers, setServers] =
    useState<InstalledServer[]>([]);

  const [raw, setRaw] = useState("");

  const [parsed, setParsed] =
    useState<ParsedServer[]>([]);

  const [selectedIndex, setSelectedIndex] =
    useState(0);

  const [discovery, setDiscovery] =
    useState<Discovery | null>(null);

  const [allowed, setAllowed] =
    useState<string[]>([]);

  const [pendingDelete, setPendingDelete] =
    useState<string | null>(null);

  const [busy, setBusy] = useState("");

  const [loading, setLoading] = useState(true);

  const [error, setError] = useState("");

  const [dialogError, setDialogError] = useState("");

  const [notice, setNotice] = useState("");

  const selectedServer = parsed[selectedIndex];


  // ==================================================
  // 5. 加载已安装 MCP
  // ==================================================

  async function loadServers() {

    setLoading(true);
    setError("");

    try {

      const data = await apiRequest<{
        servers: InstalledServer[];
      }>();

      setServers(data.servers);

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setLoading(false);

    }

  }

  useEffect(() => {
    void loadServers();
  }, []);


  // ==================================================
  // 6. 打开安装窗口
  // ==================================================

  function openDialog() {

    setParsed([]);
    setSelectedIndex(0);
    setDiscovery(null);
    setAllowed([]);
    setDialogError("");

    dialogRef.current?.showModal();

  }

  function changeConfig(value: string) {

    setRaw(value);
    setParsed([]);
    setSelectedIndex(0);
    setDiscovery(null);
    setAllowed([]);
    setDialogError("");

  }


  // ==================================================
  // 7. 解析 JSON 配置
  // ==================================================

  async function parseConfig() {

    if (busy || !raw.trim()) return;

    setBusy("parse");
    setDialogError("");
    setParsed([]);
    setDiscovery(null);
    setAllowed([]);

    try {

      const data = await apiRequest<{
        servers: ParsedServer[];
      }>(
        "?action=parse",
        "POST",
        { content: raw },
      );

      setParsed(data.servers);
      setSelectedIndex(0);

    } catch (err) {

      setDialogError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setBusy("");

    }

  }


  // ==================================================
  // 8. 测试远程 MCP 连接
  // ==================================================

  async function discoverTools() {

    if (
      busy ||
      !selectedServer ||
      !selectedServer.approved
    ) return;

    setBusy("discover");
    setDialogError("");
    setDiscovery(null);
    setAllowed([]);

    try {

      const result = await apiRequest<Discovery>(
        "?action=discover",
        "POST",
        {
          name: selectedServer.name,
          transport: selectedServer.transport,
          url: selectedServer.url,
        },
      );

      setDiscovery(result);

      // 默认不自动授权
      // 由用户亲自选择需要开放的工具
      setAllowed([]);

    } catch (err) {

      setDialogError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setBusy("");

    }

  }


  // ==================================================
  // 9. 选择待授权工具
  // ==================================================

  function toggleAllowed(name: string) {

    setAllowed(previous =>

      previous.includes(name)

        ? previous.filter(item => item !== name)

        : [...previous, name],

    );

  }


  // ==================================================
  // 10. 确认安装
  // ==================================================

  async function installMCP() {

    if (
      busy ||
      !discovery ||
      allowed.length === 0
    ) return;

    setBusy("install");
    setDialogError("");
    setNotice("");

    try {

      await apiRequest(
        "?action=install",
        "POST",
        {
          discovery_token:
            discovery.discovery_token,

          allowed_tools: allowed,
        },
      );

      setNotice(
        `MCP ${discovery.server.name} 安装成功。`,
      );

      dialogRef.current?.close();

      setRaw("");
      setParsed([]);
      setDiscovery(null);
      setAllowed([]);

      await loadServers();

    } catch (err) {

      setDialogError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setBusy("");

    }

  }


  // ==================================================
  // 11. 修改已安装服务
  // ==================================================

  async function updateMCP(
    name: string,
    changes: {
      enabled?: boolean;
      allowed_tools?: string[];
    },
  ) {

    if (busy) return;

    setBusy(`update:${name}`);
    setError("");
    setNotice("");

    try {

      const data = await apiRequest<{
        server: InstalledServer;
      }>(
        `?name=${encodeURIComponent(name)}`,
        "PATCH",
        changes,
      );

      setServers(previous =>
        previous.map(server =>
          server.config.name === name
            ? data.server
            : server,
        ),
      );

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setBusy("");

    }

  }


  // ==================================================
  // 12. 删除 MCP
  // ==================================================

  function requestDelete(name: string) {

    if (busy) return;

    setPendingDelete(name);

    deleteDialogRef.current?.showModal();

  }

  function cancelDelete() {

    deleteDialogRef.current?.close();

    setPendingDelete(null);

  }

  async function confirmDelete() {

    if (!pendingDelete || busy) return;

    const name = pendingDelete;

    cancelDelete();

    setBusy(`delete:${name}`);
    setError("");
    setNotice("");

    try {

      await apiRequest(
        `?name=${encodeURIComponent(name)}`,
        "DELETE",
      );

      setNotice(`MCP ${name} 已删除。`);

      await loadServers();

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : String(err),
      );

    } finally {

      setBusy("");

    }

  }


  // ==================================================
  // 13. 页面渲染
  // ==================================================

  return (

    <main className="w-full bg-[#fafafa] text-gray-900">

      <div className="mx-auto max-w-5xl px-6 pb-10 pt-6">



        {/* 状态概览 */}

        <div className="mb-6 grid grid-cols-2 gap-4">

          <div className="rounded-xl border bg-white p-5">

            <p className="text-sm text-gray-500">
              已安装 MCP
            </p>

            <p className="mt-2 text-3xl font-semibold">

              {loading || error ? "—" : servers.length}

            </p>

          </div>

          <div className="rounded-xl border bg-white p-5">

            <p className="text-sm text-gray-500">
              连接机制
            </p>

            <p className="mt-3 text-xl font-semibold">
              按需连接
            </p>

          </div>

        </div>


        {/* 统一添加大窗格 */}

        <button

          type="button"

          disabled={Boolean(busy)}

          onClick={openDialog}

          className="
            flex w-full cursor-pointer flex-col
            items-center rounded-2xl border-2
            border-dashed border-gray-300
            bg-white px-6 py-12
            transition-colors
            hover:border-gray-400 hover:bg-gray-50
            disabled:opacity-50
          "

        >

          <Plug className="mb-5 size-10 text-gray-400" />

          <span className="text-base font-semibold">

            添加 MCP 服务

          </span>

          <span className="mt-3 text-sm text-gray-500">

            点击粘贴 MCP JSON 配置

          </span>

          <span className="mt-4 text-xs text-gray-400">

            Remote MCP · Streamable HTTP

          </span>

        </button>


        {/* 已安装服务标题 */}

        <div className="mb-4 mt-10 flex items-center justify-between">

          <h2 className="text-lg font-semibold">

            已安装服务

          </h2>

          <button
            type="button"
            title="刷新 MCP 列表"
            aria-label="刷新 MCP 列表"
            disabled={loading || Boolean(busy)}
            onClick={() => void loadServers()}
            className="rounded-lg p-2 hover:bg-gray-100 disabled:opacity-50"
          >

            <RefreshCw
              className={`size-4 ${loading ? "animate-spin" : ""}`}
            />

          </button>

        </div>


        {/* 操作提示 */}

        {error && (

          <p role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">

            {error}

          </p>

        )}

        {notice && (

          <div role="status" className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">

            <CheckCircle2 className="size-4" />

            {notice}

          </div>

        )}

        {loading && (

          <div className="flex justify-center p-8">

            <Loader2 className="size-6 animate-spin text-gray-400" />

          </div>

        )}

        {!loading && !error && servers.length === 0 && (

          <div className="rounded-xl border bg-white p-10 text-center text-sm text-gray-500">

            暂无已安装 MCP，请添加你的第一个远程服务。

          </div>

        )}


        {/* 已安装 MCP 卡片 */}

        <div className="grid gap-4 md:grid-cols-2">

          {servers.map(server => (

            <article
              key={server.config.name}
              className="rounded-xl border bg-white p-5"
            >

              <div className="flex items-start gap-3">

                <div className="rounded-xl bg-gray-100 p-3">

                  <Globe className="size-5" />

                </div>

                <div className="min-w-0 flex-1">

                  <h3 className="break-all font-semibold">

                    {server.config.name}

                  </h3>

                  <p className="mt-1 text-xs text-gray-400">

                    Remote MCP · Streamable HTTP

                  </p>

                </div>

                <button
                  type="button"
                  title="删除 MCP"
                  aria-label={`删除 ${server.config.name}`}
                  disabled={Boolean(busy)}
                  onClick={() =>
                    requestDelete(server.config.name)
                  }
                  className="rounded-lg p-2 text-gray-400 hover:bg-red-50 hover:text-red-600"
                >

                  {busy === `delete:${server.config.name}`

                    ? <Loader2 className="size-4 animate-spin" />

                    : <Trash2 className="size-4" />

                  }

                </button>

              </div>

              <p className="mt-4 break-all text-xs text-gray-500">

                {server.config.url}

              </p>


              {/* 服务级启用开关 */}

              <div className="mt-5 flex items-center justify-between border-t pt-4">

                <span className="text-sm font-medium">

                  启用服务

                </span>

                <button

                  type="button"

                  role="switch"

                  aria-label="启用 MCP 服务"

                  aria-checked={server.enabled}

                  disabled={Boolean(busy)}

                  onClick={() =>

                    void updateMCP(
                      server.config.name,
                      { enabled: !server.enabled },
                    )

                  }

                  className={`
                    flex h-6 w-11 items-center
                    rounded-full p-1 transition-colors

                    ${server.enabled
                      ? "bg-emerald-500 justify-end"
                      : "bg-gray-300 justify-start"}
                  `}

                >

                  <span className="size-4 rounded-full bg-white shadow-sm" />

                </button>

              </div>


              {/* Tool 级授权 */}

              <details className="mt-4">

                <summary className="cursor-pointer text-sm font-medium">

                  工具权限（{server.allowed_tools.length}/{server.tools.length}）

                </summary>

                <div className="mt-3 space-y-2">

                  {server.tools.map(tool => {

                    const selectable =
                      server.selectable_tools.includes(tool.name);

                    const checked =
                      server.allowed_tools.includes(tool.name);

                    return (

                      <label
                        key={tool.name}
                        className="flex items-start gap-3 rounded-lg border p-3"
                      >

                        <input

                          type="checkbox"

                          checked={checked}

                          disabled={
                            !selectable || Boolean(busy)
                          }

                          onChange={() => {

                            const next = checked

                              ? server.allowed_tools.filter(
                                  name => name !== tool.name,
                                )

                              : [
                                  ...server.allowed_tools,
                                  tool.name,
                                ];

                            void updateMCP(
                              server.config.name,
                              { allowed_tools: next },
                            );

                          }}

                          className="mt-1 accent-gray-900"

                        />

                        <div className="min-w-0 flex-1">

                          <p className="break-all text-xs font-medium">

                            {tool.name}

                          </p>

                          {!selectable && (

                            <p className="mt-1 text-xs text-gray-400">

                              当前未开放授权

                            </p>

                          )}

                        </div>

                      </label>

                    );

                  })}

                </div>

              </details>


              <div className="mt-5 flex items-center justify-between border-t pt-4">

                <span className={`text-xs ${
                  server.enabled
                    ? "text-emerald-600"
                    : "text-gray-400"
                }`}>

                  {server.enabled ? "已启用" : "已停用"}

                </span>

                <span className="text-xs text-gray-400">

                  Stateless Session

                </span>

              </div>

            </article>

          ))}

        </div>


        <footer className="mt-12 border-t py-5 text-center text-xs text-gray-400">

          AILab Agent · MCP Management

        </footer>

      </div>


      {/* ================================================= */}
      {/* MCP 安装弹窗 */}
      {/* ================================================= */}

      <dialog

        ref={dialogRef}

        aria-label="添加 MCP 服务"

        onCancel={event => {

          if (busy) event.preventDefault();

        }}

        className="
          fixed inset-0 m-auto
          max-h-[85dvh] w-[92vw] max-w-2xl
          overflow-y-auto rounded-2xl border
          bg-white p-0 text-gray-900 shadow-2xl
          backdrop:bg-black/30
          backdrop:backdrop-blur-sm
        "

      >

        <div className="p-6">

          <div className="flex items-start justify-between">

            <div>

              <h2 className="text-xl font-semibold">

                添加 MCP 服务

              </h2>

              <p className="mt-2 text-sm text-gray-500">

                粘贴第三方服务提供的 MCP JSON 配置。

              </p>

            </div>

            <button
              type="button"
              aria-label="关闭安装窗口"
              disabled={Boolean(busy)}
              onClick={() => dialogRef.current?.close()}
              className="rounded-lg p-2 text-gray-400 hover:bg-gray-100"
            >

              <X className="size-5" />

            </button>

          </div>


          {/* JSON 编辑区域 */}

          <div className="mb-3 mt-6 flex items-center justify-between">

            <span className="text-sm font-medium">

              MCP JSON 配置

            </span>

            <div className="flex gap-2">

              <button
                type="button"
                disabled={Boolean(busy)}
                onClick={() => changeConfig(EXAMPLE)}
                className="rounded-md border px-3 py-1 text-xs hover:bg-gray-50"
              >

                填入示例

              </button>

              <button
                type="button"
                disabled={Boolean(busy)}
                onClick={() => changeConfig("")}
                className="rounded-md border px-3 py-1 text-xs hover:bg-gray-50"
              >

                清空

              </button>

            </div>

          </div>

          <textarea

            value={raw}

            disabled={Boolean(busy)}

            onChange={event =>
              changeConfig(event.target.value)
            }

            spellCheck={false}

            rows={12}

            placeholder="请粘贴完整 MCP Server JSON 配置..."

            className="
              w-full resize-y rounded-xl border
              bg-gray-50 p-4 font-mono
              text-sm leading-6 outline-none
              focus:border-gray-500
            "

          />

          <div className="mt-3 flex items-center justify-between">

            <span className="text-xs text-gray-400">

              支持 mcpServers、servers 配置格式

            </span>

            <button
              type="button"
              disabled={Boolean(busy) || !raw.trim()}
              onClick={() => void parseConfig()}
              className="rounded-lg border px-4 py-2 text-sm hover:bg-gray-50 disabled:opacity-50"
            >

              {busy === "parse"
                ? "正在解析..."
                : "解析配置"}

            </button>

          </div>


          {/* 解析结果 */}

          {selectedServer && (

            <section className="mt-6 rounded-xl border p-4">

              <h3 className="mb-4 text-sm font-semibold">

                配置解析结果

              </h3>

              {parsed.length > 1 && (

                <select

                  value={selectedIndex}

                  disabled={Boolean(busy)}

                  onChange={event => {

                    setSelectedIndex(
                      Number(event.target.value),
                    );

                    setDiscovery(null);
                    setAllowed([]);
                    setDialogError("");

                  }}

                  className="mb-4 w-full rounded-lg border p-2 text-sm"

                >

                  {parsed.map((server, index) => (

                    <option
                      key={server.name}
                      value={index}
                    >

                      {server.name}

                    </option>

                  ))}

                </select>

              )}

              <p className="text-xs text-gray-500">
                服务名称
              </p>

              <p className="mt-1 font-medium">

                {selectedServer.name}

              </p>

              <p className="mt-3 text-xs text-gray-500">
                Server URL
              </p>

              <p className="mt-1 break-all text-sm">

                {selectedServer.url}

              </p>

              <p className="mt-3 text-xs text-gray-500">
                传输协议
              </p>

              <p className="mt-1 text-sm">

                Streamable HTTP

              </p>

              {!selectedServer.approved && (

                <p className="mt-4 text-sm text-amber-700">

                  该服务地址尚未获得管理员授权。

                </p>

              )}

              <button

                type="button"

                disabled={
                  Boolean(busy) ||
                  !selectedServer.approved
                }

                onClick={() => void discoverTools()}

                className="
                  mt-5 inline-flex items-center gap-2
                  rounded-lg bg-gray-900
                  px-4 py-2 text-sm text-white
                  disabled:opacity-50
                "

              >

                {busy === "discover" && (

                  <Loader2 className="size-4 animate-spin" />

                )}

                {busy === "discover"
                  ? "正在测试远程连接..."
                  : "测试连接"}

              </button>

            </section>

          )}


          {/* 连接成功后的工具清单 */}

          {discovery && (

            <section className="mt-6">

              <div className="mb-3 flex items-center justify-between">

                <h3 className="text-sm font-semibold">

                  远程工具授权

                </h3>

                <span className="text-xs text-emerald-600">

                  发现 {discovery.tools.length} 个工具 ·{" "}

                  {(discovery.discovery_ms / 1000).toFixed(2)}s

                </span>

              </div>

              <div className="space-y-3">

                {discovery.tools.map(tool => {

                  const selectable =
                    discovery.selectable_tools.includes(tool.name);

                  return (

                    <div
                      key={tool.name}
                      className="rounded-xl border p-4"
                    >

                      <label className="flex items-start gap-3">

                        <input

                          type="checkbox"

                          checked={allowed.includes(tool.name)}

                          disabled={
                            !selectable || Boolean(busy)
                          }

                          onChange={() =>
                            toggleAllowed(tool.name)
                          }

                          className="mt-1 accent-gray-900"

                        />

                        <div className="min-w-0 flex-1">

                          <p className="break-all text-sm font-medium">

                            {tool.name}

                          </p>

                          <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-gray-500">

                            {tool.description}

                          </p>

                          {!selectable && (

                            <p className="mt-2 text-xs text-amber-700">

                              当前工具未经授权审核，暂不可启用。

                            </p>

                          )}

                        </div>

                      </label>

                      <details className="mt-3">

                        <summary className="cursor-pointer text-xs text-gray-500">

                          查看 Input Schema

                        </summary>

                        <pre className="mt-2 max-h-56 overflow-auto rounded-lg bg-gray-50 p-3 text-xs">

                          {JSON.stringify(
                            tool.input_schema,
                            null,
                            2,
                          )}

                        </pre>

                      </details>

                    </div>

                  );

                })}

              </div>

            </section>

          )}


          {dialogError && (

            <p role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">

              {dialogError}

            </p>

          )}


          {/* 安装确认 */}

          <div className="mt-6 flex items-center justify-between gap-3 border-t pt-5">

            <span className="text-xs text-gray-500">

              已授权 {allowed.length} 个工具

            </span>

            <div className="flex gap-2">

              <button

                type="button"

                disabled={Boolean(busy)}

                onClick={() =>
                  dialogRef.current?.close()
                }

                className="rounded-lg border px-4 py-2 text-sm"

              >

                取消

              </button>

              <button

                type="button"

                disabled={
                  Boolean(busy) ||
                  !discovery ||
                  allowed.length === 0
                }

                onClick={() => void installMCP()}

                className="
                  inline-flex items-center gap-2
                  rounded-lg bg-gray-900
                  px-4 py-2 text-sm text-white
                  disabled:opacity-50
                "

              >

                {busy === "install"

                  ? <Loader2 className="size-4 animate-spin" />

                  : <Plus className="size-4" />

                }

                确认安装

              </button>

            </div>

          </div>

        </div>

      </dialog>


      {/* ================================================= */}
      {/* MCP 删除确认弹窗 */}
      {/* ================================================= */}

      <dialog

        ref={deleteDialogRef}

        aria-label="删除 MCP 服务"

        onCancel={event => {

          event.preventDefault();

          cancelDelete();

        }}

        className="
          fixed inset-0 m-auto
          w-[92vw] max-w-md rounded-2xl
          border bg-white p-6 shadow-2xl
          backdrop:bg-black/30
          backdrop:backdrop-blur-sm
        "

      >

        <div className="mb-4 inline-flex rounded-xl bg-red-50 p-3">

          <Trash2 className="size-6 text-red-600" />

        </div>

        <h2 className="text-xl font-semibold">

          删除 MCP 服务

        </h2>

        <p className="mt-4 break-all text-sm font-medium">

          {pendingDelete}

        </p>

        <p className="mt-3 text-sm leading-relaxed text-gray-500">

          此操作将移除服务配置及本地工具缓存，
          不会删除第三方远程服务器。

        </p>

        <div className="mt-6 flex justify-end gap-3 border-t pt-5">

          <button
            type="button"
            autoFocus
            onClick={cancelDelete}
            className="rounded-lg border px-4 py-2 text-sm"
          >

            取消

          </button>

          <button
            type="button"
            onClick={() => void confirmDelete()}
            className="rounded-lg bg-red-600 px-4 py-2 text-sm text-white hover:bg-red-700"
          >

            确认删除

          </button>

        </div>

      </dialog>

    </main>

  );

}
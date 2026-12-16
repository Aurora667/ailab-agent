"use client";

import { useRef, useState } from "react";
import type { DragEvent } from "react";

import {
  UploadCloud,
  FolderOpen,
  FileArchive,
  FileText,
  Loader2,
  CheckCircle2,
  X,
} from "lucide-react";


type SkillKind = "md" | "folder" | "zip";

interface Props {
  onInstalled: () => void | Promise<void>;
}

interface UploadEntry {
  file: File;
  path: string;
}

interface SkillSelection {
  kind: SkillKind;
  entries: UploadEntry[];
  preview: string;
}


const MAX_PACKAGE_BYTES = 5 * 1024 * 1024;
const MAX_RESOURCE_BYTES = 256 * 1024;
const MAX_PACKAGE_FILES = 100;

const KIND_LABELS: Record<SkillKind, string> = {
  md: "Markdown 单文件技能",
  folder: "完整技能文件夹",
  zip: "ZIP 技能包",
};


// ==================================================
// 1. 递归读取拖拽的文件夹
// ==================================================

async function readDroppedDirectory(
  root: FileSystemDirectoryEntry,
): Promise<UploadEntry[]> {

  const results: UploadEntry[] = [];

  let totalBytes = 0;
  let visited = 0;

  async function walk(
    entry: FileSystemEntry,
    parent = "",
    depth = 1,
  ): Promise<void> {

    visited++;

    if (visited > 200 || depth > 10) {
      throw new Error("技能目录结构过于复杂。");
    }

    const path = parent
      ? `${parent}/${entry.name}`
      : entry.name;

    // 普通文件
    if (entry.isFile) {

      const file = await new Promise<File>(
        (resolve, reject) => {

          (entry as FileSystemFileEntry).file(
            resolve,
            reject,
          );

        }
      );

      if (results.length >= MAX_PACKAGE_FILES) {
        throw new Error("技能包最多支持 100 个文件。");
      }

      if (file.size > MAX_RESOURCE_BYTES) {
        throw new Error(`文件超过 256 KB：${path}`);
      }

      totalBytes += file.size;

      if (totalBytes > MAX_PACKAGE_BYTES) {
        throw new Error("技能包不能超过 5 MB。");
      }

      results.push({
        file,
        path,
      });

      return;
    }

    // 文件夹
    if (entry.isDirectory) {

      const reader = (
        entry as FileSystemDirectoryEntry
      ).createReader();

      // 必须持续读取，直到返回空数组
      while (true) {

        const batch =
          await new Promise<FileSystemEntry[]>(
            (resolve, reject) => {
              reader.readEntries(resolve, reject);
            }
          );

        if (batch.length === 0) break;

        for (const child of batch) {

          await walk(
            child,
            path,
            depth + 1,
          );

        }

      }

      return;
    }

    throw new Error(`无法识别文件系统条目：${path}`);

  }

  await walk(root);

  return results;
}


// ==================================================
// 2. 统一技能导入组件
// ==================================================

export default function SkillPackageImport({
  onInstalled,
}: Props) {

  const fileInputRef =
    useRef<HTMLInputElement | null>(null);

  const folderInputRef =
    useRef<HTMLInputElement | null>(null);

  const busyRef = useRef(false);

  const [selection, setSelection] =
    useState<SkillSelection | null>(null);

  const [reading, setReading] = useState(false);

  const [installing, setInstalling] = useState(false);

  const [dragging, setDragging] = useState(false);

  const [error, setError] = useState("");

  const [notice, setNotice] = useState("");

  const busy = reading || installing;


  // ==================================================
  // 3. 自动识别技能类型
  // ==================================================

  async function prepareSelection(
    entries: UploadEntry[],
    isFolder = false,
  ): Promise<SkillSelection> {

    if (entries.length === 0) {
      throw new Error("没有读取到任何文件。");
    }

    const totalBytes = entries.reduce(
      (sum, item) => sum + item.file.size,
      0,
    );

    if (totalBytes > MAX_PACKAGE_BYTES) {
      throw new Error("技能包不能超过 5 MB。");
    }

    let kind: SkillKind;

    let preview = "";


    // ----------------------------------------------
    // 文件夹模式
    // ----------------------------------------------

    if (isFolder) {

      kind = "folder";

      if (entries.length > MAX_PACKAGE_FILES) {
        throw new Error("技能包最多支持 100 个文件。");
      }

      for (const item of entries) {

        if (item.file.size > MAX_RESOURCE_BYTES) {

          throw new Error(
            `单个资源不能超过 256 KB：${item.path}`
          );

        }

      }

      const skillFiles = entries.filter(
        item => item.path.split("/").at(-1) === "SKILL.md"
      );

      if (skillFiles.length !== 1) {

        throw new Error(
          "技能目录必须包含唯一的 SKILL.md。"
        );

      }

      const skillFile = skillFiles[0];

      if (skillFile.path.split("/").length !== 2) {

        throw new Error(
          "请选择直接包含 SKILL.md 的技能根目录。"
        );

      }

      preview = (
        await skillFile.file.text()
      ).trimStart();


    // ----------------------------------------------
    // 单文件模式：自动识别 MD 或 ZIP
    // ----------------------------------------------

    } else {

      if (entries.length !== 1) {

        throw new Error(
          "每次只能导入一个 MD、ZIP 或完整技能文件夹。"
        );

      }

      const file = entries[0].file;

      const name = file.name.toLowerCase();

      if (name.endsWith(".md")) {

        kind = "md";

        if (file.size > MAX_RESOURCE_BYTES) {
          throw new Error("MD 文件不能超过 256 KB。");
        }

        preview = (
          await file.text()
        ).trimStart();

      } else if (name.endsWith(".zip")) {

        kind = "zip";

        if (file.size === 0) {
          throw new Error("ZIP 文件不能为空。");
        }

      } else {

        throw new Error(
          "不支持该文件类型，请上传 MD、ZIP 或技能文件夹。"
        );

      }

    }

    // 基础入口文件校验
    if (kind !== "zip") {

      if (!preview) {
        throw new Error("SKILL.md 不能为空。");
      }

      if (preview.split(/\r?\n/, 1)[0].trim() !== "---") {

        throw new Error(
          "技能文件必须包含 YAML Frontmatter。"
        );

      }

    }

    return {
      kind,
      entries,
      preview,
    };

  }


  // ==================================================
  // 4. 统一处理用户选择的内容
  // ==================================================

  async function processSelection(
    readEntries: () => Promise<UploadEntry[]>,
    isFolder = false,
  ) {

    if (busyRef.current) return;

    busyRef.current = true;

    setReading(true);
    setSelection(null);
    setError("");
    setNotice("");

    try {

      const entries = await readEntries();

      const result = await prepareSelection(
        entries,
        isFolder,
      );

      setSelection(result);

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : String(err)
      );

    } finally {

      busyRef.current = false;

      setReading(false);

    }

  }


  // ==================================================
  // 5. 处理拖拽上传
  // ==================================================

  function handleDrop(
    event: DragEvent<HTMLDivElement>,
  ) {

    event.preventDefault();

    event.stopPropagation();

    setDragging(false);

    if (busyRef.current) return;

    // 必须在 drop 事件中同步获取文件系统条目
    const items = Array.from(
      event.dataTransfer.items
    ).filter(
      item => item.kind === "file"
    );

    const entries = items.map(
      item => item.webkitGetAsEntry?.() ?? null
    );

    const fallbackFiles = Array.from(
      event.dataTransfer.files
    );

    // 当前版本每次只安装一个技能
    if (items.length > 1) {

      void processSelection(async () => {

        throw new Error(
          "请一次拖入一个文件或一个完整技能文件夹。"
        );

      });

      return;
    }

    const rootEntry = entries[0];

    // ----------------------------------------------
    // 拖入整个文件夹
    // ----------------------------------------------

    if (rootEntry?.isDirectory) {

      void processSelection(

        () => readDroppedDirectory(
          rootEntry as FileSystemDirectoryEntry
        ),

        true,

      );

      return;

    }

    // ----------------------------------------------
    // 拖入普通 MD 或 ZIP 文件
    // ----------------------------------------------

    void processSelection(async () => {

      if (fallbackFiles.length !== 1) {

        throw new Error(
          "请拖入单个 MD、ZIP 或技能文件夹。"
        );

      }

      const file = fallbackFiles[0];

      return [
        {
          file,
          path: file.name,
        },
      ];

    });

  }


  // ==================================================
  // 6. 统一安装逻辑
  // ==================================================

  async function installSkill() {

    if (!selection || busyRef.current) return;

    busyRef.current = true;

    setInstalling(true);
    setError("");
    setNotice("");

    try {

      let response: Response;


      // ------------------------------------------
      // MD：复用原有 JSON 接口
      // ------------------------------------------

      if (selection.kind === "md") {

        response = await fetch("/api/skills", {

          method: "POST",

          headers: {
            "Content-Type": "application/json",
          },

          body: JSON.stringify({
            content: selection.preview,
          }),

        });


      // ------------------------------------------
      // 文件夹 / ZIP：复用 Multipart 接口
      // ------------------------------------------

      } else {

        const formData = new FormData();

        formData.append(
          "kind",
          selection.kind,
        );

        if (selection.kind === "folder") {

          formData.append(

            "paths",

            JSON.stringify(
              selection.entries.map(
                item => item.path
              )
            ),

          );

        }

        for (const item of selection.entries) {

          formData.append(
            "files",
            item.file,
            item.file.name,
          );

        }

        response = await fetch("/api/skills", {

          method: "POST",

          body: formData,

        });

      }

      const data = await response.json();

      if (!response.ok) {

        throw new Error(

          response.status === 409

            ? "该技能已经安装，请勿重复导入。"

            : typeof data.detail === "string"

              ? data.detail

              : "技能安装失败"

        );

      }

      const fileCount =
        data.skill.file_count ?? 1;

      setNotice(
        `技能 ${data.skill.name} 安装成功，共 ${fileCount} 个文件。请创建新聊天使用。`
      );

      setSelection(null);

      // 安装完成，刷新父组件中的技能列表
      try {

        await onInstalled();

      } catch {

        setError(
          "技能已安装，但列表刷新失败，请手动刷新。"
        );

      }

    } catch (err) {

      setError(
        err instanceof Error
          ? err.message
          : String(err)
      );

    } finally {

      busyRef.current = false;

      setInstalling(false);

    }

  }


  // ==================================================
  // 7. 页面渲染
  // ==================================================

  return (

    <section>

      {/* ======================================= */}
      {/* 隐藏的文件选择器 */}
      {/* ======================================= */}

      <input

        ref={fileInputRef}

        type="file"

        accept=".md,.zip"

        className="hidden"

        disabled={busy}

        onChange={(event) => {

          const file =
            event.currentTarget.files?.[0];

          event.currentTarget.value = "";

          if (!file) return;

          void processSelection(async () => [
            {
              file,
              path: file.name,
            },
          ]);

        }}

      />


      {/* ======================================= */}
      {/* 隐藏的文件夹选择器 */}
      {/* ======================================= */}

      {/* 隐藏的文件夹选择器 */}

      <input

        ref={(element) => {

          folderInputRef.current = element;

          if (element) {

            // 明确设置为目录选择器
            element.webkitdirectory = true;

            element.setAttribute(
              "webkitdirectory",
              ""
            );

          }

        }}

        type="file"

        className="hidden"

        disabled={busy}

        onChange={(event) => {

          const files = Array.from(
            event.currentTarget.files ?? []
          );

          event.currentTarget.value = "";

          if (!files.length) return;

          // 调试：观察浏览器返回的文件相对路径
          console.log(
            "Selected skill folder:",
            files.map(file => file.webkitRelativePath)
          );

          void processSelection(

            async () => files.map(file => ({

              file,

              path: file.webkitRelativePath,

            })),

            true,

          );

        }}

      />


      {/* ======================================= */}
      {/* 统一拖拽上传区域 */}
      {/* ======================================= */}

      <div

        onDragOver={(event) => {

          event.preventDefault();

          event.dataTransfer.dropEffect =
            busy ? "none" : "copy";

          if (!busy) {
            setDragging(true);
          }

        }}

        onDragLeave={(event) => {

          if (
            !event.currentTarget.contains(
              event.relatedTarget as Node | null
            )
          ) {

            setDragging(false);

          }

        }}

        onDrop={handleDrop}

        className={`
          overflow-hidden rounded-2xl border-2
          border-dashed transition-all duration-200
          ${
            dragging
              ? "border-blue-400 bg-blue-50"
              : "border-gray-300 bg-white hover:bg-gray-50"
          }
        `}

      >

        {/* 点击主区域即可上传 MD / ZIP */}

        <button

          type="button"

          disabled={busy}

          onClick={() => {

            const input = folderInputRef.current;

            if (!input || busyRef.current) return;

            // 在打开选择窗口之前再次确保目录模式
            input.webkitdirectory = true;

            input.setAttribute(
              "webkitdirectory",
              ""
            );

            // 调试目录选择模式
            console.log(
              "Directory picker enabled:",
              input.webkitdirectory
            );

            input.click();

          }}

          className="flex w-full flex-col items-center px-6 pb-4 pt-10 disabled:opacity-60"

        >

          {reading ? (

            <Loader2 className="mb-4 size-10 animate-spin text-gray-400" />

          ) : (

            <UploadCloud
              className={`
                mb-4 size-10
                ${
                  dragging
                    ? "text-blue-500"
                    : "text-gray-400"
                }
              `}
            />

          )}

          <span className="text-base font-semibold">

            {reading

              ? "正在读取技能..."

              : dragging

                ? "松开鼠标即可导入"

                : "导入自定义 Skill"

            }

          </span>

          <span className="mt-2 text-sm text-gray-500">

            点击上传，或拖拽文件、文件夹至此

          </span>

          <span className="mt-2 text-xs text-gray-400">

            支持 Markdown、技能文件夹、ZIP 压缩包

          </span>

          <span className="mt-5 rounded-lg border bg-white px-4 py-2 text-sm font-medium">

            选择 MD / ZIP 文件

          </span>

        </button>


        {/* 同一个窗口内的文件夹选择入口 */}

        <div className="flex flex-col items-center pb-8">

          <button

            type="button"

            disabled={busy}

            onClick={() => {
              folderInputRef.current?.click();
            }}

            className="inline-flex items-center gap-2 text-sm text-gray-500 hover:text-gray-900 disabled:opacity-50"

          >

            <FolderOpen className="size-4" />

            选择文件夹

          </button>
          <span className="mt-4 text-xs text-gray-500">

            按住 Shift 点击可选择完整文件夹

          </span>
          <p className="mt-4 text-xs text-gray-400">

            单文件最大 256 KB · 技能包最大 5 MB

          </p>

        </div>

      </div>


      {/* ======================================= */}
      {/* 自动识别后的统一预览区域 */}
      {/* ======================================= */}

      {selection && (

        <div className="mt-4 rounded-xl border bg-white p-5">

          <div className="flex items-center justify-between">

            <div className="flex items-center gap-3">

              <div className="rounded-lg bg-gray-100 p-3">

                {selection.kind === "folder" ? (

                  <FolderOpen className="size-5" />

                ) : selection.kind === "zip" ? (

                  <FileArchive className="size-5" />

                ) : (

                  <FileText className="size-5" />

                )}

              </div>

              <div>

                <h3 className="font-semibold">

                  {KIND_LABELS[selection.kind]}

                </h3>

                <p className="mt-1 text-xs text-gray-500">

                  已自动识别 ·{" "}
                  {selection.entries.length} 个上传文件

                </p>

              </div>

            </div>

            <button

              type="button"

              aria-label="取消导入"

              disabled={busy}

              onClick={(event) => {

                if (busyRef.current) return;

                // Shift + 点击：直接打开文件夹选择器
                if (event.shiftKey) {

                  const input = folderInputRef.current;

                  if (!input) return;

                  input.setAttribute("webkitdirectory", "");

                  input.click();

                  return;
                }

                // 普通点击：直接打开 MD / ZIP 文件选择器
                const input = fileInputRef.current;

                if (!input) return;

                input.removeAttribute("webkitdirectory");

                input.accept = ".md,.zip";

                input.click();

              }}

              className="rounded-md p-2 hover:bg-gray-100"

            >

              <X className="size-4" />

            </button>

          </div>


          {/* 文件列表 */}

          <div className="my-4 max-h-56 space-y-2 overflow-auto rounded-lg bg-gray-50 p-3">

            {selection.entries.map((item, index) => (

              <div

                key={`${item.path}-${index}`}

                className="flex items-center gap-2 text-sm"

              >

                <FileText className="size-4 shrink-0 text-gray-400" />

                <span className="min-w-0 flex-1 break-all">

                  {item.path}

                </span>

                <span className="shrink-0 text-xs text-gray-400">

                  {(item.file.size / 1024).toFixed(1)} KB

                </span>

              </div>

            ))}

          </div>


          {/* SKILL.md 正文预览 */}

          {selection.preview && (

            <details className="mb-4">

              <summary className="cursor-pointer text-sm font-medium">

                查看 SKILL.md 完整内容

              </summary>

              <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-gray-50 p-4 text-xs leading-relaxed">

                {selection.preview}

              </pre>

            </details>

          )}


          {/* 安全提示 */}

          <p className="mb-4 text-xs leading-relaxed text-gray-500">

            {selection.kind === "zip"

              ? "ZIP 内容尚未预览，请先在本地解压检查全部文件。"

              : "请确认技能指令及附属资源的来源可信。"

            }

            当前版本仅支持文本资源，不执行附带脚本。

          </p>


          {/* 统一安装按钮 */}

          <button

            type="button"

            disabled={busy}

            onClick={() => void installSkill()}

            className="inline-flex items-center gap-2 rounded-lg bg-gray-900 px-4 py-2 text-sm text-white hover:bg-gray-700 disabled:opacity-50"

          >

            {installing && (

              <Loader2 className="size-4 animate-spin" />

            )}

            {installing ? "正在安装..." : "确认安装"}

          </button>

        </div>

      )}


      {/* ======================================= */}
      {/* 错误和成功状态 */}
      {/* ======================================= */}

      {error && (

        <div

          role="alert"

          className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"

        >

          {error}

        </div>

      )}


      {notice && (

        <div

          role="status"

          className="mt-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700"

        >

          <CheckCircle2 className="size-4 shrink-0" />

          {notice}

        </div>

      )}

    </section>

  );

}

"use client";

import { useEffect, useState } from "react";
import MCPMarketplace from "./mcp-marketplace";
import {
  Store,
  FileText,
  CheckCircle2,
  RefreshCw,
  Loader2,
  Trash2,
  Plug,
} from "lucide-react";

import SkillPackageImport from "./skill-package-import";


interface Skill {
  name: string;
  description: string;
  installed: boolean;
}



function SkillsMarketplaceContent() {

  const [skills, setSkills] = useState<Skill[]>([]);

  const [listLoading, setListLoading] = useState(true);

  const [listError, setListError] = useState("");

  const [deletingSkill, setDeletingSkill] =
    useState<string | null>(null);

  const [deleteError, setDeleteError] = useState("");

  const [deleteNotice, setDeleteNotice] = useState("");
  // ==================================================
  // 1. 获取已安装技能
  // ==================================================

  async function loadSkills() {

    setListLoading(true);
    setListError("");

    try {

      const response = await fetch("/api/skills", {
        cache: "no-store",
      });

      if (!response.ok) {
        throw new Error("获取技能列表失败");
      }

      const data = await response.json();

      setSkills(data.skills ?? []);

    } catch (err) {

      setListError(
        err instanceof Error ? err.message : String(err)
      );

    } finally {

      setListLoading(false);

    }
  }
  // ==================================================
  // 2. 删除已安装技能
  // ==================================================

  async function deleteSkill(name: string) {

    if (deletingSkill) return;

    const confirmed = window.confirm(
      `确定删除技能 "${name}" 吗？\n\n` +
      "该操作将删除已安装的 SKILL.md 及全部附属资源，" +
      "不会删除你的本地原始文件。"
    );

    if (!confirmed) return;

    setDeletingSkill(name);
    setDeleteError("");
    setDeleteNotice("");

    try {

      const response = await fetch(
        `/api/skills?name=${encodeURIComponent(name)}`,
        {
          method: "DELETE",
        }
      );

      const data = await response.json();

      if (!response.ok) {

        throw new Error(
          typeof data.detail === "string"
            ? data.detail
            : "技能删除失败"
        );

      }

      // 从当前列表移除已经成功删除的技能
      setSkills(previous =>
        previous.filter(skill => skill.name !== name)
      );

      setDeleteNotice(
        `技能 ${name} 已删除，建议创建新聊天使用。`
      );

      // 从后端重新获取实际安装状态
      await loadSkills();

    } catch (err) {

      setDeleteError(
        err instanceof Error
          ? err.message
          : String(err)
      );

    } finally {

      setDeletingSkill(null);

    }
  }

  useEffect(() => {
    void loadSkills();
  }, []);




  // ==================================================
  // 3. 安装技能
  // ==================================================



  // ==================================================
  // 4. 页面渲染
  // ==================================================

  return (

    <main className="w-full bg-background text-foreground">



      <div className="mx-auto max-w-5xl px-6 pb-10 pt-6">




        {/* 状态概览 */}
        <div className="mb-6 grid grid-cols-2 gap-4">

          <div className="rounded-xl border bg-white p-5">

            <p className="text-sm text-gray-500">
              已安装技能
            </p>

            <p className="mt-2 text-3xl font-semibold">
              {listLoading || listError ? "—" : skills.length}
            </p>

          </div>

          <div className="rounded-xl border bg-white p-5">

            <p className="text-sm text-gray-500">
              加载机制
            </p>

            <p className="mt-3 text-xl font-semibold">
              渐进式披露
            </p>

          </div>

        </div>



        {/* 统一技能导入区域 */}
        <SkillPackageImport onInstalled={loadSkills} />
        {/* 已安装技能列表 */}
        <div className="mb-4 mt-10 flex items-center justify-between">

          <h2 className="text-lg font-semibold">
            已安装技能
          </h2>

          <button
            type="button"
            title="刷新技能列表"
            aria-label="刷新技能列表"
            disabled={listLoading}
            onClick={() => void loadSkills()}
            className="rounded-lg p-2 hover:bg-gray-100 disabled:opacity-50"
          >
            <RefreshCw
              className={`size-4 ${listLoading ? "animate-spin" : ""}`}
            />
          </button>

        </div>

        {/* 删除失败提示 */}
        {deleteError && (

          <div
            role="alert"
            className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
          >
            {deleteError}
          </div>

        )}


        {/* 删除成功提示 */}
        {deleteNotice && (

          <div
            role="status"
            className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700"
          >

            <CheckCircle2 className="size-4 shrink-0" />

            {deleteNotice}

          </div>

        )}
        {listError && (
          <p role="alert" className="mb-4 text-sm text-red-600">
            {listError}
          </p>
        )}


        {listLoading && (

          <div className="flex justify-center p-8">

            <Loader2 className="size-6 animate-spin text-gray-400" />

          </div>

        )}


        {!listLoading && !listError && skills.length === 0 && (

          <div className="rounded-xl border bg-white p-10 text-center text-sm text-gray-500">
            暂无已安装技能，请导入你的第一个 Skill。
          </div>

        )}


        <div className="grid gap-4 md:grid-cols-2">

          {skills.map((skill) => (

            <article
              key={skill.name}
              className="flex flex-col rounded-xl border bg-white p-5 transition-shadow hover:shadow-sm"
            >

              <div className="flex items-start gap-3">

                {/* 技能图标 */}
                <div className="shrink-0 rounded-xl bg-gray-100 p-3">
                  <FileText className="size-5" />
                </div>

                {/* 技能名称 */}
                <div className="min-w-0 flex-1">

                  <h3 className="break-all font-semibold">
                    {skill.name}
                  </h3>

                  <p className="mt-1 text-xs text-gray-400">
                    Agent Skill
                  </p>

                </div>

                {/* 删除技能按钮 */}
                <button

                  type="button"

                  title="删除技能"

                  aria-label={`删除技能 ${skill.name}`}

                  disabled={deletingSkill !== null}

                  onClick={() => void deleteSkill(skill.name)}

                  className="
                    shrink-0 rounded-lg p-2
                    text-gray-400
                    transition-colors
                    hover:bg-red-50 hover:text-red-600
                    disabled:opacity-50
                  "

                >

                  {deletingSkill === skill.name ? (

                    <Loader2 className="size-4 animate-spin" />

                  ) : (

                    <Trash2 className="size-4" />

                  )}

                </button>

              </div>

              <p className="mb-5 mt-4 flex-1 break-words text-sm leading-relaxed text-gray-600">
                {skill.description}
              </p>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">

                <div className="flex items-center gap-2 text-xs text-emerald-600">

                  <CheckCircle2 className="size-4" />

                  已安装

                </div>

                <span className="text-xs text-gray-400">
                  Progressive Disclosure
                </span>

              </div>

            </article>

          ))}

        </div>


        <footer className="mt-12 border-t py-5 text-center text-xs text-gray-400">
          AILab Agent · Skills Management
        </footer>

      </div>

    </main>
  );
}
// ==================================================
// 统一插件商城
// ==================================================

type MarketplaceTab = "skills" | "mcp";


export default function SkillsMarketplace() {

  const [activeTab, setActiveTab] =
    useState<MarketplaceTab>("skills");


  const tabs = [

    {
      id: "skills" as const,
      title: "技能商城",
      description: "Skills · 专业工作流程",
      icon: Store,
    },

    {
      id: "mcp" as const,
      title: "MCP 商城",
      description: "MCP · 外部工具服务",
      icon: Plug,
    },

  ];


  return (

    <div className="h-full min-h-0 w-full overflow-y-auto bg-[#f7faf9]">

      {/* ========================================= */}
      {/* 顶部商城标题 */}
      {/* ========================================= */}

      <div className="mx-auto max-w-5xl px-6 pt-10">

        <div className="mb-6">

          <h1 className="text-2xl font-semibold tracking-tight text-gray-900">

            插件商城

          </h1>

          <p className="mt-2 text-sm text-gray-500">

            为你的 Agent 扩展专业技能与外部工具能力

          </p>

        </div>


        {/* ========================================= */}
        {/* 大型导航卡片 */}
        {/* ========================================= */}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">

          {tabs.map(tab => {

            const Icon = tab.icon;

            const isActive = activeTab === tab.id;

            return (

              <button

                key={tab.id}

                type="button"

                aria-pressed={isActive}

                onClick={() => setActiveTab(tab.id)}

                className={`
                  group relative flex min-h-[112px]
                  w-full cursor-pointer items-center
                  gap-4 rounded-2xl border-2
                  p-5 text-left
                  transition-all duration-200

                  ${
                    isActive

                      ? "border-[#7eafa5] bg-[#eaf5f1] shadow-sm"

                      : "border-[#dbe6e3] bg-white hover:border-[#99c0b6] hover:bg-[#f9fcfa]"
                  }
                `}

              >

                {/* 导航图标 */}

                <div className={`
                  flex size-16 shrink-0
                  items-center justify-center
                  rounded-2xl border bg-white
                  transition-colors

                  ${
                    isActive
                      ? "border-[#c9dfd7] text-[#16776b]"
                      : "border-[#dbe6e3] text-[#64817c]"
                  }
                `}>

                  <Icon className="size-7" />

                </div>


                {/* 导航名称和描述 */}

                <div className="min-w-0 flex-1">

                  <h2 className="text-xl font-semibold tracking-tight text-gray-900">

                    {tab.title}

                  </h2>

                  <p className="mt-2 text-sm text-gray-500">

                    {tab.description}

                  </p>

                </div>


                {/* 当前选中状态 */}

                {isActive && (

                  <CheckCircle2 className="size-5 shrink-0 text-gray-700" />

                )}

              </button>

            );

          })}

        </div>


        {/* 分隔线 */}

        <div className="mt-6 border-b border-gray-200" />

      </div>


      {/* ========================================= */}
      {/* 商城内容区域 */}
      {/* ========================================= */}

      <div className="w-full">

        {activeTab === "skills"

          ? <SkillsMarketplaceContent />

          : <MCPMarketplace />

        }

      </div>

    </div>

  );

}
import { ArrowUpRight, BookOpen, ChartNoAxesCombined, Dna, FlaskConical } from "lucide-react";
import { cn } from "@/lib/utils";

export function AILabMark({ className }: { className?: string }) {
  return (
    <span className={cn("ailab-mark", className)} aria-hidden="true">
      <Dna strokeWidth={1.9} />
    </span>
  );
}

export function AILabBrand({ compact = false }: { compact?: boolean }) {
  return (
    <span className="flex min-w-0 items-center gap-3">
      <AILabMark className={compact ? "size-9" : "size-10"} />
      <span className="flex min-w-0 flex-col items-start text-left">
        <span className="text-[19px] leading-tight font-semibold tracking-tight">AILab</span>
        {!compact && <span className="ailab-brand-subtitle">OMICS INTELLIGENCE</span>}
      </span>
    </span>
  );
}

const workflows = [
  { icon: BookOpen, title: "知识检索", description: "查询研究文献、实验规范与图表", prompt: "请帮我检索知识库中的相关研究文献，并附上原文引用。" },
  { icon: ChartNoAxesCombined, title: "数据分析", description: "上传数据，探索统计特征与可视化", prompt: "我想分析一份实验数据，请帮我检查数据质量并规划可视化分析。" },
  { icon: FlaskConical, title: "智能建模", description: "探索模型选择、参数与训练流程", prompt: "请根据我的组学数据和研究目标，推荐合适的机器学习建模方案。" },
];

export function ResearchWelcome({ onPrompt }: { onPrompt: (prompt: string) => void }) {
  return (
    <section className="ailab-welcome w-full" aria-label="科研工作台">
      <div className="ailab-welcome-intro">
        <div className="relative z-[1] max-w-[540px]">
          <AILabMark className="mb-3 size-10 sm:mb-5 sm:size-12" />
          <h1 className="text-[clamp(1.9rem,3.4vw,2.65rem)] leading-[1.18] font-semibold tracking-[-0.045em] text-[#163b40]">
            开始你的组学研究
          </h1>
          <p className="mt-3 max-w-md text-[15px] leading-7 text-[#527075]">
            让 AILab 协助你完成文献检索、数据探索与机器学习建模。
          </p>
        </div>
        <div className="ailab-omics-pattern" aria-hidden="true" />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-2 sm:mt-5 sm:grid-cols-3 sm:gap-3">
        {workflows.map(({ icon: Icon, title, description, prompt }) => (
          <button key={title} type="button" onClick={() => onPrompt(prompt)} className="ailab-workflow-card group text-left">
            <div className="flex items-center justify-between gap-2">
              <span className="flex size-9 items-center justify-center rounded-lg bg-[#e5f2ee] text-[#17766d]">
                <Icon className="size-[19px]" strokeWidth={1.7} />
              </span>
              <ArrowUpRight className="size-4 text-[#8ba1a3] transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#17766d]" />
            </div>
            <span className="mt-3 block text-sm font-semibold text-[#244347]">{title}</span>
            <span className="mt-1 block text-xs leading-5 text-[#667e81]">{description}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

import { GearboxDrawing } from "@/components/gearbox-drawing";

const ZH_ROWS = [
  ["输入转速 n₁ (r/min)", "1450"],
  ["输出转速 n₂ (r/min)", "145"],
  ["传动比 i", "10.0"],
  ["额定输出转矩 Tₙ (N·m)", "620"],
  ["效率 η (%)", "≥96"],
  ["重量 (kg)", "125"],
];

const RU_ROWS = [
  ["Входная частота вращения n₁ (об/мин)", "1450"],
  ["Выходная частота вращения n₂ (об/мин)", "145"],
  ["Передаточное отношение i", "10,0"],
  ["Номинальный выходной момент Tₙ (Н·м)", "620"],
  ["КПД η (%)", "≥96"],
  ["Масса (кг)", "125"],
];

type SheetCopy = {
  kickerLeft: string;
  kickerRight: string;
  heading: string;
  lead: string;
  figure: string;
  legend: string;
  section: string;
  sectionLead: string;
  tableCaption: string;
  head: [string, string];
  rows: string[][];
  font: string;
};

const COPY: Record<"zh" | "ru", SheetCopy> = {
  zh: {
    kickerLeft: "ZQ系列圆柱齿轮减速器 使用说明书",
    kickerRight: "第3章 结构与参数",
    heading: "3.2 减速器结构",
    lead: "减速器的结构如图3-2所示，主要由电机、联轴器、输入轴、齿轮、箱体、密封装置和输出轴等组成。",
    figure: "图 3-2 减速器结构剖面图",
    legend: "1—电机；2—联轴器；3—输入轴；4—齿轮；5—轴承；6—箱体；7—密封装置；8—输出轴",
    section: "3.3 主要技术参数",
    sectionLead: "减速器的主要技术参数见表 3-1。",
    tableCaption: "表 3-1 减速器主要技术参数",
    head: ["项目", "参数"],
    rows: ZH_ROWS,
    font: '"Microsoft YaHei", "PingFang SC", "Noto Sans SC", "Segoe UI", sans-serif',
  },
  ru: {
    kickerLeft: "Редуктор серии ZQ. Руководство по эксплуатации",
    kickerRight: "Глава 3. Конструкция и параметры",
    heading: "3.2 Конструкция редуктора",
    lead: "Конструкция редуктора показана на рис. 3-2. Редуктор состоит из электродвигателя, муфты, входного вала, шестерён, подшипников, корпуса, уплотнительного устройства и выходного вала.",
    figure: "Рис. 3-2. Разрез редуктора",
    legend:
      "1 — электродвигатель; 2 — муфта; 3 — входной вал; 4 — шестерня; 5 — подшипник; 6 — корпус; 7 — уплотнительное устройство; 8 — выходной вал.",
    section: "3.3 Основные технические параметры",
    sectionLead: "Основные технические параметры редуктора приведены в табл. 3-1.",
    tableCaption: "Табл. 3-1. Основные технические параметры редуктора",
    head: ["Параметр", "Значение"],
    rows: RU_ROWS,
    font: "var(--font-manrope), Segoe UI, sans-serif",
  },
};

export function DocumentSheet({
  locale,
  caption,
  compact = false,
}: {
  locale: "zh" | "ru";
  caption: string;
  /** Tighter type and padding for mobile side-by-side previews. */
  compact?: boolean;
}) {
  const copy = COPY[locale];
  const previewRows = compact ? copy.rows.slice(0, 4) : copy.rows;
  return (
    <figure
      className={
        compact
          ? "mx-auto flex h-full w-full min-w-0 flex-col"
          : "mx-auto w-full max-w-[360px]"
      }
    >
      <figcaption
        className={
          compact
            ? "mb-1.5 text-center text-[10px] font-semibold tracking-[0.08em] text-[#6A7681] uppercase"
            : "mb-2 text-center text-[11px] font-semibold tracking-[0.08em] text-[#6A7681] uppercase"
        }
      >
        {caption}
      </figcaption>
      <article
        className={
          compact
            ? "flex min-h-0 flex-1 flex-col overflow-hidden rounded-[18px] bg-white p-2.5 shadow-[0_12px_32px_rgba(27,36,44,0.07)] ring-1 ring-black/[0.04] lg:rounded-[22px] lg:p-4"
            : "rounded-[22px] bg-white p-3.5 shadow-[0_18px_48px_rgba(27,36,44,0.08)] ring-1 ring-black/[0.04] sm:p-4"
        }
        style={{ fontFamily: copy.font }}
      >
        {/* Full header only on large screens — on mobile it wraps and looks broken. */}
        <header
          className={
            compact
              ? "mb-1.5 hidden border-b border-[#E6EBEF] pb-1.5 text-[8px] leading-tight text-[#8B97A2] lg:mb-2 lg:flex lg:items-start lg:justify-between lg:gap-3"
              : "mb-2 flex items-start justify-between gap-3 border-b border-[#E6EBEF] pb-1.5 text-[8px] leading-tight text-[#8B97A2]"
          }
        >
          <span className="min-w-0">{copy.kickerLeft}</span>
          <span className="shrink-0 text-right">{copy.kickerRight}</span>
        </header>
        <h3
          className={
            compact
              ? "text-[11px] leading-snug font-bold text-[#1B242C] lg:text-[13px]"
              : "text-[13px] leading-tight font-bold text-[#1B242C]"
          }
        >
          {copy.heading}
        </h3>
        <p
          className={
            compact
              ? "mt-1 line-clamp-2 text-[8px] leading-[1.4] text-[#3C4953] lg:line-clamp-none lg:text-[9.5px] lg:leading-[1.45]"
              : "mt-1 text-[9.5px] leading-[1.45] text-[#3C4953]"
          }
        >
          {copy.lead}
        </p>
        <div className={compact ? "mt-1.5 lg:mt-1.5" : "mt-1.5"}>
          <GearboxDrawing />
        </div>
        <p
          className={
            compact
              ? "mt-1 text-center text-[8px] text-[#4C5963] lg:text-[9px]"
              : "text-center text-[9px] text-[#4C5963]"
          }
        >
          {copy.figure}
        </p>
        <p
          className={
            compact
              ? "mt-0.5 hidden text-[8px] leading-snug text-[#5C6973] lg:block"
              : "mt-0.5 text-[8px] leading-snug text-[#5C6973]"
          }
        >
          {copy.legend}
        </p>
        <h3
          className={
            compact
              ? "mt-2 text-[11px] leading-snug font-bold text-[#1B242C] lg:mt-2.5 lg:text-[13px]"
              : "mt-2.5 text-[13px] leading-tight font-bold text-[#1B242C]"
          }
        >
          {copy.section}
        </h3>
        <p
          className={
            compact
              ? "mt-1 hidden text-[9.5px] leading-snug text-[#3C4953] lg:block"
              : "mt-1 text-[9.5px] leading-snug text-[#3C4953]"
          }
        >
          {copy.sectionLead}
        </p>
        <p
          className={
            compact
              ? "mt-1.5 text-center text-[7.5px] text-[#5C6973] lg:text-[8.5px]"
              : "mt-1.5 text-center text-[8.5px] text-[#5C6973]"
          }
        >
          {copy.tableCaption}
        </p>
        <table
          className={
            compact
              ? "mt-1 w-full border-collapse text-[7.5px] text-[#243038] lg:text-[8.5px]"
              : "mt-1 w-full border-collapse text-[8.5px] text-[#243038]"
          }
        >
          <thead>
            <tr className="bg-[#F3F6F8]">
              <th className="border border-[#D5DEE5] px-1 py-0.5 text-left font-semibold lg:px-1.5 lg:py-1">
                {copy.head[0]}
              </th>
              <th className="w-[30%] border border-[#D5DEE5] px-1 py-0.5 text-left font-semibold lg:w-[72px] lg:px-1.5 lg:py-1">
                {copy.head[1]}
              </th>
            </tr>
          </thead>
          <tbody>
            {previewRows.map((row) => (
              <tr key={row[0]}>
                <td className="border border-[#D5DEE5] px-1 py-0.5 lg:px-1.5">{row[0]}</td>
                <td className="border border-[#D5DEE5] px-1 py-0.5 tabular-nums lg:px-1.5">{row[1]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </figure>
  );
}

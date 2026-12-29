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
  className = "",
}: {
  locale: "zh" | "ru";
  caption: string;
  compact?: boolean;
  className?: string;
}) {
  const copy = COPY[locale];
  const previewRows = copy.rows.slice(0, 4);
  return (
    <figure className={`mx-auto flex h-full w-full min-w-0 flex-col ${className}`.trim()}>
      <figcaption className="mb-2 text-center text-[11px] font-semibold tracking-[0.08em] text-[#6A7681] uppercase">
        {caption}
      </figcaption>
      <article
        className="flex min-h-0 flex-1 flex-col rounded-[18px] bg-white p-3.5 shadow-[0_12px_32px_rgba(27,36,44,0.07)] ring-1 ring-black/[0.04] md:rounded-[22px] md:p-3"
        style={{ fontFamily: copy.font }}
      >
        <header className="mb-2 flex flex-col gap-0.5 border-b border-[#E6EBEF] pb-1.5 text-[11px] leading-snug text-[#8B97A2] md:flex-row md:items-start md:justify-between md:gap-3 md:text-[10px]">
          <span className="min-w-0">{copy.kickerLeft}</span>
          <span className="md:max-w-[46%] md:shrink-0 md:text-right">{copy.kickerRight}</span>
        </header>
        <h3 className="text-[15px] leading-snug font-bold text-[#1B242C] md:text-[13px]">{copy.heading}</h3>
        <p className="mt-1 text-[12px] leading-[1.45] text-[#3C4953] md:text-[11px]">{copy.lead}</p>
        <div className="mt-2 min-w-0">
          <GearboxDrawing />
        </div>
        <p className="mt-1 text-center text-[11px] text-[#4C5963] md:text-[10px]">{copy.figure}</p>
        <p className="mt-0.5 text-[11px] leading-snug text-[#5C6973] md:text-[10px]">{copy.legend}</p>
        <h3 className="mt-2.5 text-[15px] leading-snug font-bold text-[#1B242C] md:mt-2 md:text-[13px]">
          {copy.section}
        </h3>
        <p className="mt-1 text-[12px] leading-snug text-[#3C4953] md:text-[11px]">{copy.sectionLead}</p>
        <p className="mt-1.5 text-center text-[11px] text-[#5C6973] md:text-[10px]">{copy.tableCaption}</p>
        <table className="mt-1 w-full table-fixed border-collapse text-[12px] text-[#243038] md:text-[10px]">
          <thead>
            <tr className="bg-[#F3F6F8]">
              <th className="border border-[#D5DEE5] px-1.5 py-1.5 text-left font-semibold break-words md:px-1 md:py-1">
                {copy.head[0]}
              </th>
              <th className="w-[32%] border border-[#D5DEE5] px-1.5 py-1.5 text-left font-semibold md:w-[30%] md:px-1 md:py-1">
                {copy.head[1]}
              </th>
            </tr>
          </thead>
          <tbody>
            {previewRows.map((row) => (
              <tr key={row[0]}>
                <td className="border border-[#D5DEE5] px-1.5 py-1.5 break-words md:px-1 md:py-1">{row[0]}</td>
                <td className="border border-[#D5DEE5] px-1.5 py-1.5 tabular-nums md:px-1 md:py-1">{row[1]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </article>
    </figure>
  );
}

function Callout({
  x,
  y,
  n,
  targetX,
  targetY,
}: {
  x: number;
  y: number;
  n: number;
  targetX: number;
  targetY: number;
}) {
  return (
    <g>
      <line x1={x} y1={y + 7} x2={targetX} y2={targetY} stroke="#8B98A3" strokeWidth="0.7" />
      <circle cx={x} cy={y} r="7.2" fill="#ffffff" stroke="#243038" strokeWidth="0.9" />
      <text
        x={x}
        y={y + 2.7}
        textAnchor="middle"
        fontSize="8"
        fill="#243038"
        fontFamily="Segoe UI, sans-serif"
      >
        {n}
      </text>
    </g>
  );
}

function round(value: number): number {
  return Math.round(value * 100) / 100;
}

function Gear({ cx, cy, r, teeth }: { cx: number; cy: number; r: number; teeth: number }) {
  const marks = Array.from({ length: teeth }, (_, index) => {
    const angle = (index / teeth) * Math.PI * 2;
    return (
      <line
        key={index}
        x1={round(cx + Math.cos(angle) * (r - 2.2))}
        y1={round(cy + Math.sin(angle) * (r - 2.2))}
        x2={round(cx + Math.cos(angle) * (r + 3.4))}
        y2={round(cy + Math.sin(angle) * (r + 3.4))}
        stroke="#243038"
        strokeWidth="1.15"
      />
    );
  });
  return (
    <g fill="none" stroke="#243038" strokeWidth="1.2">
      <circle cx={cx} cy={cy} r={r} />
      {marks}
      <circle cx={cx} cy={cy} r={r * 0.34} />
      <circle cx={cx} cy={cy} r="2.2" fill="#243038" stroke="none" />
    </g>
  );
}

export function GearboxDrawing() {
  return (
    <svg
      viewBox="0 0 640 228"
      className="h-auto w-full"
      role="img"
      aria-label="Разрез цилиндрического редуктора с выносками и размерами"
    >
      <g fill="none" stroke="#243038" strokeWidth="1.25" strokeLinejoin="round" strokeLinecap="round">
        <line x1="18" y1="112" x2="622" y2="112" stroke="#B7C2CB" strokeDasharray="3 2.2" strokeWidth="0.8" />
        <path d="M46 78 h18 v-16 h92 v16 h18 v68 h-18 v16 h-92 v-16 h-18 z" />
        {Array.from({ length: 8 }, (_, index) => (
          <line key={index} x1={70 + index * 11} y1="66" x2={70 + index * 11} y2="158" strokeWidth="0.8" />
        ))}
        <rect x="158" y="96" width="36" height="32" rx="2" />
        <line x1="166" y1="96" x2="166" y2="128" />
        <line x1="186" y1="96" x2="186" y2="128" />
        <rect x="206" y="46" width="292" height="132" rx="4" />
        <line x1="228" y1="46" x2="228" y2="178" strokeWidth="0.8" />
        <line x1="476" y1="46" x2="476" y2="178" strokeWidth="0.8" />
        <rect x="214" y="100" width="22" height="24" />
        <rect x="468" y="100" width="18" height="24" />
        <path d="M486 104 h10 v-8 h28 v32 h-28 v-8 h-10" />
        <line x1="500" y1="100" x2="524" y2="100" strokeWidth="0.7" />
        <line x1="500" y1="124" x2="524" y2="124" strokeWidth="0.7" />
        <line x1="524" y1="96" x2="612" y2="96" />
        <line x1="524" y1="128" x2="612" y2="128" />
        <line x1="606" y1="96" x2="606" y2="128" />
      </g>
      <Gear cx={292} cy={104} r={24} teeth={14} />
      <Gear cx={354} cy={124} r={34} teeth={18} />
      <g stroke="#5C6B76" fill="#5C6B76" strokeWidth="0.75">
        <line x1="46" y1="188" x2="164" y2="188" />
        <line x1="46" y1="184" x2="46" y2="192" />
        <line x1="164" y1="184" x2="164" y2="192" />
        <text x="105" y="201" textAnchor="middle" stroke="none" fontSize="9" fontFamily="Segoe UI, sans-serif">
          285
        </text>
        <line x1="206" y1="188" x2="498" y2="188" />
        <line x1="206" y1="184" x2="206" y2="192" />
        <line x1="498" y1="184" x2="498" y2="192" />
        <text x="352" y="201" textAnchor="middle" stroke="none" fontSize="9" fontFamily="Segoe UI, sans-serif">
          420
        </text>
        <line x1="36" y1="214" x2="612" y2="214" />
        <line x1="36" y1="210" x2="36" y2="218" />
        <line x1="612" y1="210" x2="612" y2="218" />
        <text x="324" y="226" textAnchor="middle" stroke="none" fontSize="9" fontFamily="Segoe UI, sans-serif">
          705
        </text>
        <line x1="28" y1="62" x2="28" y2="162" />
        <line x1="24" y1="62" x2="32" y2="62" />
        <line x1="24" y1="162" x2="32" y2="162" />
        <text
          x="16"
          y="116"
          textAnchor="middle"
          stroke="none"
          fontSize="9"
          fontFamily="Segoe UI, sans-serif"
          transform="rotate(-90 16 116)"
        >
          Ø200
        </text>
        <line x1="626" y1="96" x2="626" y2="128" />
        <line x1="622" y1="96" x2="630" y2="96" />
        <line x1="622" y1="128" x2="630" y2="128" />
        <text x="634" y="116" stroke="none" fontSize="9" fontFamily="Segoe UI, sans-serif">
          Ø50
        </text>
      </g>
      <Callout x={104} y={22} n={1} targetX={104} targetY={66} />
      <Callout x={176} y={22} n={2} targetX={176} targetY={96} />
      <Callout x={236} y={22} n={3} targetX={248} targetY={104} />
      <Callout x={318} y={22} n={4} targetX={318} targetY={78} />
      <Callout x={392} y={22} n={5} targetX={360} targetY={90} />
      <Callout x={448} y={22} n={6} targetX={448} targetY={46} />
      <Callout x={508} y={22} n={7} targetX={508} targetY={96} />
      <Callout x={574} y={22} n={8} targetX={574} targetY={96} />
    </svg>
  );
}

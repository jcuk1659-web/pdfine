const FLAG = "size-[18px] shrink-0 overflow-hidden rounded-full ring-1 ring-black/10";

function Stripes({
  code,
  colors,
  vertical = false,
}: {
  code: string;
  colors: string[];
  vertical?: boolean;
}) {
  const clipId = `flag-${code}`;
  return (
    <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
      <defs>
        <clipPath id={clipId}>
          <circle cx="9" cy="9" r="9" />
        </clipPath>
      </defs>
      <g clipPath={`url(#${clipId})`}>
        {colors.map((color, index) =>
          vertical ? (
            <rect key={color} x={(18 / colors.length) * index} width={18 / colors.length} height="18" fill={color} />
          ) : (
            <rect key={color} y={(18 / colors.length) * index} width="18" height={18 / colors.length} fill={color} />
          ),
        )}
      </g>
    </svg>
  );
}

export function Flag({ code }: { code: string }) {
  if (code === "zh") {
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <circle cx="9" cy="9" r="9" fill="#DE2910" />
        <polygon fill="#FFDE00" points="6.2,3.4 6.9,5.4 9,5.4 7.3,6.6 7.9,8.6 6.2,7.4 4.5,8.6 5.1,6.6 3.4,5.4 5.5,5.4" />
      </svg>
    );
  }
  if (code === "ja") {
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <circle cx="9" cy="9" r="9" fill="#ffffff" />
        <circle cx="9" cy="9" r="3.3" fill="#BC002D" />
      </svg>
    );
  }
  if (code === "auto") {
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <circle cx="9" cy="9" r="9" fill="#E7F3F4" />
        <circle cx="9" cy="9" r="5.5" fill="none" stroke="#18757E" strokeWidth="1.2" />
        <path d="M9 3.5v11M3.5 9h11" stroke="#18757E" strokeWidth="1" />
      </svg>
    );
  }
  if (code === "en") {
    // Simplified Union Jack (not a Nordic cross).
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <defs>
          <clipPath id="flag-en">
            <circle cx="9" cy="9" r="9" />
          </clipPath>
        </defs>
        <g clipPath="url(#flag-en)">
          <rect width="18" height="18" fill="#012169" />
          {/* White diagonals (St Andrew) */}
          <path d="M0 0 L18 18 M18 0 L0 18" stroke="#ffffff" strokeWidth="3.2" />
          {/* Red diagonals (St Patrick) */}
          <path d="M0 0 L18 18" stroke="#C8102E" strokeWidth="1.4" />
          <path d="M18 0 L0 18" stroke="#C8102E" strokeWidth="1.4" />
          {/* White + red cross (St George) */}
          <rect x="6.5" width="5" height="18" fill="#ffffff" />
          <rect y="6.5" width="18" height="5" fill="#ffffff" />
          <rect x="7.5" width="3" height="18" fill="#C8102E" />
          <rect y="7.5" width="18" height="3" fill="#C8102E" />
        </g>
      </svg>
    );
  }
  if (code === "fr") return <Stripes code="fr" colors={["#0055A4", "#ffffff", "#EF4135"]} vertical />;
  if (code === "de") return <Stripes code="de" colors={["#000000", "#DD0000", "#FFCE00"]} />;
  if (code === "es") return <Stripes code="es" colors={["#AA151B", "#F1BF00", "#AA151B"]} />;
  if (code === "ru") return <Stripes code="ru" colors={["#ffffff", "#0039A6", "#D52B1E"]} />;
  if (code === "uk") return <Stripes code="uk" colors={["#005BBB", "#FFD500"]} />;
  if (code === "kk") {
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <circle cx="9" cy="9" r="9" fill="#00AFCA" />
        <circle cx="9" cy="9" r="3" fill="#FEC50C" />
      </svg>
    );
  }
  if (code === "ko") {
    // South Korea: white field + red/blue taegeuk (not Laos).
    return (
      <svg viewBox="0 0 18 18" className={FLAG} aria-hidden>
        <defs>
          <clipPath id="flag-ko">
            <circle cx="9" cy="9" r="9" />
          </clipPath>
        </defs>
        <g clipPath="url(#flag-ko)">
          <rect width="18" height="18" fill="#ffffff" />
          {/* Taegeuk */}
          <path d="M9 4.2a4.8 4.8 0 0 1 0 9.6 2.4 2.4 0 0 0 0-4.8 2.4 2.4 0 0 1 0-4.8z" fill="#CD2E3A" />
          <path d="M9 4.2a2.4 2.4 0 0 0 0 4.8 2.4 2.4 0 0 1 0 4.8 4.8 4.8 0 0 1 0-9.6z" fill="#0047A0" />
          {/* Tiny trigram hints */}
          <g stroke="#000000" strokeWidth="0.7" strokeLinecap="round">
            <path d="M3.2 5.2h2.6M3.2 6.2h2.6M3.2 7.2h2.6" />
            <path d="M12.2 10.8h2.6M12.2 11.8h1M13.8 11.8h1M12.2 12.8h2.6" />
          </g>
        </g>
      </svg>
    );
  }
  return <Stripes code={code} colors={["#18757E", "#F8F9FA", "#18757E"]} />;
}

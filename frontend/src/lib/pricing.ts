/** Shared page packages for pricing dialog and landing calculator. */

export type PagePackage = {
  id: string;
  pages: number;
  priceRub: number;
  price: string;
  note: string;
  badge?: string;
  featured?: boolean;
};

export const PAGE_PACKAGES: PagePackage[] = [
  {
    id: "10",
    pages: 10,
    priceRub: 59,
    price: "59 ₽",
    note: "Доперевести короткий файл",
    badge: "Старт",
  },
  { id: "30", pages: 30, priceRub: 149, price: "149 ₽", note: "Для разовой инструкции" },
  {
    id: "150",
    pages: 150,
    priceRub: 490,
    price: "490 ₽",
    note: "Для регулярной работы",
    badge: "Хит продаж",
    featured: true,
  },
  { id: "600", pages: 600, priceRub: 1490, price: "1 490 ₽", note: "Для каталогов и серий" },
];

/** Rough per-page rate from the 30-page pack (shown on the landing). */
export const PAGE_RATE_RUB = 5;

export type PriceEstimate = {
  pages: number;
  priceRub: number;
  packId: string;
  packCount: number;
  /** Cheapest pack (or pack count) that covers the volume. */
  label: string;
};

function packWord(count: number): string {
  const abs = Math.abs(count) % 100;
  const last = abs % 10;
  if (abs > 10 && abs < 20) return "пакетов";
  if (last === 1) return "пакет";
  if (last >= 2 && last <= 4) return "пакета";
  return "пакетов";
}

/** Cheapest published pack that covers `pages`; above 600 — multiples of the large pack. */
export function estimatePrice(pages: number): PriceEstimate {
  const safe = Math.max(1, Math.min(5000, Math.floor(Number.isFinite(pages) ? pages : 1)));
  const covering = PAGE_PACKAGES.find((item) => item.pages >= safe);
  if (covering) {
    return {
      pages: safe,
      priceRub: covering.priceRub,
      packId: covering.id,
      packCount: 1,
      label: `пакет на ${covering.pages} страниц`,
    };
  }
  const last = PAGE_PACKAGES[PAGE_PACKAGES.length - 1];
  const packs = Math.max(1, Math.ceil(safe / last.pages));
  return {
    pages: safe,
    priceRub: packs * last.priceRub,
    packId: last.id,
    packCount: packs,
    label:
      packs === 1
        ? `пакет на ${last.pages} страниц`
        : `${packs} ${packWord(packs)} по ${last.pages} страниц`,
  };
}

export function estimatePriceRub(pages: number): number {
  return estimatePrice(pages).priceRub;
}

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

/** Temporary test prices. Restore 290 / 790 / 2490 after payment checks. */
export const PAGE_PACKAGES: PagePackage[] = [
  { id: "30", pages: 30, priceRub: 10, price: "10 ₽", note: "Для разовой инструкции" },
  {
    id: "150",
    pages: 150,
    priceRub: 20,
    price: "20 ₽",
    note: "+ 30 дней Pro-редактора",
    badge: "Хит продаж",
    featured: true,
  },
  { id: "600", pages: 600, priceRub: 30, price: "30 ₽", note: "Для каталогов и серий" },
];

/** Rough per-page rate from the entry pack (shown on the landing). */
export const PAGE_RATE_RUB = Math.max(
  1,
  Math.round(PAGE_PACKAGES[0].priceRub / PAGE_PACKAGES[0].pages),
);

export type PriceEstimate = {
  pages: number;
  priceRub: number;
  /** Cheapest pack (or pack count) that covers the volume. */
  label: string;
};

/** Cheapest published pack that covers `pages`; above 600 — multiples of the large pack. */
export function estimatePrice(pages: number): PriceEstimate {
  const safe = Math.max(1, Math.min(5000, Math.floor(Number.isFinite(pages) ? pages : 1)));
  const covering = PAGE_PACKAGES.find((item) => item.pages >= safe);
  if (covering) {
    return {
      pages: safe,
      priceRub: covering.priceRub,
      label: `пакет ${covering.pages} стр.`,
    };
  }
  const last = PAGE_PACKAGES[PAGE_PACKAGES.length - 1];
  const packs = Math.max(1, Math.ceil(safe / last.pages));
  return {
    pages: safe,
    priceRub: packs * last.priceRub,
    label: packs === 1 ? `пакет ${last.pages} стр.` : `${packs}× пакет ${last.pages} стр.`,
  };
}

export function estimatePriceRub(pages: number): number {
  return estimatePrice(pages).priceRub;
}

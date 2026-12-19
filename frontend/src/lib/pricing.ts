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
  { id: "30", pages: 30, priceRub: 290, price: "290 ₽", note: "Для разовой инструкции" },
  {
    id: "150",
    pages: 150,
    priceRub: 790,
    price: "790 ₽",
    note: "+ 30 дней Pro-редактора",
    badge: "Хит продаж",
    featured: true,
  },
  { id: "600", pages: 600, priceRub: 2490, price: "2 490 ₽", note: "Для каталогов и серий" },
];

/** Rough per-page rate from the entry pack (shown on the landing). */
export const PAGE_RATE_RUB = Math.round(PAGE_PACKAGES[0].priceRub / PAGE_PACKAGES[0].pages);

export function estimatePriceRub(pages: number): number {
  const safe = Math.max(1, Math.min(5000, Math.floor(pages) || 1));
  const pack = [...PAGE_PACKAGES].reverse().find((item) => safe >= item.pages);
  if (pack && safe === pack.pages) return pack.priceRub;
  // Prefer best pack that covers the volume, else extrapolate from entry rate.
  const covering = PAGE_PACKAGES.find((item) => item.pages >= safe);
  if (covering) {
    const rate = covering.priceRub / covering.pages;
    return Math.max(PAGE_PACKAGES[0].priceRub, Math.round(rate * safe));
  }
  const last = PAGE_PACKAGES[PAGE_PACKAGES.length - 1];
  return Math.round((last.priceRub / last.pages) * safe);
}

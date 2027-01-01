/** Exact-page checkout quotes for the paywall, dialog, and landing calculator. */

export const PAGE_RATE_RUB = 2;
export const MIN_PAYMENT_RUB = 20;
export const MAX_CHECKOUT_PAGES = 5000;

export type PageQuote = {
  requestedPages: number;
  /** Pages credited after the checkout floor. */
  pages: number;
  priceRub: number;
  raisedToMin: boolean;
};

export function minCheckoutPages(): number {
  return Math.max(1, Math.ceil(MIN_PAYMENT_RUB / PAGE_RATE_RUB));
}

export function formatRub(value: number): string {
  return `${value.toLocaleString("ru-RU")}\u00A0₽`;
}

function clampPages(pages: number): number {
  const raw = Math.floor(Number.isFinite(pages) ? pages : 1);
  return Math.max(1, Math.min(MAX_CHECKOUT_PAGES, raw));
}

/** Price `pages` at the published rate; raise tiny orders to the checkout floor. */
export function quotePages(pages: number): PageQuote {
  const requestedPages = clampPages(pages);
  let billed = requestedPages;
  let priceRub = requestedPages * PAGE_RATE_RUB;
  if (priceRub < MIN_PAYMENT_RUB) {
    billed = minCheckoutPages();
    priceRub = billed * PAGE_RATE_RUB;
  }
  return {
    requestedPages,
    pages: billed,
    priceRub,
    raisedToMin: billed > requestedPages,
  };
}

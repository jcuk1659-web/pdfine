/** Public site copy and contact hooks (fill via NEXT_PUBLIC_* on deploy). */

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "https://pdfine.ru").replace(/\/$/, "");

export const SITE_NAME = "pdfine";

export const SUPPORT_EMAIL =
  process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim() || "t0548195@gmail.com";

export const SUPPORT_TELEGRAM =
  process.env.NEXT_PUBLIC_SUPPORT_TELEGRAM?.trim() || "";

/** Seller shown on the public site for payments and YooKassa review. */
export const SELLER_NAME = "Хасанов И.Р.";
export const SELLER_STATUS = "Самозанятый";
export const SELLER_INN = "024804044840";

/** Legal entity line for footer; leave empty until реквизиты are confirmed. */
export const LEGAL_ENTITY =
  process.env.NEXT_PUBLIC_LEGAL_ENTITY?.trim() ||
  `${SELLER_STATUS} ${SELLER_NAME}, ИНН ${SELLER_INN}`;

export const MAX_UPLOAD_MB = 100;
export const MAX_PAGES_HINT = "без жёсткого лимита по объёму пакета; списываются страницы с баланса";

export const DEMO_SOURCE_HREF = "/demos/demo-source.pdf";
export const DEMO_TRANSLATED_HREF = "/demos/demo-translated.pdf";

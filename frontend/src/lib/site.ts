/** Public site copy and contact hooks (fill via NEXT_PUBLIC_* on deploy). */

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "https://pdfine.ru").replace(/\/$/, "");

export const SITE_NAME = "pdfine";

export const SUPPORT_EMAIL =
  process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim() || "support@pdfine.ru";

export const SUPPORT_TELEGRAM =
  process.env.NEXT_PUBLIC_SUPPORT_TELEGRAM?.trim() || "";

/** Legal entity line for footer; leave empty until реквизиты are confirmed. */
export const LEGAL_ENTITY = process.env.NEXT_PUBLIC_LEGAL_ENTITY?.trim() || "";

export const MAX_UPLOAD_MB = 100;
export const MAX_PAGES_HINT = "без жёсткого лимита по объёму пакета; списываются страницы с баланса";

export const DEMO_SOURCE_HREF = "/demos/demo-source.pdf";
export const DEMO_TRANSLATED_HREF = "/demos/demo-translated.pdf";

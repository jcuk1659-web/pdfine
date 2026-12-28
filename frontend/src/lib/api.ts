import { reachGoal } from "@/lib/metrika";
import type { DocumentPayload, EditorBlock, PublicConfig, UserMe } from "@/lib/types";

const TOKEN_KEY = "pdf_session_token";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function rememberToken(token: string): void {
  if (!token || typeof window === "undefined") return;
  sessionStorage.setItem(TOKEN_KEY, token);
}

export function sessionToken(): string {
  if (typeof window === "undefined") return "";
  return sessionStorage.getItem(TOKEN_KEY) || "";
}

export function apiPath(url: string): string {
  if (!url) return url;
  if (url.startsWith("/")) return url;
  try {
    const parsed = new URL(url);
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return url;
  }
}

async function errorMessage(response: Response): Promise<string> {
  const raw = await response.text();
  try {
    const data = JSON.parse(raw) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.trim()) return data.detail;
  } catch {
    /* ответ без JSON */
  }
  if (response.status === 402) return "Недостаточно страниц на балансе.";
  const plain = raw.trim();
  if (plain && plain.length < 240 && !plain.startsWith("<")) return plain;
  if (response.status >= 500) return "Сервер перевода ответил ошибкой. Попробуйте ещё раз.";
  return "Не удалось выполнить запрос. Проверьте, что сервер запущен.";
}

export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const token = sessionToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "Нет связи с сервером перевода.");
  }
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  return (await response.json()) as T;
}

export function loadUser(): Promise<UserMe> {
  return apiJson<UserMe>("/api/user/me");
}

export function loadConfig(): Promise<PublicConfig> {
  return apiJson<PublicConfig>("/api/public/config");
}

const CHECKOUT_BALANCE_KEY = "pdf_checkout_balance";

/** Remember the balance from before YooKassa so the return can count a real payment. */
export function rememberCheckoutBalance(balance: number): void {
  if (typeof window === "undefined") return;
  sessionStorage.setItem(CHECKOUT_BALANCE_KEY, String(balance));
}

/** Balance saved before checkout, or null if this visit did not start a payment. */
export function checkoutBalanceBefore(): number | null {
  if (typeof window === "undefined") return null;
  const raw = sessionStorage.getItem(CHECKOUT_BALANCE_KEY);
  if (raw === null || raw === "") return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

export function clearCheckoutBalance(): void {
  if (typeof window === "undefined") return;
  sessionStorage.removeItem(CHECKOUT_BALANCE_KEY);
}

/** Fire payment_success only when the balance grew after a checkout started on this visit. */
export function notePaymentSuccess(balance: number): void {
  const before = checkoutBalanceBefore();
  if (before === null) return;
  if (balance > before) reachGoal("payment_success");
  clearCheckoutBalance();
}

export function createPayment(
  packId: string,
  packCount = 1,
  returnPath?: string,
  balanceBefore?: number | null,
): Promise<{ confirmation_url: string }> {
  if (typeof balanceBefore === "number") rememberCheckoutBalance(balanceBefore);
  return apiJson<{ confirmation_url: string }>("/api/payments/create", {
    method: "POST",
    body: JSON.stringify({ pack_id: packId, pack_count: packCount, return_path: returnPath }),
  }).then((created) => {
    reachGoal("payment_start");
    return created;
  });
}

export function continueTranslation(documentId: string): Promise<DocumentPayload> {
  return apiJson<DocumentPayload>(`/api/documents/${documentId}/continue`, { method: "POST" });
}

export function syncPayments(): Promise<{ pages_balance: number }> {
  return apiJson<{ pages_balance: number }>("/api/payments/sync", { method: "POST" });
}

export function uploadPdf(
  file: File,
  profile: string,
  sourceLang: string,
  targetLang: string,
  pageFrom?: string,
  pageTo?: string,
): Promise<DocumentPayload> {
  const body = new FormData();
  body.append("file", file);
  body.append("profile", profile);
  body.append("source_lang", sourceLang);
  body.append("target_lang", targetLang);
  if (pageFrom?.trim()) body.append("page_from", pageFrom.trim());
  if (pageTo?.trim()) body.append("page_to", pageTo.trim());
  return apiJson<DocumentPayload>("/api/upload", { method: "POST", body }).then((uploaded) => {
    reachGoal("pdf_upload");
    return uploaded;
  });
}

export function loadDocument(documentId: string): Promise<DocumentPayload> {
  return apiJson<DocumentPayload>(`/api/documents/${documentId}`);
}

export function rebuildPdf(
  documentId: string,
  blocks: EditorBlock[],
): Promise<DocumentPayload> {
  return apiJson<DocumentPayload>(`/api/rebuild/${documentId}`, {
    method: "POST",
    body: JSON.stringify({ blocks }),
  });
}

export async function downloadPdf(url: string, filename: string): Promise<void> {
  const headers = new Headers();
  const token = sessionToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(apiPath(url), { headers, credentials: "include" });
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(objectUrl);
}

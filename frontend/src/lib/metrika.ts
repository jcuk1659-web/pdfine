/** Yandex Metrika helpers. The counter id is public and comes from the frontend env. */

export const METRIKA_ID = (process.env.NEXT_PUBLIC_YANDEX_METRIKA_ID || "").trim();

type MetrikaFn = ((id: number, method: string, ...args: unknown[]) => void) & {
  a?: unknown[];
  l?: number;
};

declare global {
  interface Window {
    ym?: MetrikaFn;
  }
}

function counterId(): number | null {
  if (!/^\d+$/.test(METRIKA_ID)) return null;
  return Number(METRIKA_ID);
}

/** Queue calls until tag.js loads, using the same stub as the official snippet. */
function ensureStub(): MetrikaFn | null {
  if (typeof window === "undefined") return null;
  if (typeof window.ym === "function") return window.ym;
  const stub: MetrikaFn = function (...args: unknown[]) {
    (stub.a = stub.a || []).push(args);
  };
  stub.l = Date.now();
  window.ym = stub;
  return stub;
}

function ymCall(method: string, ...args: unknown[]): void {
  const id = counterId();
  const ym = ensureStub();
  if (id === null || ym === null) return;
  ym(id, method, ...args);
}

/** Send a JavaScript goal. Safe to call before the counter script loads. */
export function reachGoal(goal: string): void {
  ymCall("reachGoal", goal);
}

/** Record a client-side route change. The first page view is sent by init. */
export function metrikaHit(path: string): void {
  ymCall("hit", path);
}

"use client";

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type RefObject,
} from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Popover } from "@base-ui/react/popover";
import { ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Loader2, Minus, Plus } from "lucide-react";

import { PricingDialog } from "@/components/pricing-dialog";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  apiPath,
  continueTranslation,
  createPayment,
  downloadPdf,
  loadConfig,
  loadDocument,
  checkoutBalanceBefore,
  loadUser,
  notePaymentSuccess,
  rebuildPdf,
  rememberToken,
  syncPayments,
} from "@/lib/api";
import { reachGoal } from "@/lib/metrika";
import { pagesAccusative, pagesLeftPhrase, pagesWord } from "@/lib/languages";
import { formatRub, quotePages } from "@/lib/pricing";
import type { DocumentPayload, EditorBlock, PageMetric, PublicConfig, UserMe } from "@/lib/types";

function pagesToBuy(remaining: number, balance: number): number {
  return Math.max(0, remaining - Math.max(0, balance));
}

function pagesDue(document: DocumentPayload): number {
  if (typeof document.pages_due === "number") return document.pages_due;
  return Math.max(0, document.total_pages - document.translated_pages);
}

function paywallOfferText(remaining: number, balance: number): string {
  const need = pagesToBuy(remaining, balance);
  if (need <= 0) {
    return `${pagesLeftPhrase(remaining)}. На балансе хватает страниц, перевод продолжится с того же файла.`;
  }
  const quote = quotePages(need);
  if (quote.raisedToMin) {
    return `${pagesLeftPhrase(remaining)}. Минимальная оплата — ${formatRub(quote.priceRub)} за ${quote.pages} страниц, лишние останутся на балансе.`;
  }
  return `${pagesLeftPhrase(remaining)}. Чтобы скачать весь файл, оплатите ${quote.pages} ${pagesAccusative(quote.pages)} за ${formatRub(quote.priceRub)}.`;
}

function buyRestLabel(remaining: number, balance: number): string {
  const need = pagesToBuy(remaining, balance);
  if (need <= 0) return "Доперевести и скачать";
  return `Доперевести за ${formatRub(quotePages(need).priceRub)}`;
}

async function syncPaidBalance(before: number): Promise<number> {
  let balance = before;
  for (let attempt = 0; attempt < 6; attempt += 1) {
    const synced = await syncPayments();
    balance = synced.pages_balance;
    if (balance > before) return balance;
    await new Promise((resolve) => window.setTimeout(resolve, 1200));
  }
  return balance;
}

function channel(value: number): number {
  const scaled = value <= 1 ? value * 255 : value;
  return Math.max(0, Math.min(255, Math.round(scaled)));
}

function rgb(color: number[] | null | undefined, fallback: string): string {
  if (!color || color.length < 3) return fallback;
  return `rgb(${channel(color[0])}, ${channel(color[1])}, ${channel(color[2])})`;
}

function stepFontSize(value: number, delta: number): number {
  const next = Math.round((value + delta) * 2) / 2;
  return Math.min(28, Math.max(4.5, next));
}

const NUDGE_STEP_PT = 2;

function shiftBBox(
  bbox: number[],
  dx: number,
  dy: number,
  pageWidth: number,
  pageHeight: number,
): number[] {
  const x0 = bbox[0] ?? 0;
  const y0 = bbox[1] ?? 0;
  const width = (bbox[2] ?? x0) - x0;
  const height = (bbox[3] ?? y0) - y0;
  let nextX = x0 + dx;
  let nextY = y0 + dy;
  if (pageWidth > 0) {
    nextX = Math.min(Math.max(0, nextX), Math.max(0, pageWidth - Math.max(width, 0)));
  }
  if (pageHeight > 0) {
    nextY = Math.min(Math.max(0, nextY), Math.max(0, pageHeight - Math.max(height, 0)));
  }
  return [nextX, nextY, nextX + width, nextY + height];
}

const measureCanvas: { ctx: CanvasRenderingContext2D | null } = { ctx: null };

function measureContext(): CanvasRenderingContext2D | null {
  if (measureCanvas.ctx) return measureCanvas.ctx;
  if (typeof document === "undefined") return null;
  measureCanvas.ctx = document.createElement("canvas").getContext("2d");
  return measureCanvas.ctx;
}

function wrapLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const lines: string[] = [];
  for (const paragraph of text.split("\n")) {
    const words = paragraph.split(/\s+/).filter(Boolean);
    if (words.length === 0) {
      lines.push("");
      continue;
    }
    let current = "";
    const pushWord = (word: string) => {
      let chunk = "";
      for (const char of word) {
        const trial = chunk + char;
        if (!chunk || ctx.measureText(trial).width <= maxWidth) {
          chunk = trial;
          continue;
        }
        lines.push(chunk);
        chunk = char;
      }
      current = chunk;
    };
    for (const word of words) {
      const next = current ? `${current} ${word}` : word;
      if (!current || ctx.measureText(next).width <= maxWidth) {
        current = next;
        continue;
      }
      lines.push(current);
      current = "";
      if (ctx.measureText(word).width <= maxWidth) current = word;
      else pushWord(word);
    }
    if (current) lines.push(current);
  }
  return lines.length > 0 ? lines : [""];
}

function fitText(
  text: string,
  width: number,
  height: number,
  maxPx: number,
  bold: boolean,
): { fontPx: number; lines: number } {
  const ceiling = Math.max(maxPx, 1);
  const ctx = measureContext();
  if (!ctx || width < 2 || height < 2) return { fontPx: ceiling, lines: 1 };
  const weight = bold ? 700 : 500;
  const floor = Math.min(5, ceiling);
  let low = floor;
  let high = ceiling;
  let best = { fontPx: floor, lines: 1 };
  for (let step = 0; step < 14; step += 1) {
    const mid = (low + high) / 2;
    ctx.font = `${weight} ${mid}px Arial, "Segoe UI", sans-serif`;
    const lines = wrapLines(ctx, text, Math.max(width - 2, 1));
    if (lines.length * mid * 1.15 <= height + 0.6) {
      best = { fontPx: mid, lines: lines.length };
      low = mid;
    } else {
      high = mid;
    }
    if (high - low < 0.2) break;
  }
  return best;
}

function contentBox(
  text: string,
  fontPx: number,
  bold: boolean,
  originWidthPx: number,
): { width: number; height: number; lines: number } {
  const ctx = measureContext();
  const lineHeight = fontPx * 1.15;
  if (!ctx) return { width: originWidthPx, height: lineHeight, lines: 1 };
  const weight = bold ? 700 : 500;
  ctx.font = `${weight} ${fontPx}px Arial, "Segoe UI", sans-serif`;
  const wrapWidth = Math.max(originWidthPx, 8);
  const lines = wrapLines(ctx, text, wrapWidth);
  let widest = 0;
  for (const line of lines) widest = Math.max(widest, ctx.measureText(line).width);
  return {
    width: Math.max(originWidthPx, widest + 4),
    height: Math.max(lineHeight, lines.length * lineHeight + 2),
    lines: Math.max(lines.length, 1),
  };
}

const COLUMN_X0_PT = 60;
const TABLE_CLEARANCE_PT = 6;
const FLOW_GAP_PT = 30;

function bboxHeight(bbox: number[]): number {
  if (bbox.length < 4) return 0;
  return Math.max(bbox[3] - bbox[1], 0);
}

function sameColumn(upper: number[], lower: number[]): boolean {
  return Math.abs(lower[0] - upper[0]) <= COLUMN_X0_PT;
}

function sharesColumnRun(
  source: EditorBlock,
  target: EditorBlock,
  group: EditorBlock[],
  origins: Map<string, number[]>,
): boolean {
  if (source.in_table || target.in_table) return false;
  const sourceOrigin = origins.get(source.id) ?? source.bbox;
  const targetOrigin = origins.get(target.id) ?? target.bbox;
  if (targetOrigin[1] <= sourceOrigin[1] + 1.5) return false;
  if (!sameColumn(sourceOrigin, targetOrigin)) return false;
  const between = group
    .filter((block) => {
      if (block.id === source.id || block.id === target.id || block.in_table) return false;
      const origin = origins.get(block.id) ?? block.bbox;
      return origin[1] > sourceOrigin[1] + 1.5 && origin[1] < targetOrigin[1] - 0.5 && sameColumn(sourceOrigin, origin);
    })
    .map((block) => origins.get(block.id) ?? block.bbox)
    .sort((a, b) => a[1] - b[1]);
  let previousBottom = sourceOrigin[3];
  for (const origin of between) {
    if (origin[1] - previousBottom > FLOW_GAP_PT) return false;
    previousBottom = Math.max(previousBottom, origin[3]);
  }
  return targetOrigin[1] - previousBottom <= FLOW_GAP_PT;
}

function nearestTableTop(blockTop: number, tops: number[]): number | null {
  let best: number | null = null;
  for (const top of tops) {
    if (top <= blockTop + 1) continue;
    if (best === null || top < best) best = top;
  }
  return best;
}

function capsEqual(left: ReadonlyMap<string, number>, right: ReadonlyMap<string, number>): boolean {
  if (left.size !== right.size) return false;
  for (const [key, value] of left) {
    const other = right.get(key);
    if (other === undefined || Math.abs(other - value) > 0.01) return false;
  }
  return true;
}

type FlowPlacement = {
  blocks: EditorBlock[];
  changed: boolean;
  caps: Map<string, number>;
  safeFont: Map<string, number>;
};

function applyMeasuredFlow(
  blocks: EditorBlock[],
  origins: Map<string, number[]>,
  measuredPx: Map<string, number>,
  pxPerPt: number,
  safeFont: ReadonlyMap<string, number>,
  fontCaps: ReadonlyMap<string, number>,
): FlowPlacement {
  const nextSafe = new Map(safeFont);
  const nextCaps = new Map(fontCaps);
  if (pxPerPt <= 0) return { blocks, changed: false, caps: nextCaps, safeFont: nextSafe };
  const byPage = new Map<number, EditorBlock[]>();
  for (const block of blocks) {
    const group = byPage.get(block.page_index);
    if (group) group.push(block);
    else byPage.set(block.page_index, [block]);
  }
  const placed = new Map<string, number[]>();
  const revertedFont = new Map<string, number>();
  for (const group of byPage.values()) {
    const growth = new Map<string, number>();
    for (const block of group) {
      const origin = origins.get(block.id) ?? block.bbox;
      const actual = measuredPx.get(block.id);
      const deltaPx = actual === undefined ? 0 : actual - bboxHeight(origin) * pxPerPt;
      growth.set(block.id, deltaPx > 2 ? deltaPx / pxPerPt : 0);
    }
    const rawShift = new Map<string, number>();
    for (const block of group) {
      let shift = 0;
      if (!block.in_table) {
        for (const other of group) {
          if (other.id === block.id) continue;
          const extra = growth.get(other.id) ?? 0;
          if (extra <= 0) continue;
          if (!sharesColumnRun(other, block, group, origins)) continue;
          shift += extra;
        }
      }
      rawShift.set(block.id, shift);
    }
    const tops: number[] = [];
    for (const block of group) {
      if (!block.in_table) continue;
      tops.push((origins.get(block.id) ?? block.bbox)[1] ?? 0);
    }
    const culprits = new Set<string>();
    let minSlack = Number.POSITIVE_INFINITY;
    const shift = new Map<string, number>();
    const heightOf = new Map<string, number>();
    for (const block of group) {
      const origin = origins.get(block.id) ?? block.bbox;
      const own = growth.get(block.id) ?? 0;
      let height = bboxHeight(origin) + own;
      let move = rawShift.get(block.id) ?? 0;
      if (!block.in_table) {
        const tableTop = nearestTableTop(origin[1] ?? 0, tops);
        if (tableTop !== null) {
          const limit = Math.max(tableTop - TABLE_CLEARANCE_PT, origin[3] ?? 0);
          const rawBottom = (origin[1] ?? 0) + move + height;
          minSlack = Math.min(minSlack, limit - rawBottom);
          if (rawBottom > limit + 0.05) {
            if ((origin[1] ?? 0) + height > limit) {
              height = Math.max(bboxHeight(origin), limit - (origin[1] ?? 0));
              move = 0;
            } else {
              move = Math.max(0, limit - (origin[1] ?? 0) - height);
            }
            if (own > 0) culprits.add(block.id);
            for (const other of group) {
              if ((growth.get(other.id) ?? 0) <= 0 || other.id === block.id) continue;
              if (sharesColumnRun(other, block, group, origins)) culprits.add(other.id);
            }
          }
        }
      }
      shift.set(block.id, move);
      heightOf.set(block.id, height);
    }
    if (culprits.size > 0) {
      for (const id of culprits) {
        const block = group.find((item) => item.id === id);
        if (!block) continue;
        const safe = safeFont.get(id);
        const cap = safe !== undefined ? Math.min(safe, block.font_size) : block.font_size;
        nextCaps.set(id, cap);
        if (block.font_size > cap + 0.01) revertedFont.set(id, cap);
      }
    } else if (minSlack > 1) {
      for (const block of group) nextCaps.delete(block.id);
    }
    for (const block of group) {
      if (!culprits.has(block.id)) nextSafe.set(block.id, block.font_size);
      const origin = origins.get(block.id) ?? block.bbox;
      const move = shift.get(block.id) ?? 0;
      const y0 = (origin[1] ?? 0) + move;
      const height = heightOf.get(block.id) ?? bboxHeight(origin);
      placed.set(block.id, [block.bbox[0] ?? 0, y0, block.bbox[2] ?? 0, y0 + height]);
    }
  }
  let changed = false;
  const next = blocks.map((block) => {
    const bbox = placed.get(block.id);
    const font = revertedFont.get(block.id);
    if (!bbox) return block;
    const fontChanged = font !== undefined && Math.abs(font - block.font_size) > 0.01;
    const bboxChanged = bbox.some((value, index) => Math.abs(value - (block.bbox[index] ?? 0)) > 0.05);
    if (!fontChanged && !bboxChanged) return block;
    changed = true;
    return { ...block, ...(fontChanged ? { font_size: font } : {}), bbox };
  });
  return { blocks: changed ? next : blocks, changed, caps: nextCaps, safeFont: nextSafe };
}

function useFittedFont(
  ref: RefObject<HTMLElement | null>,
  text: string,
  maxPx: number,
  bold: boolean,
  exact: boolean,
): { fontPx: number; lines: number } {
  const [fit, setFit] = useState({ fontPx: Math.max(maxPx, 1), lines: 1 });
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => {
      if (exact) {
        const width = Math.max(element.clientWidth, 8);
        const ctx = measureContext();
        let lines = 1;
        if (ctx) {
          ctx.font = `${bold ? 700 : 500} ${maxPx}px Arial, "Segoe UI", sans-serif`;
          lines = wrapLines(ctx, text, width).length;
        }
        const span = element.querySelector("span");
        if (span) span.style.fontSize = `${maxPx}px`;
        const next = { fontPx: maxPx, lines: Math.max(lines, 1) };
        setFit((prev) =>
          Math.abs(prev.fontPx - next.fontPx) < 0.05 && prev.lines === next.lines ? prev : next,
        );
        return;
      }
      const estimated = fitText(text, element.clientWidth, element.clientHeight, maxPx, bold);
      const span = element.querySelector("span");
      let fontPx = estimated.fontPx;
      let lines = estimated.lines;
      if (span) {
        span.style.fontSize = `${fontPx}px`;
        const floor = Math.min(3, fontPx);
        while (fontPx > floor && span.scrollHeight > element.clientHeight + 0.5) {
          fontPx -= 0.2;
          span.style.fontSize = `${fontPx}px`;
        }
        if (span.scrollHeight > fontPx * 1.4) lines = Math.max(lines, 2);
      }
      const next = { fontPx, lines };
      setFit((prev) =>
        Math.abs(prev.fontPx - next.fontPx) < 0.15 && prev.lines === next.lines ? prev : next,
      );
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, text, maxPx, bold, exact]);
  return fit;
}

function previewSrc(url: string, revision: number): string {
  const path = apiPath(url);
  const join = path.includes("?") ? "&" : "?";
  return `${path}${join}v=${revision}`;
}

export function EditorScreen({ documentId }: { documentId: string }) {
  const searchParams = useSearchParams();
  const queryToken = searchParams.get("token") || "";
  const paymentReturn = searchParams.get("payment") === "return";
  const [document, setDocument] = useState<DocumentPayload | null>(null);
  const [blocks, setBlocks] = useState<EditorBlock[]>([]);
  const blocksRef = useRef<EditorBlock[]>([]);
  blocksRef.current = blocks;
  const originsRef = useRef<Map<string, number[]>>(new Map());
  const heightsRef = useRef<Map<string, number>>(new Map());
  const scaleRef = useRef(1);
  const measureFrame = useRef(0);
  const safeFontRef = useRef<Map<string, number>>(new Map());
  const capsRef = useRef<Map<string, number>>(new Map());
  const [fontCaps, setFontCaps] = useState<Map<string, number>>(new Map());
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [user, setUser] = useState<UserMe | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [pricingOpen, setPricingOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const freeTailStarted = useRef(false);

  useEffect(() => {
    if (queryToken) rememberToken(queryToken);
    let cancelled = false;
    setLoading(true);
    Promise.all([loadDocument(documentId), loadUser(), loadConfig()])
      .then(([doc, me, cfg]) => {
        if (cancelled) return;
        rememberToken(me.session_token);
        setDocument(doc);
        blocksRef.current = doc.blocks;
        originsRef.current = new Map(doc.blocks.map((block) => [block.id, [...block.bbox]]));
        heightsRef.current = new Map();
        safeFontRef.current = new Map(doc.blocks.map((block) => [block.id, block.font_size]));
        capsRef.current = new Map();
        setFontCaps(new Map());
        setBlocks(doc.blocks);
        setPage(doc.previews[0]?.page ?? doc.original_previews[0]?.page ?? 1);
        setUser(me);
        setConfig(cfg);
        setError(doc.error_message || "");
        if (paymentReturn) {
          const before = checkoutBalanceBefore() ?? me.pages_balance;
          void syncPaidBalance(before)
            .then(async (balance) => {
              if (cancelled) return;
              if (balance > before) notePaymentSuccess(balance);
              setUser((current) => (current ? { ...current, pages_balance: balance } : current));
              window.history.replaceState({}, "", `/editor/${documentId}`);
              let currentDoc = doc;
              while (!cancelled && currentDoc.status === "translating") {
                await new Promise((resolve) => window.setTimeout(resolve, 1500));
                currentDoc = await loadDocument(documentId);
                if (cancelled) return;
                setDocument(currentDoc);
                blocksRef.current = currentDoc.blocks;
                originsRef.current = new Map(currentDoc.blocks.map((block) => [block.id, [...block.bbox]]));
                heightsRef.current = new Map();
                safeFontRef.current = new Map(currentDoc.blocks.map((block) => [block.id, block.font_size]));
                capsRef.current = new Map();
                setFontCaps(new Map());
                setBlocks(currentDoc.blocks);
                setRevision((value) => value + 1);
              }
              if (pagesDue(currentDoc) > 0 && balance > 0) {
                setBusy(true);
                try {
                  const continued = await continueTranslation(documentId);
                  if (cancelled) return;
                  setDocument(continued);
                  blocksRef.current = continued.blocks;
                  originsRef.current = new Map(continued.blocks.map((block) => [block.id, [...block.bbox]]));
                  heightsRef.current = new Map();
                  safeFontRef.current = new Map(continued.blocks.map((block) => [block.id, block.font_size]));
                  capsRef.current = new Map();
                  setFontCaps(new Map());
                  setBlocks(continued.blocks);
                  setRevision((value) => value + 1);
                  setUser((current) =>
                    current
                      ? { ...current, pages_balance: continued.pages_balance ?? balance }
                      : current,
                  );
                } catch (err: unknown) {
                  if (!cancelled) {
                    setError(err instanceof ApiError ? err.message : "Не удалось продолжить перевод.");
                    setPricingOpen(true);
                  }
                } finally {
                  if (!cancelled) setBusy(false);
                }
              } else if (pagesDue(currentDoc) > 0) {
                setPricingOpen(true);
              } else if (currentDoc.translated_pages < currentDoc.total_pages) {
                setBusy(true);
                try {
                  const continued = await continueTranslation(documentId);
                  if (cancelled) return;
                  setDocument(continued);
                  blocksRef.current = continued.blocks;
                  originsRef.current = new Map(continued.blocks.map((block) => [block.id, [...block.bbox]]));
                  heightsRef.current = new Map();
                  safeFontRef.current = new Map(continued.blocks.map((block) => [block.id, block.font_size]));
                  capsRef.current = new Map();
                  setFontCaps(new Map());
                  setBlocks(continued.blocks);
                  setRevision((value) => value + 1);
                } catch (err: unknown) {
                  if (!cancelled) {
                    setError(err instanceof ApiError ? err.message : "Не удалось продолжить перевод.");
                  }
                } finally {
                  if (!cancelled) setBusy(false);
                }
              }
            })
            .catch(() => undefined);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : "Не удалось открыть документ.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [documentId, queryToken, paymentReturn]);

  useEffect(() => {
    if (!document || document.status !== "translating") return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      void loadDocument(documentId)
        .then((doc) => {
          if (cancelled) return;
          setDocument(doc);
          blocksRef.current = doc.blocks;
          originsRef.current = new Map(doc.blocks.map((block) => [block.id, [...block.bbox]]));
          heightsRef.current = new Map();
          safeFontRef.current = new Map(doc.blocks.map((block) => [block.id, block.font_size]));
          capsRef.current = new Map();
          setFontCaps(new Map());
          setBlocks(doc.blocks);
          setRevision((value) => value + 1);
          if (doc.error_message) setError(doc.error_message);
        })
        .catch(() => undefined);
    }, 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [document?.status, documentId]);

  useEffect(() => {
    if (!document || document.status === "translating") return;
    if (pagesDue(document) > 0) reachGoal("paywall_view");
  }, [document?.status, document?.pages_due, document?.translated_pages, document?.total_pages]);

  useEffect(() => {
    freeTailStarted.current = false;
  }, [documentId]);

  useEffect(() => {
    if (!document || loading || busy || paying || paymentReturn) return;
    if (document.status === "translating") return;
    if (pagesDue(document) > 0) {
      freeTailStarted.current = false;
      return;
    }
    if (document.translated_pages >= document.total_pages) return;
    if (freeTailStarted.current) return;
    freeTailStarted.current = true;
    void continuePaidPages();
  }, [document, loading, busy, paying, paymentReturn]);

  const metric = document?.pages.find((item) => item.page === page);
  const original = document?.original_previews.find((item) => item.page === page);
  const layout = document?.layout_previews?.find((item) => item.page === page);
  const pageBlocks = useMemo(
    () => blocks.filter((block) => block.page_index === page - 1),
    [blocks, page],
  );
  const pages = useMemo(() => {
    const list = document?.previews.length
      ? document.previews
      : document?.original_previews ?? [];
    return [...list].sort((a, b) => a.page - b.page);
  }, [document?.previews, document?.original_previews]);

  const reportHeight = useCallback((id: string, offsetHeight: number, pxPerPt: number) => {
    if (pxPerPt <= 0 || offsetHeight <= 0) return;
    const previous = heightsRef.current.get(id);
    const scaleChanged = Math.abs(scaleRef.current - pxPerPt) > 0.01;
    if (previous !== undefined && Math.abs(previous - offsetHeight) < 1 && !scaleChanged) return;
    heightsRef.current.set(id, offsetHeight);
    scaleRef.current = pxPerPt;
    cancelAnimationFrame(measureFrame.current);
    measureFrame.current = requestAnimationFrame(() => {
      const result = applyMeasuredFlow(
        blocksRef.current,
        originsRef.current,
        heightsRef.current,
        scaleRef.current,
        safeFontRef.current,
        capsRef.current,
      );
      safeFontRef.current = result.safeFont;
      if (!capsEqual(capsRef.current, result.caps)) {
        capsRef.current = result.caps;
        setFontCaps(new Map(result.caps));
      }
      if (result.changed) {
        blocksRef.current = result.blocks;
        setBlocks(result.blocks);
      }
    });
  }, []);

  function updateBlock(id: string, patch: Partial<EditorBlock>) {
    setBlocks((current) => {
      const next = current.map((block) => (block.id === id ? { ...block, ...patch } : block));
      blocksRef.current = next;
      return next;
    });
  }

  function nudgeOrigin(id: string, dx: number, dy: number) {
    const origin = originsRef.current.get(id);
    if (!origin) return;
    originsRef.current.set(id, [origin[0] + dx, origin[1] + dy, origin[2] + dx, origin[3] + dy]);
  }

  function canGrowFont(id: string, nextFont: number, estimatedHeightPx: number, pxPerPt: number): boolean {
    const cap = capsRef.current.get(id);
    if (cap !== undefined && nextFont > cap + 0.01) return false;
    const scale = pxPerPt > 0 ? pxPerPt : scaleRef.current;
    if (scale <= 0) return true;
    const heights = new Map(heightsRef.current);
    heights.set(id, estimatedHeightPx);
    const result = applyMeasuredFlow(
      blocksRef.current,
      originsRef.current,
      heights,
      scale,
      safeFontRef.current,
      capsRef.current,
    );
    const nextCap = result.caps.get(id);
    if (nextCap !== undefined && nextFont > nextCap + 0.01) {
      const caps = new Map(capsRef.current);
      caps.set(id, nextCap);
      capsRef.current = caps;
      setFontCaps(caps);
      return false;
    }
    return true;
  }

  async function openNeededCheckout() {
    if (!document || paying) return;
    const balance = user?.pages_balance ?? document.pages_balance ?? 0;
    const need = pagesToBuy(pagesDue(document), balance);
    if (need <= 0) {
      void continuePaidPages();
      return;
    }
    const quote = quotePages(need);
    setPaying(true);
    setError("");
    reachGoal("buy_click");
    try {
      const created = await createPayment(
        quote.requestedPages,
        `/editor/${documentId}`,
        balance,
      );
      window.location.href = created.confirmation_url;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось открыть оплату.");
      setPaying(false);
    }
  }

  async function continuePaidPages() {
    if (!document) return;
    setBusy(true);
    setError("");
    try {
      const continued = await continueTranslation(documentId);
      setDocument(continued);
      blocksRef.current = continued.blocks;
      originsRef.current = new Map(continued.blocks.map((block) => [block.id, [...block.bbox]]));
      heightsRef.current = new Map();
      safeFontRef.current = new Map(continued.blocks.map((block) => [block.id, block.font_size]));
      capsRef.current = new Map();
      setFontCaps(new Map());
      setBlocks(continued.blocks);
      setRevision((value) => value + 1);
      if (typeof continued.pages_balance === "number") {
        setUser((current) =>
          current ? { ...current, pages_balance: continued.pages_balance ?? current.pages_balance } : current,
        );
      }
    } catch (err) {
      const apiError = err instanceof ApiError ? err : null;
      if (apiError?.status === 402) void openNeededCheckout();
      setError(apiError?.message || "Не удалось продолжить перевод.");
    } finally {
      setBusy(false);
    }
  }

  async function rebuildAndDownload() {
    if (!document) return;
    setBusy(true);
    setError("");
    try {
      const flowed = applyMeasuredFlow(
        blocksRef.current,
        originsRef.current,
        heightsRef.current,
        scaleRef.current,
        safeFontRef.current,
        capsRef.current,
      );
      safeFontRef.current = flowed.safeFont;
      capsRef.current = flowed.caps;
      setFontCaps(new Map(flowed.caps));
      blocksRef.current = flowed.blocks;
      setBlocks(flowed.blocks);
      const rebuilt = await rebuildPdf(documentId, flowed.blocks);
      setDocument((current) => (current ? { ...current, ...rebuilt, filename: current.filename } : rebuilt));
      blocksRef.current = rebuilt.blocks;
      originsRef.current = new Map(rebuilt.blocks.map((block) => [block.id, [...block.bbox]]));
      heightsRef.current = new Map();
      safeFontRef.current = new Map(rebuilt.blocks.map((block) => [block.id, block.font_size]));
      capsRef.current = new Map();
      setFontCaps(new Map());
      setBlocks(rebuilt.blocks);
      setRevision((value) => value + 1);
      const filename = `${document.filename.replace(/\.pdf$/i, "")}.ru.pdf`;
      await downloadPdf(rebuilt.download_url || `/api/download/${documentId}`, filename);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось пересобрать PDF.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="min-h-screen bg-[#F8F9FA] px-4 py-5 pb-28 sm:px-6">
      <div className="mx-auto flex w-full max-w-[1240px] flex-wrap items-center justify-between gap-3">
        <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-[#3C4953]">
          <ArrowLeft className="size-4" />
          К загрузке
        </Link>
        <p className="min-w-0 truncate text-sm font-semibold text-[#1B242C]">
          {document?.filename || "Документ"}
        </p>
        <button
          type="button"
          onClick={() => setPricingOpen(true)}
          className="inline-flex h-9 items-center gap-2 rounded-full bg-white px-3.5 text-sm font-medium shadow-[0_6px_18px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04]"
        >
          <span className="size-2 rounded-full bg-[#18757E]" />
          {user ? `${user.pages_balance} ${pagesWord(user.pages_balance)}` : "Баланс"}
        </button>
      </div>

      {loading ? (
        <p className="mx-auto mt-16 flex items-center justify-center gap-2 text-[#5E6A75]">
          <Loader2 className="size-4 animate-spin" />
          Открываю страницы…
        </p>
      ) : null}

      {!loading && error && !document ? (
        <p className="mx-auto mt-16 max-w-md text-center text-[#B42318]">{error}</p>
      ) : null}

      {document ? (
        <>
          {document.status === "translating" ? (
            <p className="mx-auto mt-4 max-w-[760px] rounded-[20px] bg-white px-4 py-3 text-center text-sm text-[#18757E] shadow-[0_12px_32px_rgba(24,117,126,0.10)] ring-1 ring-[#18757E]/20">
              Переводим страницу {Math.min(document.translated_pages + 1, document.charged_pages || document.translated_pages + 1)} из {document.charged_pages || document.translated_pages}. Первая страница уже открыта.
            </p>
          ) : null}

          {document.status !== "translating" && pagesDue(document) > 0 ? (
            <div className="mx-auto mt-4 flex w-full max-w-[760px] flex-col gap-3 rounded-[20px] bg-white px-4 py-4 shadow-[0_12px_32px_rgba(24,117,126,0.10)] ring-1 ring-[#18757E]/20 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm font-semibold text-[#1B242C]">
                  Переведены {document.translated_pages} из {document.total_pages} стр. Скачать можно после полного перевода.
                </p>
                <p className="mt-1 text-sm text-[#5E6A75]">
                  {busy
                    ? "Допереводим оставшиеся страницы этого файла…"
                    : paywallOfferText(pagesDue(document), user?.pages_balance ?? 0)}
                </p>
              </div>
              {(user?.pages_balance ?? document.pages_balance ?? 0) > 0 ? (
                <Button
                  type="button"
                  disabled={busy}
                  onClick={() => void continuePaidPages()}
                  className="h-11 shrink-0 rounded-xl bg-[#18757E] px-4 text-sm font-semibold text-white hover:bg-[#14656d]"
                >
                  {busy ? "Переводим…" : "Перевести остальное"}
                </Button>
              ) : (
                <div className="flex shrink-0 flex-col items-stretch gap-2 sm:items-end">
                  <Button
                    type="button"
                    disabled={busy || paying}
                    onClick={() => void openNeededCheckout()}
                    className="h-11 rounded-xl bg-[#18757E] px-4 text-sm font-semibold text-white hover:bg-[#14656d]"
                  >
                    {paying
                      ? "Открываю оплату…"
                      : buyRestLabel(pagesDue(document), user?.pages_balance ?? 0)}
                  </Button>
                  <button
                    type="button"
                    disabled={paying}
                    onClick={() => setPricingOpen(true)}
                    className="text-center text-sm font-medium text-[#18757E] sm:text-right"
                  >
                    Другое количество
                  </button>
                </div>
              )}
            </div>
          ) : null}

          {pages.length > 1 ? (
            <div className="mx-auto mt-4 flex max-w-[1240px] flex-wrap justify-center gap-2">
              {pages.map((item) => (
                <button
                  key={item.page}
                  type="button"
                  onClick={() => {
                    setPage(item.page);
                    setSelectedId(null);
                  }}
                  className={
                    item.page === page
                      ? "h-8 rounded-full bg-[#18757E] px-3 text-xs font-semibold text-white"
                      : "h-8 rounded-full bg-white px-3 text-xs font-medium text-[#3C4953] ring-1 ring-[#E6EBEF]"
                  }
                >
                  Стр. {item.page}
                </button>
              ))}
            </div>
          ) : null}

          <section className="mx-auto mt-5 grid w-full max-w-[1240px] items-start gap-5 lg:grid-cols-2">
            <SheetFrame caption="Оригинал">
              {original ? (
                // Превью отдаёт API с сессией в query; оптимизатор Next не передаёт cookie.
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={apiPath(original.url)}
                  alt={`Оригинал, страница ${page}`}
                  className="block h-auto w-full"
                />
              ) : (
                <EmptySheet metric={metric} text="Оригинал этой страницы не найден." />
              )}
            </SheetFrame>

            <SheetFrame caption="Перевод">
                <TranslatedCanvas
                src={layout ? previewSrc(layout.url, revision) : ""}
                metric={metric}
                blocks={pageBlocks}
                selectedId={selectedId}
                onSelect={setSelectedId}
                onCommit={updateBlock}
                onMeasure={reportHeight}
                onNudge={nudgeOrigin}
                canGrowFont={canGrowFont}
                fontCaps={fontCaps}
              />
            </SheetFrame>
          </section>

          <section className="mx-auto mt-5 w-full max-w-[760px] rounded-[24px] bg-white p-4 shadow-[0_18px_48px_rgba(27,36,44,0.08)] ring-1 ring-black/[0.04] sm:p-5">
            <p className="text-sm text-[#5E6A75]">
              Нажмите на текстовый блок справа: откроется окно, где можно поправить перевод, размер шрифта и положение блока.
            </p>

            {error && document ? <p className="mt-3 text-sm text-[#B42318]">{error}</p> : null}

            <Button
              type="button"
              disabled={busy || paying || document.status === "translating"}
              onClick={() => {
                if (pagesDue(document) > 0) {
                  if ((user?.pages_balance ?? 0) > 0) {
                    void continuePaidPages();
                    return;
                  }
                  void openNeededCheckout();
                  return;
                }
                if (document.translated_pages < document.total_pages) {
                  void continuePaidPages();
                  return;
                }
                void rebuildAndDownload();
              }}
              className="mt-4 h-12 w-full rounded-xl bg-[#18757E] text-base font-semibold text-white hover:bg-[#14656d]"
            >
              {busy || paying || document.status === "translating" ? <Loader2 className="animate-spin" /> : null}
              {document.status === "translating"
                ? "Допереводим остальные страницы…"
                : paying
                  ? "Открываю оплату…"
                  : pagesDue(document) > 0
                    ? (user?.pages_balance ?? 0) > 0
                      ? "Перевести остальное"
                      : buyRestLabel(pagesDue(document), user?.pages_balance ?? 0)
                    : document.translated_pages < document.total_pages
                      ? "Доперевести бесплатные страницы"
                    : "Пересобрать и скачать PDF"}
            </Button>
            {document.status !== "translating" &&
            pagesDue(document) > 0 &&
            (user?.pages_balance ?? 0) <= 0 ? (
              <button
                type="button"
                disabled={paying}
                onClick={() => setPricingOpen(true)}
                className="mt-3 w-full text-center text-sm font-medium text-[#18757E]"
              >
                Другое количество
              </button>
            ) : null}
          </section>
        </>
      ) : null}

      {document && document.status !== "translating" && pagesDue(document) > 0 ? (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-[#E6EBEF] bg-white/95 px-4 py-3 shadow-[0_-10px_30px_rgba(27,36,44,0.08)] backdrop-blur">
          <div className="mx-auto flex w-full max-w-[760px] flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-[#3C4953]">
              {paywallOfferText(
                pagesDue(document),
                user?.pages_balance ?? document.pages_balance ?? 0,
              )}
            </p>
            <Button
              type="button"
              disabled={busy || paying}
              onClick={() => {
                if ((user?.pages_balance ?? document.pages_balance ?? 0) > 0) {
                  void continuePaidPages();
                  return;
                }
                void openNeededCheckout();
              }}
              className="h-11 shrink-0 rounded-xl bg-[#18757E] px-4 text-sm font-semibold text-white hover:bg-[#14656d]"
            >
              {paying
                ? "Открываю оплату…"
                : (user?.pages_balance ?? document.pages_balance ?? 0) > 0
                  ? "Перевести остальное"
                  : buyRestLabel(
                      pagesDue(document),
                      user?.pages_balance ?? document.pages_balance ?? 0,
                    )}
            </Button>
          </div>
        </div>
      ) : null}

      <PricingDialog
        key={`${pricingOpen ? "open" : "closed"}-${
          document && pagesDue(document) > 0
            ? Math.max(0, pagesDue(document) - (user?.pages_balance ?? 0))
            : 0
        }`}
        open={pricingOpen}
        onOpenChange={setPricingOpen}
        balance={user?.pages_balance ?? document?.pages_balance ?? null}
        returnPath={`/editor/${documentId}`}
        neededPages={
          document && pagesDue(document) > 0
            ? Math.max(0, pagesDue(document) - (user?.pages_balance ?? 0))
            : 0
        }
      />
    </main>
  );
}

function SheetFrame({ caption, children }: { caption: string; children: ReactNode }) {
  return (
    <figure>
      <figcaption className="mb-2 text-center text-[11px] font-semibold tracking-[0.08em] text-[#6A7681] uppercase">
        {caption}
      </figcaption>
      <div className="overflow-hidden rounded-[22px] bg-white shadow-[0_18px_48px_rgba(27,36,44,0.08)] ring-1 ring-black/[0.04]">
        {children}
      </div>
    </figure>
  );
}

function EmptySheet({ metric, text }: { metric: PageMetric | undefined; text: string }) {
  return (
    <div
      className="grid place-items-center px-6 text-center text-sm text-[#6A7681]"
      style={{ aspectRatio: metric ? `${metric.width} / ${metric.height}` : "1 / 1.414" }}
    >
      {text}
    </div>
  );
}

function TranslatedCanvas({
  src,
  metric,
  blocks,
  selectedId,
  onSelect,
  onCommit,
  onMeasure,
  onNudge,
  canGrowFont,
  fontCaps,
}: {
  src: string;
  metric: PageMetric | undefined;
  blocks: EditorBlock[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onCommit: (id: string, patch: Partial<EditorBlock>) => void;
  onMeasure: (id: string, offsetHeight: number, pxPerPt: number) => void;
  onNudge: (id: string, dx: number, dy: number) => void;
  canGrowFont: (id: string, nextFont: number, estimatedHeightPx: number, pxPerPt: number) => boolean;
  fontCaps: ReadonlyMap<string, number>;
}) {
  const imgRef = useRef<HTMLImageElement>(null);
  const [scale, setScale] = useState(1);

  useEffect(() => {
    const image = imgRef.current;
    if (!image || !metric) return;
    const update = () => {
      if (image.clientWidth > 0) setScale(image.clientWidth / metric.width);
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(image);
    return () => observer.disconnect();
  }, [metric, src]);

  if (!src) {
    return <EmptySheet metric={metric} text="Макет страницы ещё не готов." />;
  }

  return (
    <div className="relative">
      {/* Превью перевода приходит с API и обновляется после пересборки. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img ref={imgRef} src={src} alt="Макет страницы без текста" className="block h-auto w-full" />
      <div className="absolute inset-0">
        {blocks.map((block) => {
          if (!metric || block.bbox.length < 4) return null;
          const [x0, y0, x1, y1] = block.bbox;
          return (
            <OverlayBlock
              key={block.id}
              block={block}
              imageRef={imgRef}
              selected={block.id === selectedId}
              scale={scale}
              box={{
                left: `${(x0 / metric.width) * 100}%`,
                top: `${(y0 / metric.height) * 100}%`,
                width: `${Math.max((x1 - x0) / metric.width, 0) * 100}%`,
                height: `${Math.max((y1 - y0) / metric.height, 0) * 100}%`,
              }}
              onSelect={onSelect}
              onCommit={onCommit}
              onMeasure={onMeasure}
              onNudge={onNudge}
              canGrowFont={canGrowFont}
              maxFont={fontCaps.get(block.id)}
              pageWidth={metric.width}
              pageHeight={metric.height}
            />
          );
        })}
      </div>
    </div>
  );
}

function OverlayBlock({
  block,
  imageRef,
  selected,
  scale,
  box,
  pageWidth,
  pageHeight,
  maxFont,
  onSelect,
  onCommit,
  onMeasure,
  onNudge,
  canGrowFont,
}: {
  block: EditorBlock;
  imageRef: RefObject<HTMLImageElement | null>;
  selected: boolean;
  scale: number;
  box: { left: string; top: string; width: string; height: string };
  pageWidth: number;
  pageHeight: number;
  maxFont: number | undefined;
  onSelect: (id: string | null) => void;
  onCommit: (id: string, patch: Partial<EditorBlock>) => void;
  onMeasure: (id: string, offsetHeight: number, pxPerPt: number) => void;
  onNudge: (id: string, dx: number, dy: number) => void;
  canGrowFont: (id: string, nextFont: number, estimatedHeightPx: number, pxPerPt: number) => boolean;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  const origin = useRef(block.bbox);
  const bboxRef = useRef(block.bbox);
  useEffect(() => {
    bboxRef.current = block.bbox;
  }, [block.bbox]);
  const initialFont = useRef(block.font_size);
  const text = block.translation || block.text;
  const textColor = rgb(block.color, "#1B242C");
  const [draft, setDraft] = useState(block.translation);
  const [fontSize, setFontSize] = useState(block.font_size);
  const fontRef = useRef(fontSize);
  fontRef.current = fontSize;
  const sized = selected || Math.abs(block.font_size - initialFont.current) > 0.05;
  const chosenPt = selected ? fontSize : block.font_size;
  const chosenPx = Math.max(chosenPt * scale, 1);
  const fit = useFittedFont(ref, text, sized ? chosenPx : Math.max(block.font_size * scale, 1), block.bold, sized);
  const align = block.align === 1 ? "center" : block.align === 2 ? "right" : "left";
  const originWidthPt = Math.max(origin.current[2] - origin.current[0], 1);
  const originHeightPt = Math.max(origin.current[3] - origin.current[1], 1);
  const boxWidthPt = Math.max(block.bbox[2] - block.bbox[0], originWidthPt);
  const grown = sized ? contentBox(text, chosenPx, block.bold, boxWidthPt * scale) : null;

  useEffect(() => {
    if (!selected) return;
    setDraft(block.translation);
  }, [selected, block.id, block.translation]);

  useEffect(() => {
    fontRef.current = block.font_size;
    setFontSize((current) => (Math.abs(current - block.font_size) < 0.01 ? current : block.font_size));
  }, [block.font_size]);

  useLayoutEffect(() => {
    const element = ref.current;
    if (!element || scale <= 0) return;
    const publish = () => {
      const textNode = element.querySelector("[data-block-text]");
      const rendered = Math.max(element.offsetHeight, textNode instanceof HTMLElement ? textNode.offsetHeight : 0);
      onMeasure(block.id, rendered, scale);
    };
    publish();
    const observer = new ResizeObserver(publish);
    observer.observe(element);
    const textNode = element.querySelector("[data-block-text]");
    if (textNode) observer.observe(textNode);
    return () => observer.disconnect();
  }, [block.id, onMeasure, scale, chosenPx, text, box.width, box.height]);

  function commitBox(widthPx: number, nextFont: number, saveTranslation = false) {
    const [x0, y0, , y1] = bboxRef.current;
    const widthPt = Math.max(8, widthPx / Math.max(scale, 0.01));
    const bbox = [x0, y0, x0 + widthPt, y1];
    bboxRef.current = bbox;
    onCommit(block.id, {
      font_size: nextFont,
      ...(saveTranslation ? { translation: draft } : {}),
      bbox,
    });
  }

  function commitSize(next: number) {
    if (next > fontRef.current + 0.01) {
      const nextPx = Math.max(next * scale, 1);
      const estimated = contentBox(text, nextPx, block.bold, boxWidthPt * scale).height;
      if (!canGrowFont(block.id, next, estimated, scale)) return;
    }
    fontRef.current = next;
    setFontSize(next);
    commitBox(boxWidthPt * scale, next);
  }

  function nudge(dx: number, dy: number) {
    const bbox = shiftBBox(bboxRef.current, dx, dy, pageWidth, pageHeight);
    bboxRef.current = bbox;
    onNudge(block.id, dx, dy);
    onCommit(block.id, { bbox });
  }

  const fontBlocked = maxFont !== undefined && fontSize + 0.49 > maxFont;

  const iconButton = "grid size-8 place-items-center rounded-lg bg-[#F4F6F8] text-[#1B242C] hover:bg-[#E7EEF2]";

  function onResizePointerDown(event: ReactPointerEvent<HTMLSpanElement>) {
    event.preventDefault();
    event.stopPropagation();
    const element = ref.current;
    if (!element) return;
    const startX = event.clientX;
    const startWidth = element.getBoundingClientRect().width;
    const bounds = imageRef.current?.getBoundingClientRect();
    const blockBox = element.getBoundingClientRect();
    const maxWidth = bounds ? Math.max(48, bounds.right - blockBox.left - 4) : startWidth + 480;
    const minWidth = 36;
    const move = (ev: PointerEvent) => {
      const next = Math.min(maxWidth, Math.max(minWidth, startWidth + ev.clientX - startX));
      element.style.width = `${next}px`;
      element.style.maxWidth = `${next}px`;
    };
    const up = (ev: PointerEvent) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      const next = Math.min(maxWidth, Math.max(minWidth, startWidth + ev.clientX - startX));
      element.style.width = "";
      element.style.maxWidth = "";
      commitBox(next, fontRef.current);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }

  return (
    <Popover.Root
      open={selected}
      onOpenChange={(open) => {
        if (!open) onSelect(null);
      }}
    >
      <Popover.Trigger
        ref={ref}
        onClick={(event) => {
          const target = event.target;
          if (target instanceof Element && target.closest("[data-resize-handle]")) return;
          onSelect(selected ? null : block.id);
        }}
        className={
          selected
            ? "absolute z-20 border-0 p-px text-left outline-none ring-2 ring-[#18757E] transition-[top,left] duration-200 ease-out focus:outline-none focus-visible:outline-none"
            : "absolute border-0 p-px text-left outline-none ring-1 ring-transparent transition-[top,left] duration-200 ease-out hover:ring-[#18757E]/50 focus:outline-none focus-visible:outline-none"
        }
        style={{
          ...box,
          height: sized ? "auto" : box.height,
          minHeight: sized ? `${Math.ceil(grown?.height ?? originHeightPt * scale)}px` : undefined,
          overflow: sized ? "visible" : "hidden",
          zIndex: selected ? 20 : sized ? 2 : undefined,
          background: "transparent",
          color: textColor,
          display: "flex",
          alignItems: (grown?.lines ?? fit.lines) > 1 ? "flex-start" : "center",
        }}
      >
        <span
          data-block-text
          style={{
            width: "100%",
            fontFamily: 'Arial, "Segoe UI", sans-serif',
            fontSize: `${fit.fontPx}px`,
            fontWeight: block.bold ? 700 : 500,
            lineHeight: 1.15,
            textAlign: align,
            whiteSpace: "pre-wrap",
            wordBreak: "normal",
            overflowWrap: "break-word",
          }}
        >
          {text}
        </span>
        {selected ? (
          <span
            data-resize-handle
            aria-label="Изменить ширину блока"
            title="Потяните, чтобы расширить блок"
            onPointerDown={onResizePointerDown}
            onClick={(event) => {
              event.preventDefault();
              event.stopPropagation();
            }}
            className="absolute top-0 -right-1.5 z-10 flex h-full w-3 cursor-ew-resize touch-none items-center justify-center"
          >
            <span className="h-6 w-1 rounded-full bg-[#18757E]" />
          </span>
        ) : null}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="bottom" sideOffset={8} className="z-50">
          <Popover.Popup className="w-[min(28rem,calc(100vw-2rem))] rounded-2xl bg-white p-3 text-[#1B242C] shadow-[0_18px_48px_rgba(27,36,44,0.16)] ring-1 ring-black/10 outline-none">
            <p className="text-xs font-semibold tracking-wide text-[#6A7681] uppercase">Исходный текст</p>
            <p className="mt-1 line-clamp-3 text-sm text-[#5E6A75]">{block.text || "—"}</p>
            <label className="mt-3 block text-sm font-medium" htmlFor={`translation-${block.id}`}>
              Текст перевода
            </label>
            <textarea
              id={`translation-${block.id}`}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              rows={4}
              className="mt-1 w-full resize-y rounded-xl border border-[#D5DEE6] bg-white px-3 py-2 text-sm outline-none focus:border-[#18757E]"
            />
            <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
              <span className="text-sm font-medium">Размер шрифта</span>
              <span className="inline-flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  aria-label="Уменьшить шрифт"
                  onClick={() => commitSize(stepFontSize(fontRef.current, -0.5))}
                  className={iconButton}
                >
                  <Minus className="size-4" />
                </button>
                <span className="w-14 text-center text-sm tabular-nums text-[#5E6A75]">{fontSize.toFixed(1)} pt</span>
                <button
                  type="button"
                  aria-label="Увеличить шрифт"
                  title={fontBlocked ? "Дальше текст упрётся в таблицу" : "Увеличить шрифт"}
                  disabled={fontBlocked}
                  onClick={() => commitSize(stepFontSize(fontRef.current, 0.5))}
                  className={`${iconButton} disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  <Plus className="size-4" />
                </button>
                <span className="mx-0.5 h-5 w-px bg-[#E6EBEF]" aria-hidden />
                <button
                  type="button"
                  aria-label="Сдвинуть вверх"
                  title="Сдвинуть вверх на 2 pt"
                  onClick={() => nudge(0, -NUDGE_STEP_PT)}
                  className={iconButton}
                >
                  <ChevronUp className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label="Сдвинуть вниз"
                  title="Сдвинуть вниз на 2 pt"
                  onClick={() => nudge(0, NUDGE_STEP_PT)}
                  className={iconButton}
                >
                  <ChevronDown className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label="Сдвинуть влево"
                  title="Сдвинуть влево на 2 pt"
                  onClick={() => nudge(-NUDGE_STEP_PT, 0)}
                  className={iconButton}
                >
                  <ChevronLeft className="size-4" />
                </button>
                <button
                  type="button"
                  aria-label="Сдвинуть вправо"
                  title="Сдвинуть вправо на 2 pt"
                  onClick={() => nudge(NUDGE_STEP_PT, 0)}
                  className={iconButton}
                >
                  <ChevronRight className="size-4" />
                </button>
              </span>
            </div>
            <p className="mt-2 text-xs text-[#6A7681]">
              {fontBlocked
                ? "Дальше увеличивать шрифт нельзя: нижний текст упирается в таблицу. Стрелки сдвигают блок на 2 pt."
                : "Стрелки сдвигают блок на 2 pt. Потяните за правый край, чтобы расширить строку."}
            </p>
            <button
              type="button"
              onClick={() => {
                commitBox(boxWidthPt * scale, fontSize, true);
                onSelect(null);
              }}
              className="mt-3 h-10 w-full rounded-xl bg-[#18757E] text-sm font-semibold text-white hover:bg-[#14656d]"
            >
              Применить
            </button>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

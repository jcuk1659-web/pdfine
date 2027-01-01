"use client";

import { useState } from "react";
import { Check } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiError, createPayment } from "@/lib/api";
import { reachGoal } from "@/lib/metrika";
import { pagesAccusative, pagesWord } from "@/lib/languages";
import {
  MAX_CHECKOUT_PAGES,
  MIN_PAYMENT_RUB,
  PAGE_RATE_RUB,
  formatRub,
  minCheckoutPages,
  quotePages,
} from "@/lib/pricing";

type PricingDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  balance: number | null;
  returnPath?: string;
  neededPages?: number;
};

export function PricingDialog({
  open,
  onOpenChange,
  balance,
  returnPath,
  neededPages = 0,
}: PricingDialogProps) {
  const [pagesInput, setPagesInput] = useState(String(neededPages > 0 ? neededPages : minCheckoutPages()));
  const [notice, setNotice] = useState("");
  const [paying, setPaying] = useState(false);
  const parsed = Number.parseInt(pagesInput, 10);
  const quote = quotePages(Number.isFinite(parsed) && parsed > 0 ? parsed : 1);

  function handleOpenChange(next: boolean) {
    if (next) {
      setPagesInput(String(neededPages > 0 ? neededPages : minCheckoutPages()));
      setNotice("");
      setPaying(false);
    }
    onOpenChange(next);
  }

  async function buy() {
    setNotice("");
    setPaying(true);
    reachGoal("buy_click");
    try {
      const created = await createPayment(quote.requestedPages, returnPath, balance);
      window.location.href = created.confirmation_url;
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Не удалось открыть оплату.";
      setNotice(message);
      setPaying(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="w-full sm:max-w-[480px]!">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-[#1B242C]">
            {neededPages > 0
              ? `Доперевести ещё ${neededPages} ${pagesAccusative(neededPages)}`
              : "Баланс и оплата"}
          </DialogTitle>
          <DialogDescription>
            {neededPages > 0
              ? `Чтобы скачать весь файл, оплатите нужные страницы. ${PAGE_RATE_RUB} ₽ за страницу, страницы остаются на балансе.`
              : `Страницы списываются при переводе и остаются на балансе. ${PAGE_RATE_RUB} ₽ за страницу.`}
          </DialogDescription>
        </DialogHeader>

        <div className="rounded-2xl bg-[#F4F7F8] px-4 py-3">
          <p className="text-xs tracking-wide text-[#6A7681] uppercase">Остаток</p>
          <p className="mt-1 text-3xl font-extrabold tracking-tight text-[#1B242C]">
            {balance === null ? "—" : balance}{" "}
            <span className="text-lg font-semibold text-[#5E6A75]">
              {balance === null ? "страниц" : pagesWord(balance)}
            </span>
          </p>
        </div>

        <label className="flex flex-col gap-1.5 text-sm text-[#5E6A75]">
          Сколько страниц оплатить
          <Input
            type="number"
            inputMode="numeric"
            min={1}
            max={MAX_CHECKOUT_PAGES}
            value={pagesInput}
            onChange={(event) => {
              const raw = event.target.value;
              if (raw === "") {
                setPagesInput("");
                return;
              }
              const next = Number.parseInt(raw, 10);
              if (!Number.isFinite(next)) return;
              setPagesInput(String(Math.min(MAX_CHECKOUT_PAGES, Math.max(0, next))));
            }}
            onBlur={() => {
              if (!pagesInput || Number.parseInt(pagesInput, 10) < 1) {
                setPagesInput(String(neededPages > 0 ? neededPages : 1));
              }
            }}
            className="h-11 rounded-xl bg-[#F8F9FA]"
          />
        </label>

        <div className="rounded-2xl bg-white p-4 ring-1 ring-[#E6EBEF]">
          <p className="text-xs tracking-wide text-[#6A7681] uppercase">К оплате</p>
          <p className="mt-1 text-3xl font-extrabold tracking-tight text-[#1B242C]">
            {formatRub(quote.priceRub)}
          </p>
          <p className="mt-1 text-sm text-[#3C4953]">
            На баланс придёт {quote.pages} {pagesWord(quote.pages)}.
            {quote.raisedToMin
              ? ` Минимальная оплата — ${formatRub(MIN_PAYMENT_RUB)}, поэтому меньше ${minCheckoutPages()} страниц купить нельзя.`
              : ` ${PAGE_RATE_RUB} ₽ за страницу.`}
          </p>
        </div>

        <Button
          type="button"
          disabled={paying}
          onClick={() => void buy()}
          className="h-11 w-full rounded-xl bg-[#18757E] text-sm font-semibold text-white hover:bg-[#14656d]"
        >
          {paying ? "Открываю оплату…" : `Оплатить ${formatRub(quote.priceRub)}`}
        </Button>

        <p className="flex items-center justify-center gap-2 text-sm font-medium text-[#1B242C]">
          <span className="grid size-5 place-items-center rounded-full bg-[#18757E] text-white">
            <Check className="size-3" strokeWidth={3} />
          </span>
          Страницы не сгорают
        </p>
        {notice ? <p className="text-center text-sm text-[#B42318]">{notice}</p> : null}
      </DialogContent>
    </Dialog>
  );
}

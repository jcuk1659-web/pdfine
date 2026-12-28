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
import { ApiError, createPayment } from "@/lib/api";
import { reachGoal } from "@/lib/metrika";
import { pagesAccusative, pagesWord } from "@/lib/languages";
import { estimatePrice, PAGE_PACKAGES } from "@/lib/pricing";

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
  const offer = neededPages > 0 ? estimatePrice(neededPages) : null;
  const [notice, setNotice] = useState("");
  const [payingId, setPayingId] = useState("");

  async function buy(packId: string) {
    setNotice("");
    setPayingId(packId);
    reachGoal("buy_click");
    try {
      const created = await createPayment(packId, 1, returnPath, balance);
      window.location.href = created.confirmation_url;
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Не удалось открыть оплату.";
      setNotice(message);
      setPayingId("");
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-full sm:max-w-[920px]!">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-[#1B242C]">
            {offer ? `Доперевести ещё ${neededPages} ${pagesAccusative(neededPages)}` : "Баланс и тарифы"}
          </DialogTitle>
          <DialogDescription>
            {offer
              ? `Чтобы скачать весь файл, нужен ${offer.label} за ${offer.priceRub.toLocaleString("ru-RU")}\u00A0₽. Страницы остаются на балансе.`
              : "Страницы списываются при переводе и остаются на балансе, пока вы их не используете."}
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

        <div className="grid gap-3 sm:grid-cols-2">
          {PAGE_PACKAGES.map((item) => (
            <article
              key={item.id}
              className={
                offer?.packId === item.id || (!offer && item.featured)
                  ? "relative rounded-2xl bg-white p-4 shadow-[0_12px_32px_rgba(24,117,126,0.12)] ring-2 ring-[#18757E]"
                  : "relative rounded-2xl bg-white p-4 ring-1 ring-[#E6EBEF]"
              }
            >
              {item.badge ? (
                <span className="absolute -top-2.5 right-3 rounded-full bg-[#18757E] px-2.5 py-0.5 text-[11px] font-semibold text-white">
                  {item.badge}
                </span>
              ) : null}
              <p className="text-sm text-[#5E6A75]">
                {item.pages} {pagesWord(item.pages)}
              </p>
              <p className="mt-1 text-2xl font-extrabold tracking-tight text-[#1B242C]">{item.price}</p>
              <p className="mt-2 min-h-10 text-sm text-[#3C4953]">{item.note}</p>
              <Button
                type="button"
                disabled={Boolean(payingId)}
                onClick={() => void buy(item.id)}
                className="mt-3 h-9 w-full rounded-xl bg-[#18757E] text-sm font-semibold text-white hover:bg-[#14656d]"
              >
                {payingId === item.id ? "Открываю оплату…" : "Купить"}
              </Button>
            </article>
          ))}
        </div>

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

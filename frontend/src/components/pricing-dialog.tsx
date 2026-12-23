"use client";

import { useEffect, useState } from "react";
import { Check } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ApiError, createPayment, loadUser, rememberToken, sessionToken } from "@/lib/api";
import { pagesWord } from "@/lib/languages";
import { PAGE_PACKAGES } from "@/lib/pricing";
import type { UserMe } from "@/lib/types";

type PricingDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  balance: number | null;
  telegramLinked: boolean;
  bonusPages: number;
  botUsername: string;
  onUser?: (user: UserMe) => void;
};

export function PricingDialog({
  open,
  onOpenChange,
  balance,
  telegramLinked,
  bonusPages,
  botUsername,
  onUser,
}: PricingDialogProps) {
  const [notice, setNotice] = useState("");
  const [payingId, setPayingId] = useState("");
  const botUrl = botUsername ? `https://t.me/${botUsername}` : "";

  async function buy(packId: string) {
    setNotice("");
    setPayingId(packId);
    try {
      const created = await createPayment(packId);
      window.location.href = created.confirmation_url;
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Не удалось открыть оплату.";
      setNotice(message);
      setPayingId("");
    }
  }

  useEffect(() => {
    if (!open || telegramLinked || !botUsername) return;
    const token = sessionToken();
    if (!token) return;
    const timer = window.setInterval(() => {
      void loadUser()
        .then((me) => {
          rememberToken(me.session_token);
          onUser?.(me);
          if (me.telegram_linked) {
            window.clearInterval(timer);
            setNotice(`Начислили бонус. На балансе ${me.pages_balance} ${pagesWord(me.pages_balance)}.`);
          }
        })
        .catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [open, telegramLinked, botUsername, onUser]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="w-full sm:max-w-[920px]!">
        <DialogHeader>
          <DialogTitle className="text-xl font-bold text-[#1B242C]">Баланс и тарифы</DialogTitle>
          <DialogDescription>
            Страницы списываются при переводе и остаются на балансе, пока вы их не используете.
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

        <div className="flex flex-col gap-3 rounded-2xl border border-[#D5E6E8] bg-[#F3FAFA] p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="font-semibold text-[#1B242C]">
              Бонус +{bonusPages} {pagesWord(bonusPages)} за вход через Telegram
            </p>
            <p className="mt-1 text-sm text-[#5E6A75]">
              {telegramLinked
                ? "Этот аккаунт уже связан с Telegram."
                : "Откройте бота и нажмите Start — две страницы придут на этот баланс."}
            </p>
          </div>
          {botUrl ? (
            <a
              href={botUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-10 shrink-0 items-center justify-center rounded-xl bg-[#18757E] px-4 text-sm font-semibold text-white"
            >
              +{bonusPages} {pagesWord(bonusPages)} за вход
            </a>
          ) : (
            <Button type="button" disabled className="h-10 rounded-xl">
              Бот не настроен
            </Button>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          {PAGE_PACKAGES.map((item) => (
            <article
              key={item.id}
              className={
                item.featured
                  ? "relative rounded-2xl bg-white p-4 shadow-[0_12px_32px_rgba(24,117,126,0.12)] ring-2 ring-[#18757E]"
                  : "rounded-2xl bg-white p-4 ring-1 ring-[#E6EBEF]"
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
        {notice ? (
          <p className={notice.startsWith("Начислили") ? "text-center text-sm text-[#18757E]" : "text-center text-sm text-[#B42318]"}>
            {notice}
          </p>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

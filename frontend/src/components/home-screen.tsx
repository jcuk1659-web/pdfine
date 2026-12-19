"use client";

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, ChevronDown, CloudUpload, FileText, Loader2 } from "lucide-react";

import { DocumentSheet } from "@/components/document-sheet";
import { Flag } from "@/components/flag";
import { LandingSections } from "@/components/landing-sections";
import { PricingDialog } from "@/components/pricing-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ApiError, loadConfig, loadUser, rememberToken, uploadPdf } from "@/lib/api";
import {
  PROFILES,
  SOURCE_LANGUAGES,
  TARGET_LANGUAGES,
  pagesWord,
  type LanguageOption,
} from "@/lib/languages";
import { PAGE_RATE_RUB } from "@/lib/pricing";
import type { PublicConfig, UserMe } from "@/lib/types";

const FEATURES = [
  "Таблицы сохраняются",
  "Чертежи и схемы не ломаются",
  "Поддержка сложной вёрстки",
  "Встроенный редактор текста",
];

function LanguageMenu({
  value,
  options,
  onChange,
  label,
}: {
  value: string;
  options: LanguageOption[];
  onChange: (code: string) => void;
  label: string;
}) {
  const current = options.find((item) => item.code === value) ?? options[0];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={label}
        className="inline-flex h-10 items-center gap-2 rounded-full bg-white px-3.5 text-sm font-medium text-[#1B242C] shadow-[0_6px_18px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04]"
      >
        <Flag code={current.code} />
        {current.label}
        <ChevronDown className="size-4 text-[#7B8794]" />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="min-w-44">
        {options.map((item) => (
          <DropdownMenuItem key={item.code} onClick={() => onChange(item.code)}>
            <Flag code={item.code} />
            {item.label}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function HomeScreen() {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const uploadRef = useRef<HTMLDivElement>(null);
  const [sourceLang, setSourceLang] = useState("auto");
  const [targetLang, setTargetLang] = useState("ru");
  const [profile, setProfile] = useState<(typeof PROFILES)[number]["id"]>("general");
  const [user, setUser] = useState<UserMe | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [pricingOpen, setPricingOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([loadUser(), loadConfig()])
      .then(([me, cfg]) => {
        if (cancelled) return;
        rememberToken(me.session_token);
        setUser(me);
        setConfig(cfg);
      })
      .catch(() => {
        if (!cancelled) setError("Сервер перевода сейчас недоступен.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const target = TARGET_LANGUAGES.find((item) => item.code === targetLang) ?? TARGET_LANGUAGES[0];
  const freePages = config?.guest_free_pages ?? 3;
  const hasBalance = typeof user?.pages_balance === "number";

  async function sendFile(file: File) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Нужен файл PDF.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      const uploaded = await uploadPdf(file, profile, sourceLang, targetLang);
      if (typeof uploaded.pages_balance === "number") {
        setUser((current) =>
          current ? { ...current, pages_balance: uploaded.pages_balance ?? current.pages_balance } : current,
        );
      }
      router.push(`/editor/${uploaded.document_id}`);
    } catch (err) {
      const apiError = err instanceof ApiError ? err : null;
      if (apiError?.status === 402) setPricingOpen(true);
      setError(apiError?.message || "Не удалось перевести PDF.");
      setBusy(false);
    }
  }

  function onPickFile(event: ChangeEvent<HTMLInputElement>) {
    event.preventDefault();
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) void sendFile(file);
  }

  function scrollToUpload() {
    uploadRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  return (
    <main className="relative min-h-screen bg-[#F8F9FA] px-4 py-6 sm:px-6 sm:py-8">
      <div className="mx-auto flex w-full max-w-[1180px] items-center justify-between gap-3">
        <nav className="hidden items-center gap-4 text-sm font-medium text-[#5E6A75] sm:flex">
          <a href="#examples" className="hover:text-[#18757E]">
            Примеры
          </a>
          <a href="#pricing" className="hover:text-[#18757E]">
            Цены
          </a>
          <a href="#faq" className="hover:text-[#18757E]">
            FAQ
          </a>
          <a href="#contacts" className="hover:text-[#18757E]">
            Контакты
          </a>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPricingOpen(true)}
            className="inline-flex h-9 items-center gap-2 rounded-full bg-white px-3.5 text-sm font-medium text-[#1B242C] shadow-[0_6px_18px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04]"
          >
            <span className="size-2 rounded-full bg-[#18757E]" />
            {hasBalance && user && user.pages_balance > 0
              ? `${user.pages_balance} ${pagesWord(user.pages_balance)}`
              : `от ${PAGE_RATE_RUB} ₽/стр`}
          </button>
        </div>
      </div>

      <header className="mx-auto mt-4 flex w-full max-w-[720px] flex-col items-center text-center">
        <div className="flex flex-wrap items-center justify-center gap-2.5">
          <LanguageMenu
            label="Язык оригинала"
            value={sourceLang}
            options={SOURCE_LANGUAGES}
            onChange={setSourceLang}
          />
          <ArrowRight className="size-5 text-[#18757E]" />
          <LanguageMenu
            label="Язык перевода"
            value={targetLang}
            options={TARGET_LANGUAGES}
            onChange={setTargetLang}
          />
        </div>

        <h1 className="mt-5 text-[2rem] leading-[1.1] font-extrabold tracking-[-0.035em] text-[#1B242C] sm:text-[2.45rem]">
          Перевод PDF
          <br />
          с сохранением <span className="text-[#18757E]">вёрстки</span>
        </h1>
        <p className="mt-3 max-w-[32rem] text-[15px] leading-relaxed text-[#66737D] sm:text-base">
          Загрузите документ и получите {target.result} PDF с таблицами, схемами и формулами.
          Первые {freePages} {pagesWord(freePages)} — бесплатно, с редактором текста.
        </p>
      </header>

      <section className="mx-auto mt-8 grid w-full max-w-[1180px] items-center gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(280px,340px)_minmax(0,1fr)] lg:gap-6 xl:gap-8">
        <div className="order-2 lg:order-1">
          <DocumentSheet locale="zh" caption="До (CN)" />
        </div>

        <div className="order-1 flex justify-center lg:order-2" ref={uploadRef} id="upload">
          <div className="w-full max-w-[340px] rounded-[28px] bg-white p-4 shadow-[0_18px_50px_rgba(27,36,44,0.08)] ring-1 ring-black/[0.04] sm:p-5">
            <div
              onDragOver={(event) => {
                event.preventDefault();
                setDragOver(true);
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragOver(false);
                const file = event.dataTransfer.files?.[0];
                if (file) void sendFile(file);
              }}
              className={
                dragOver
                  ? "rounded-2xl border-2 border-dashed border-[#18757E] bg-[#F3FAFA] px-4 py-8 text-center"
                  : "rounded-2xl border-2 border-dashed border-[#D5DEE6] bg-[#FBFCFD] px-4 py-8 text-center"
              }
            >
              <div className="mx-auto grid size-12 place-items-center rounded-full bg-[#E7F3F4] text-[#18757E]">
                {busy ? <Loader2 className="size-6 animate-spin" /> : <CloudUpload className="size-6" />}
              </div>
              <p className="mt-3 text-base font-semibold text-[#1B242C]">
                {busy ? "Перевожу страницы…" : "Перетащите PDF сюда"}
              </p>
              <p className="mt-1 text-sm text-[#8B97A3]">
                {busy ? "Это может занять минуту" : "или нажмите кнопку ниже"}
              </p>
            </div>

            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              className="sr-only"
              onChange={onPickFile}
            />

            <Button
              type="button"
              disabled={busy}
              onClick={() => inputRef.current?.click()}
              className="mx-auto mt-4 flex h-12 w-full rounded-xl bg-[#18757E] px-6 text-base font-semibold text-white shadow-[0_10px_24px_rgba(24,117,126,0.28)] hover:bg-[#14656d]"
            >
              <FileText />
              {busy
                ? "Перевожу…"
                : `Перевести ${freePages} ${pagesWord(freePages)} бесплатно`}
            </Button>

            <div className="mt-4 grid grid-cols-2 gap-2">
              {PROFILES.map((item) => {
                const active = item.id === profile;
                return (
                  <button
                    key={item.id}
                    type="button"
                    disabled={busy}
                    onClick={() => setProfile(item.id)}
                    className={
                      active
                        ? "h-9 rounded-full bg-[#E7F3F4] text-xs font-semibold text-[#18757E] ring-1 ring-[#18757E]/30"
                        : "h-9 rounded-full bg-[#F4F6F8] text-xs font-medium text-[#4D5963]"
                    }
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>

            <p className="mt-3 text-center text-sm text-[#8B97A3]">
              Дальше — от ~{PAGE_RATE_RUB} ₽/стр. · встроенный редактор
            </p>
            {error ? <p className="mt-2 text-center text-sm text-[#B42318]">{error}</p> : null}
          </div>
        </div>

        <div className="order-3">
          <DocumentSheet locale="ru" caption="После (RU)" />
        </div>
      </section>

      <ul className="mx-auto mt-10 grid w-full max-w-[1180px] gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {FEATURES.map((item) => (
          <li key={item} className="flex items-center justify-center gap-2.5 text-sm text-[#2C3842]">
            <span className="grid size-5 shrink-0 place-items-center rounded-full bg-[#18757E] text-white">
              <Check className="size-3" strokeWidth={3} />
            </span>
            {item}
          </li>
        ))}
      </ul>

      <LandingSections
        freePages={freePages}
        botUsername={config?.telegram_bot_username ?? ""}
        onOpenPricing={() => setPricingOpen(true)}
        onScrollUpload={scrollToUpload}
      />

      <PricingDialog
        open={pricingOpen}
        onOpenChange={setPricingOpen}
        balance={user?.pages_balance ?? null}
        telegramLinked={user?.telegram_linked ?? false}
        bonusPages={config?.telegram_bonus_pages ?? 2}
        botUsername={config?.telegram_bot_username ?? ""}
        onUser={setUser}
      />
    </main>
  );
}

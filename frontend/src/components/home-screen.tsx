"use client";

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, ChevronDown, CloudUpload, FileText, Loader2, Menu, X } from "lucide-react";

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
import { ApiError, checkoutBalanceBefore, loadConfig, loadUser, notePaymentSuccess, rememberToken, syncPayments, uploadPdf } from "@/lib/api";
import { reachGoal } from "@/lib/metrika";
import {
  PROFILES,
  SOURCE_LANGUAGES,
  TARGET_LANGUAGES,
  pagesWord,
  type LanguageOption,
} from "@/lib/languages";
import { PAGE_PACKAGES } from "@/lib/pricing";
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
        className="inline-flex h-9 max-w-[46vw] items-center gap-1.5 rounded-full bg-white px-2.5 text-sm font-medium text-[#1B242C] shadow-[0_6px_18px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04] sm:h-10 sm:max-w-none sm:gap-2 sm:px-3.5"
      >
        <Flag code={current.code} />
        <span className="truncate">{current.label}</span>
        <ChevronDown className="size-4 shrink-0 text-[#7B8794]" />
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
  const [menuOpen, setMenuOpen] = useState(false);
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
        if (new URLSearchParams(window.location.search).get("payment") === "return") {
          const before = checkoutBalanceBefore() ?? me.pages_balance;
          void syncPayments()
            .then((synced) => {
              if (cancelled) return;
              if (synced.pages_balance > before) notePaymentSuccess(synced.pages_balance);
              setUser((current) => (current ? { ...current, pages_balance: synced.pages_balance } : current));
              setPricingOpen(true);
              window.history.replaceState({}, "", "/");
            })
            .catch(() => undefined);
        }
      })
      .catch(() => {
        if (!cancelled) setError("Сервер перевода сейчас недоступен.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const target = TARGET_LANGUAGES.find((item) => item.code === targetLang) ?? TARGET_LANGUAGES[0];
  const freePages = config?.guest_free_pages ?? 5;
  const starter = PAGE_PACKAGES[0];
  async function sendFile(file: File) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Нужен файл PDF.");
      return;
    }
    reachGoal("upload_start");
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
    <main className="relative min-h-screen overflow-x-hidden bg-[#F8F9FA] px-3 py-4 sm:px-6 sm:py-8">
      <div className="mx-auto flex w-full max-w-[1180px] items-center justify-between gap-3">
        <a href="#upload" className="text-lg font-extrabold tracking-tight text-[#1B242C]">
          pdfine
        </a>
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
        <div className="ml-auto flex items-center gap-2 sm:ml-0">
          <button
            type="button"
            onClick={() => setPricingOpen(true)}
            className="inline-flex h-9 items-center gap-2 rounded-full bg-white px-3 text-sm font-medium text-[#1B242C] shadow-[0_6px_18px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04] sm:px-3.5"
          >
            <span className="size-2 rounded-full bg-[#18757E]" />
            {user
              ? `Баланс: ${user.pages_balance} ${pagesWord(user.pages_balance)}`
              : "Баланс"}
          </button>
          <button
            type="button"
            className="inline-flex size-9 items-center justify-center rounded-full bg-white text-[#1B242C] ring-1 ring-black/[0.06] sm:hidden"
            aria-expanded={menuOpen}
            aria-label={menuOpen ? "Закрыть меню" : "Открыть меню"}
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X className="size-4" /> : <Menu className="size-4" />}
          </button>
        </div>
      </div>
      {menuOpen ? (
        <nav className="mx-auto mt-3 flex w-full max-w-[1180px] flex-col gap-1 rounded-2xl bg-white p-2 text-sm font-medium text-[#1B242C] shadow-[0_10px_28px_rgba(27,36,44,0.06)] ring-1 ring-black/[0.04] sm:hidden">
          {[
            ["#examples", "Примеры"],
            ["#pricing", "Цены"],
            ["#faq", "FAQ"],
            ["#contacts", "Контакты"],
          ].map(([href, label]) => (
            <a
              key={href}
              href={href}
              className="rounded-xl px-3 py-2 hover:bg-[#F4F7F8]"
              onClick={() => setMenuOpen(false)}
            >
              {label}
            </a>
          ))}
        </nav>
      ) : null}

      <header className="mx-auto mt-2 flex w-full max-w-[720px] flex-col items-center text-center sm:mt-4">
        <div className="flex w-full flex-wrap items-center justify-center gap-2 sm:gap-2.5">
          <LanguageMenu
            label="Язык оригинала"
            value={sourceLang}
            options={SOURCE_LANGUAGES}
            onChange={setSourceLang}
          />
          <ArrowRight className="size-4 shrink-0 text-[#18757E] sm:size-5" />
          <LanguageMenu
            label="Язык перевода"
            value={targetLang}
            options={TARGET_LANGUAGES}
            onChange={setTargetLang}
          />
        </div>

        <h1 className="mt-4 text-[1.7rem] leading-[1.12] font-extrabold tracking-[-0.035em] text-[#1B242C] sm:mt-5 sm:text-[2.45rem]">
          Перевод PDF
          <br />
          с сохранением <span className="text-[#18757E]">вёрстки</span>
        </h1>
        <p className="mt-2.5 max-w-[32rem] text-[14px] leading-relaxed text-[#66737D] sm:mt-3 sm:text-base">
          <span className="sm:hidden">
            {target.result[0].toUpperCase() + target.result.slice(1)} PDF с таблицами и схемами. {freePages}{" "}
            {pagesWord(freePages)} бесплатно, дальше {starter.pages} страниц за {starter.price}.
          </span>
          <span className="hidden sm:inline">
            Загрузите документ и получите {target.result} PDF с таблицами, схемами и формулами.
            Первые {freePages} {pagesWord(freePages)} — бесплатно, с редактором текста. Дальше пакет {starter.pages} страниц за {starter.price}.
          </span>
        </p>
      </header>

      <ul className="mx-auto mt-3 grid w-full max-w-[1180px] grid-cols-2 gap-1.5 sm:mt-5 sm:grid-cols-4 sm:gap-3">
        {FEATURES.map((item) => (
          <li
            key={item}
            className="flex items-start gap-2 rounded-xl bg-white/70 px-2.5 py-2 text-left text-[12px] leading-snug text-[#2C3842] ring-1 ring-black/[0.03] sm:items-center sm:justify-center sm:bg-transparent sm:px-0 sm:py-0 sm:text-center sm:text-sm sm:ring-0"
          >
            <span className="mt-0.5 grid size-4 shrink-0 place-items-center rounded-full bg-[#18757E] text-white sm:mt-0 sm:size-5">
              <Check className="size-2.5 sm:size-3" strokeWidth={3} />
            </span>
            {item}
          </li>
        ))}
      </ul>

      {/* На телефоне сначала перевод, затем оригинал. С md — рядом. С xl — три ровные колонки. */}
      <section className="mx-auto mt-3 flex w-full max-w-[1180px] flex-col gap-3 sm:mt-6 sm:gap-5 xl:grid xl:grid-cols-[minmax(0,1fr)_340px_minmax(0,1fr)] xl:items-stretch xl:gap-5">
        <div className="order-1 mx-auto w-full max-w-[420px] xl:order-2 xl:max-w-none xl:pt-7" ref={uploadRef} id="upload">
          <div className="w-full rounded-[24px] bg-white p-3.5 shadow-[0_18px_50px_rgba(27,36,44,0.08)] ring-1 ring-black/[0.04] sm:rounded-[28px] sm:p-5">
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
                  ? "rounded-2xl border-2 border-dashed border-[#18757E] bg-[#F3FAFA] px-3 py-4 text-center sm:px-4 sm:py-8"
                  : "rounded-2xl border-2 border-dashed border-[#D5DEE6] bg-[#FBFCFD] px-3 py-4 text-center sm:px-4 sm:py-8"
              }
            >
              <div className="mx-auto grid size-11 place-items-center rounded-full bg-[#E7F3F4] text-[#18757E] sm:size-12">
                {busy ? <Loader2 className="size-5 animate-spin sm:size-6" /> : <CloudUpload className="size-5 sm:size-6" />}
              </div>
              <p className="mt-2.5 text-[15px] font-semibold text-[#1B242C] sm:mt-3 sm:text-base">
                {busy ? "Открываю первую страницу…" : "Перетащите PDF сюда"}
              </p>
              <p className="mt-1 text-sm text-[#8B97A3]">
                {busy ? "Остальные страницы допереведём уже в редакторе" : "или нажмите кнопку ниже"}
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
              className="mx-auto mt-3 flex h-11 w-full rounded-xl bg-[#18757E] px-4 text-[15px] font-semibold text-white shadow-[0_10px_24px_rgba(24,117,126,0.28)] hover:bg-[#14656d] sm:mt-4 sm:h-12 sm:px-6 sm:text-base"
            >
              <FileText className="size-4 shrink-0 sm:size-5" />
              {busy ? (
                "Перевожу…"
              ) : (
                <>
                  <span className="sm:hidden">Перевести бесплатно</span>
                  <span className="hidden sm:inline">
                    Перевести {freePages} {pagesWord(freePages)} бесплатно
                  </span>
                </>
              )}
            </Button>

            <div className="mt-3 grid grid-cols-2 gap-1.5 sm:mt-4 sm:gap-2">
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
                        ? "h-8 rounded-full bg-[#E7F3F4] text-[11px] font-semibold text-[#18757E] ring-1 ring-[#18757E]/30 sm:h-9 sm:text-xs"
                        : "h-8 rounded-full bg-[#F4F6F8] text-[11px] font-medium text-[#4D5963] sm:h-9 sm:text-xs"
                    }
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>

            <p className="mt-2.5 text-center text-xs text-[#8B97A3] sm:mt-3 sm:text-sm">
              Дальше — {starter.pages} страниц за {starter.price}, есть редактор
            </p>
            {error ? <p className="mt-2 text-center text-sm text-[#B42318]">{error}</p> : null}
          </div>
        </div>

        <div className="order-2 grid grid-cols-1 items-stretch gap-4 md:grid-cols-2 md:gap-3 xl:contents">
          <DocumentSheet locale="ru" caption="После (RU)" compact className="order-1 md:order-2 xl:order-3" />
          <DocumentSheet locale="zh" caption="До (CN)" compact className="order-2 md:order-1 xl:order-1" />
        </div>
      </section>

      <LandingSections
        freePages={freePages}
        balance={user?.pages_balance ?? null}
        onScrollUpload={scrollToUpload}
      />

      <PricingDialog
        open={pricingOpen}
        onOpenChange={setPricingOpen}
        balance={user?.pages_balance ?? null}
      />
    </main>
  );
}

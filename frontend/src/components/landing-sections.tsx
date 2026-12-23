"use client";

import { useMemo, useState } from "react";
import { ChevronDown, Download, Lock, Shield } from "lucide-react";
import Link from "next/link";

import { DocumentSheet } from "@/components/document-sheet";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, createPayment } from "@/lib/api";
import { estimatePrice, PAGE_PACKAGES, PAGE_RATE_RUB } from "@/lib/pricing";
import { pagesWord } from "@/lib/languages";
import {
  DEMO_SOURCE_HREF,
  DEMO_TRANSLATED_HREF,
  LEGAL_ENTITY,
  MAX_UPLOAD_MB,
  SUPPORT_EMAIL,
} from "@/lib/site";

const EXAMPLES = [
  {
    title: "Инструкция / мануал",
    text: "Таблицы параметров, подписи к схемам, единицы измерения на месте.",
  },
  {
    title: "Чертёж и спецификация",
    text: "Векторная графика и номера позиций не затираются белым слоем.",
  },
  {
    title: "Каталог",
    text: "Ячейки и колонки сохраняют сетку; цены и артикулы не «плывут».",
  },
  {
    title: "Договор / B2B",
    text: "Юридический профиль бережнее к формулировкам и нумерации пунктов.",
  },
] as const;

const STEPS = [
  {
    title: "Загрузка PDF",
    text: "Перетащите файл или выберите с диска. Поддерживаются текстовые PDF и сканы с OCR.",
  },
  {
    title: "Бесплатная проба",
    text: "Первые страницы переводятся без оплаты — сразу видно качество вёрстки.",
  },
  {
    title: "Редактор",
    text: "Правите блоки прямо на странице: текст, размер, выравнивание.",
  },
  {
    title: "Оплата и скачивание",
    text: "Докупаете страницы пакетом и забираете готовый PDF.",
  },
] as const;

const SECURITY = [
  {
    title: "Где обрабатывается текст",
    text: "Фрагменты документа уходят в OpenAI-совместимый API перевода (например, DeepSeek). Это не локальный офлайн-перевод.",
  },
  {
    title: "Хранение файлов",
    text: "Загрузки лежат на нашем сервере, пока идёт задача и пока открыт редактор. Не обещаем «нулевого следа» у провайдера модели.",
  },
  {
    title: "Удаление",
    text: "Временные файлы удаляются после обработки. Готовые результаты можно скачать. Долгосрочный архив документов мы не ведём.",
  },
  {
    title: "OCR и сканы",
    text: "Сканы без текстового слоя распознаются (OCR). Качество зависит от разрешения и шума на странице.",
  },
] as const;

function faqItems(freePages: number): { q: string; a: string }[] {
  return [
    {
      q: "Сколько стоит перевод одной страницы?",
      a: `Ориентир — от ${PAGE_RATE_RUB} ₽ за страницу: пакет на ${PAGE_PACKAGES[0].pages} страниц стоит ${PAGE_PACKAGES[0].price}. Выгоднее брать пакеты на 150 и 600 страниц.`,
    },
    {
      q: "Что входит в бесплатную пробу?",
      a: `Первые ${freePages} ${pagesWord(freePages)} нового гостевого аккаунта переводятся бесплатно, чтобы вы проверили качество на своём файле.`,
    },
    {
      q: "Сохраняются ли таблицы и чертежи?",
      a: "Да. Перевод идёт по текстовым блокам в исходных координатах. Картинки и линии таблиц остаются на странице.",
    },
    {
      q: "Работают ли сканы?",
      a: "Да, через OCR. Если текстового слоя нет, страница распознаётся. На очень грязных сканах качество ниже.",
    },
    {
      q: "Какой максимальный размер файла?",
      a: `До ${MAX_UPLOAD_MB} МБ. Объём перевода ограничен балансом страниц.`,
    },
    {
      q: "Куда уходят мои документы?",
      a: "Файл обрабатывается на сервере pdfine, а текст фрагментов передаётся в API модели для перевода. Не загружайте документы, которые нельзя отдавать стороннему ИИ.",
    },
    {
      q: "Есть ли встроенный редактор?",
      a: "Да. После перевода можно править блоки и скачать обновлённый PDF.",
    },
    {
      q: "Как купить страницы?",
      a: "На сайте: откройте тарифы, выберите пакет и оплатите картой. После оплаты страницы появятся на балансе.",
    },
    {
      q: "Что если перевод неудачный?",
      a: "Сначала проверьте перевод на бесплатной пробе. Если после оплаты результат неприемлем, напишите в поддержку и приложите пример страницы. Разберём случай вручную.",
    },
    {
      q: "Есть ли договор и закрывающие документы для юрлиц?",
      a: "Обычно достаточно оплаты пакета на сайте. Для счёта и закрывающих документов напишите в поддержку — уточним формат под ваш объём.",
    },
  ];
}

type LandingSectionsProps = {
  freePages: number;
  onOpenPricing: () => void;
  onScrollUpload: () => void;
};

export function LandingSections({
  freePages,
  onOpenPricing,
  onScrollUpload,
}: LandingSectionsProps) {
  const [pagesInput, setPagesInput] = useState("30");
  const [payingId, setPayingId] = useState("");
  const [payError, setPayError] = useState("");
  const estimate = useMemo(() => {
    const parsed = Number.parseInt(pagesInput, 10);
    return estimatePrice(Number.isFinite(parsed) && parsed > 0 ? parsed : 1);
  }, [pagesInput]);
  const faq = useMemo(() => faqItems(freePages), [freePages]);

  return (
    <div className="mx-auto w-full max-w-[1180px] space-y-12 pb-8 pt-8 sm:space-y-20 sm:pb-10 sm:pt-12">
      <section id="examples" className="scroll-mt-8">
        <h2 className="text-center text-xl font-extrabold tracking-tight text-[#1B242C] sm:text-3xl">
          Реальные примеры перевода
        </h2>
        <p className="mx-auto mt-2 max-w-2xl px-1 text-center text-sm text-[#66737D] sm:text-base">
          Скачайте исходник и перевод — проверьте таблицы, числа и выделяемость текста сами.
        </p>
        <div className="mx-auto mt-6 grid max-w-3xl grid-cols-2 gap-2 sm:gap-3">
          <DocumentSheet locale="zh" caption="До (CN)" compact />
          <DocumentSheet locale="ru" caption="После (RU)" compact />
        </div>
        <div className="mt-5 flex flex-col items-stretch justify-center gap-2 sm:mt-6 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
          <a
            href={DEMO_SOURCE_HREF}
            download
            className="inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-white px-4 text-sm font-semibold text-[#1B242C] ring-1 ring-[#E6EBEF]"
          >
            <Download className="size-4" />
            Исходный PDF
          </a>
          <a
            href={DEMO_TRANSLATED_HREF}
            download
            className="inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-[#18757E] px-4 text-sm font-semibold text-white"
          >
            <Download className="size-4" />
            Переведённый PDF
          </a>
        </div>
        <div className="mt-6 grid gap-3 sm:mt-8 sm:grid-cols-2 sm:gap-4 xl:grid-cols-4">
          {EXAMPLES.map((item) => (
            <article
              key={item.title}
              className="rounded-2xl bg-white p-5 shadow-[0_10px_28px_rgba(27,36,44,0.05)] ring-1 ring-black/[0.04]"
            >
              <h3 className="font-bold text-[#1B242C]">{item.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[#5E6A75]">{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="how" className="scroll-mt-8">
        <h2 className="text-center text-xl font-extrabold tracking-tight text-[#1B242C] sm:text-3xl">
          Как работает
        </h2>
        <ol className="mt-6 grid gap-3 sm:mt-8 sm:grid-cols-2 sm:gap-4 xl:grid-cols-4">
          {STEPS.map((step, index) => (
            <li
              key={step.title}
              className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.04]"
            >
              <span className="text-sm font-semibold text-[#18757E]">Шаг {index + 1}</span>
              <h3 className="mt-1 font-bold text-[#1B242C]">{step.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-[#5E6A75]">{step.text}</p>
            </li>
          ))}
        </ol>
        <div className="mt-6 flex justify-center">
          <Button
            type="button"
            onClick={onScrollUpload}
            className="h-11 rounded-xl bg-[#18757E] px-6 font-semibold text-white hover:bg-[#14656d]"
          >
            Попробовать {freePages} {pagesWord(freePages)} бесплатно
          </Button>
        </div>
      </section>

      <section id="pricing" className="scroll-mt-8">
        <h2 className="text-center text-xl font-extrabold tracking-tight text-[#1B242C] sm:text-3xl">
          Стоимость
        </h2>
        <p className="mx-auto mt-2 max-w-xl text-center text-sm text-[#66737D] sm:text-base">
          От ~{PAGE_RATE_RUB} ₽ за страницу. Пакеты не сгорают.
        </p>
        <div className="mt-6 grid gap-3 sm:mt-8 sm:grid-cols-3">
          {PAGE_PACKAGES.map((item) => (
            <article
              key={item.id}
              className={
                item.featured
                  ? "relative rounded-2xl bg-white p-5 shadow-[0_12px_32px_rgba(24,117,126,0.12)] ring-2 ring-[#18757E]"
                  : "rounded-2xl bg-white p-5 ring-1 ring-[#E6EBEF]"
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
              <p className="mt-1 text-2xl font-extrabold text-[#1B242C]">{item.price}</p>
              <p className="mt-1 text-sm text-[#18757E]">
                {(item.priceRub / item.pages).toLocaleString("ru-RU", { maximumFractionDigits: 1 })} ₽/стр
              </p>
              <p className="mt-2 text-sm text-[#3C4953]">{item.note}</p>
              <Button
                type="button"
                disabled={Boolean(payingId)}
                onClick={() => {
                  setPayError("");
                  setPayingId(item.id);
                  void createPayment(item.id)
                    .then((created) => {
                      window.location.href = created.confirmation_url;
                    })
                    .catch((err: unknown) => {
                      setPayError(err instanceof ApiError ? err.message : "Не удалось открыть оплату.");
                      setPayingId("");
                    });
                }}
                className="mt-4 h-10 w-full rounded-xl bg-[#18757E] text-sm font-semibold text-white hover:bg-[#14656d]"
              >
                {payingId === item.id ? "Открываю оплату…" : "Купить"}
              </Button>
            </article>
          ))}
        </div>
        {payError ? <p className="mt-3 text-center text-sm text-[#B42318]">{payError}</p> : null}

        <div className="mx-auto mt-8 max-w-lg rounded-2xl bg-white p-5 ring-1 ring-[#E6EBEF]">
          <h3 className="font-bold text-[#1B242C]">Калькулятор</h3>
          <p className="mt-1 text-sm text-[#66737D]">
            Сколько страниц нужно — покажем минимальный пакет, который это покрывает.
          </p>
          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
            <label className="flex flex-col gap-1.5 text-sm text-[#5E6A75]">
              Страниц
              <Input
                type="number"
                inputMode="numeric"
                min={1}
                max={5000}
                value={pagesInput}
                onChange={(event) => {
                  const raw = event.target.value;
                  if (raw === "") {
                    setPagesInput("");
                    return;
                  }
                  const next = Number.parseInt(raw, 10);
                  if (!Number.isFinite(next)) return;
                  setPagesInput(String(Math.min(5000, Math.max(0, next))));
                }}
                onBlur={() => {
                  if (!pagesInput || Number.parseInt(pagesInput, 10) < 1) setPagesInput("1");
                }}
                className="h-11 rounded-xl bg-[#F8F9FA]"
              />
            </label>
            <div className="rounded-xl bg-[#F4F7F8] px-4 py-3 sm:min-w-40">
              <p className="text-xs tracking-wide text-[#6A7681] uppercase">К оплате</p>
              <p className="mt-0.5 text-2xl font-extrabold text-[#1B242C]">
                {estimate.priceRub.toLocaleString("ru-RU")} ₽
              </p>
              <p className="mt-0.5 text-xs text-[#5E6A75]">{estimate.label}</p>
            </div>
          </div>
          <Button
            type="button"
            onClick={onOpenPricing}
            className="mt-4 h-11 w-full rounded-xl bg-[#18757E] font-semibold text-white hover:bg-[#14656d]"
          >
            Перейти к оплате
          </Button>
        </div>
      </section>

      <section id="security" className="scroll-mt-8">
        <h2 className="text-center text-xl font-extrabold tracking-tight text-[#1B242C] sm:text-3xl">
          Безопасность документов
        </h2>
        <p className="mx-auto mt-2 max-w-2xl text-center text-sm text-[#66737D] sm:text-base">
          Коротко о том, где обрабатывается файл и что происходит после перевода.
        </p>
        <div className="mt-6 grid gap-3 sm:mt-8 sm:grid-cols-2 sm:gap-4">
          {SECURITY.map((item) => (
            <article key={item.title} className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.04]">
              <div className="flex items-center gap-2 text-[#18757E]">
                {item.title.includes("OCR") ? (
                  <Shield className="size-4" />
                ) : item.title.includes("Удаление") ? (
                  <Lock className="size-4" />
                ) : (
                  <Shield className="size-4" />
                )}
                <h3 className="font-bold text-[#1B242C]">{item.title}</h3>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-[#5E6A75]">{item.text}</p>
            </article>
          ))}
        </div>
      </section>

      <section id="faq" className="scroll-mt-8">
        <h2 className="text-center text-xl font-extrabold tracking-tight text-[#1B242C] sm:text-3xl">
          Частые вопросы
        </h2>
        <div className="mx-auto mt-6 max-w-3xl space-y-2.5 sm:mt-8 sm:space-y-3">
          {faq.map((item) => (
            <details
              key={item.q}
              className="group rounded-2xl bg-white px-4 py-3.5 ring-1 ring-black/[0.04] open:shadow-[0_10px_28px_rgba(27,36,44,0.05)] sm:px-5"
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 font-semibold text-[#1B242C] [&::-webkit-details-marker]:hidden">
                <span>{item.q}</span>
                <span className="grid size-7 shrink-0 place-items-center rounded-full bg-[#F4F7F8] text-[#18757E] transition group-open:bg-[#E7F3F4]">
                  <ChevronDown
                    aria-hidden
                    className="size-4 transition-transform duration-200 group-open:rotate-180"
                  />
                </span>
              </summary>
              <p className="mt-2 pr-10 text-sm leading-relaxed text-[#5E6A75]">{item.a}</p>
            </details>
          ))}
        </div>
      </section>

      <footer id="contacts" className="scroll-mt-8 border-t border-[#E6EBEF] pt-8 sm:pt-10">
        <div className="grid gap-6 sm:grid-cols-2 sm:gap-8 lg:grid-cols-4">
          <div>
            <p className="text-lg font-extrabold tracking-tight text-[#1B242C]">pdfine</p>
            <p className="mt-2 text-sm text-[#66737D]">
              Перевод PDF с сохранением вёрстки. Первые {freePages} {pagesWord(freePages)} — бесплатно.
            </p>
          </div>
          <div>
            <p className="text-sm font-semibold text-[#1B242C]">Навигация</p>
            <ul className="mt-2 space-y-1.5 text-sm text-[#5E6A75]">
              <li>
                <a href="#examples" className="hover:text-[#18757E]">
                  Примеры
                </a>
              </li>
              <li>
                <a href="#pricing" className="hover:text-[#18757E]">
                  Цены
                </a>
              </li>
              <li>
                <a href="#security" className="hover:text-[#18757E]">
                  Безопасность
                </a>
              </li>
              <li>
                <a href="#faq" className="hover:text-[#18757E]">
                  FAQ
                </a>
              </li>
            </ul>
          </div>
          <div>
            <p className="text-sm font-semibold text-[#1B242C]">Документы</p>
            <ul className="mt-2 space-y-1.5 text-sm text-[#5E6A75]">
              <li>
                <Link href="/offer" className="hover:text-[#18757E]">
                  Оферта
                </Link>
              </li>
              <li>
                <Link href="/privacy" className="hover:text-[#18757E]">
                  Политика конфиденциальности
                </Link>
              </li>
              <li>
                <Link href="/requisites" className="hover:text-[#18757E]">
                  Реквизиты
                </Link>
              </li>
            </ul>
          </div>
          <div>
            <p className="text-sm font-semibold text-[#1B242C]">Поддержка</p>
            <ul className="mt-2 space-y-2 text-sm text-[#5E6A75]">
              <li>
                <a href={`mailto:${SUPPORT_EMAIL}`} className="hover:text-[#18757E]">
                  {SUPPORT_EMAIL}
                </a>
              </li>
            </ul>
            <p className="mt-3 text-xs leading-relaxed text-[#8B97A3]">{LEGAL_ENTITY}</p>
          </div>
        </div>
        <p className="mt-8 text-center text-xs text-[#8B97A3]">
          © 2026 pdfine. Перевод через сторонний AI API — учитывайте конфиденциальность документов.
        </p>
      </footer>
    </div>
  );
}

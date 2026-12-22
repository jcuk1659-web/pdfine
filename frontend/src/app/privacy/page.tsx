import type { Metadata } from "next";

import { LegalPage } from "@/components/legal-page";
import { SELLER_INN, SELLER_NAME, SELLER_STATUS, SITE_NAME, SUPPORT_EMAIL } from "@/lib/site";

export const metadata: Metadata = {
  title: "Политика конфиденциальности",
  description: `Как ${SITE_NAME} обрабатывает файлы и персональные данные.`,
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <LegalPage title="Политика конфиденциальности">
      <p>
        Политика описывает, какие данные обрабатывает сервис {SITE_NAME} при переводе PDF и
        работе сайта.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">1. Какие данные</h2>
      <p>
        Файлы PDF, которые вы загружаете; текст фрагментов для перевода; технические данные
        сессии (cookie/токен баланса); при связке с Telegram — идентификатор чата через бота;
        адрес электронной почты, если вы сами пишете в поддержку.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">2. Куда передаётся содержимое</h2>
      <p>
        Текст блоков документа передаётся в OpenAI-совместимый API перевода (внешний провайдер,
        например DeepSeek). Мы не можем гарантировать политику хранения у провайдера модели.
        Не загружайте документы, которые нельзя отдавать стороннему AI.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">3. Хранение на сервере</h2>
      <p>
        Загрузки и результаты обрабатываются на сервере сервиса. Временные staging-файлы
        удаляются после обработки. Готовые файлы доступны для скачивания, пока действует ваша
        сессия/задача. Долговременный архив «навсегда» не является частью продукта.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">4. Cookies и баланс</h2>
      <p>
        Для учёта бесплатных страниц и пакетов используется токен сессии в браузере. Это нужно
        для работы сервиса, а не для рекламных трекеров третьих сторон на стороне продукта.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">5. Контакты</h2>
      <p>
        Оператор: {SELLER_STATUS} {SELLER_NAME}, ИНН {SELLER_INN}. Вопросы по данным:{" "}
        {SUPPORT_EMAIL}. Политика может обновляться; актуальная версия — на этой странице.
      </p>
    </LegalPage>
  );
}
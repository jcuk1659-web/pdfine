import type { Metadata } from "next";
import Link from "next/link";

import { LegalPage } from "@/components/legal-page";
import { MIN_PAYMENT_RUB, PAGE_RATE_RUB, minCheckoutPages } from "@/lib/pricing";
import { SELLER_INN, SELLER_NAME, SELLER_STATUS, SITE_NAME, SUPPORT_EMAIL } from "@/lib/site";

export const metadata: Metadata = {
  title: "Публичная оферта",
  description: `Условия оказания услуг сервиса ${SITE_NAME}.`,
  alternates: { canonical: "/offer" },
};

export default function OfferPage() {
  return (
    <LegalPage title="Публичная оферта">
      <p>
        Настоящий документ является предложением заключить договор на использование сервиса{" "}
        {SITE_NAME} (перевод PDF с сохранением вёрстки) на условиях ниже. Акцепт — загрузка
        файла, регистрация сессии или оплата страниц.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">1. Услуга</h2>
      <p>
        Сервис принимает PDF, переводит текстовые блоки через сторонний сервис ИИ и возвращает
        файл с сохранением координат блоков. Доступен встроенный редактор. Сканы обрабатываются
        с OCR при технической возможности.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">2. Стоимость</h2>
      <p>
        Стоимость — {PAGE_RATE_RUB} ₽ за страницу. Минимальная оплата — {MIN_PAYMENT_RUB} ₽
        ({minCheckoutPages()} страниц): если для файла нужно меньше, на баланс зачисляется{" "}
        {minCheckoutPages()} страниц. Страницы на балансе не сгорают, пока действует аккаунт.
        Бесплатная проба для нового пользователя ограничена числом страниц, указанным на сайте.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">3. Качество и возврат</h2>
      <p>
        Перед оплатой используйте бесплатную пробу на своём файле. При существенном браке после
        оплаты напишите на {SUPPORT_EMAIL} с примером страниц — рассмотрим компенсацию или
        повторную обработку. Автоматический возврат за «не понравилось» не гарантируется.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">4. Ограничения</h2>
      <p>
        Запрещено загружать материалы, распространять которые нельзя по закону. Сервис не
        предназначен для документов, которые нельзя передавать стороннему провайдеру ИИ.
      </p>
      <h2 className="pt-2 text-lg font-bold text-[#1B242C]">5. Реквизиты</h2>
      <p>
        Исполнитель: {SELLER_STATUS} {SELLER_NAME}, ИНН {SELLER_INN}. Контакт: {SUPPORT_EMAIL}.
        Актуальные реквизиты также на странице{" "}
        <Link href="/requisites" className="text-[#18757E] hover:underline">
          реквизитов
        </Link>
        .
      </p>
    </LegalPage>
  );
}

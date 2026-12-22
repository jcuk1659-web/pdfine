import type { Metadata } from "next";
import Link from "next/link";

import { LegalPage } from "@/components/legal-page";
import {
  SELLER_INN,
  SELLER_NAME,
  SELLER_STATUS,
  SITE_NAME,
  SITE_URL,
  SUPPORT_EMAIL,
} from "@/lib/site";

export const metadata: Metadata = {
  title: "Реквизиты",
  description: `Реквизиты исполнителя сервиса ${SITE_NAME}.`,
  alternates: { canonical: "/requisites" },
};

export default function RequisitesPage() {
  return (
    <LegalPage title="Реквизиты">
      <p>
        Исполнитель услуг сервиса {SITE_NAME} ({SITE_URL}).
      </p>
      <p>
        Статус: {SELLER_STATUS}
        <br />
        ФИО: {SELLER_NAME}
        <br />
        ИНН: {SELLER_INN}
        <br />
        Электронная почта:{" "}
        <a href={`mailto:${SUPPORT_EMAIL}`} className="text-[#18757E] hover:underline">
          {SUPPORT_EMAIL}
        </a>
      </p>
      <p>
        Условия оказания услуг — в{" "}
        <Link href="/offer" className="text-[#18757E] hover:underline">
          публичной оферте
        </Link>
        . Обработка данных — в{" "}
        <Link href="/privacy" className="text-[#18757E] hover:underline">
          политике конфиденциальности
        </Link>
        .
      </p>
    </LegalPage>
  );
}

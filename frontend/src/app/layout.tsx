import type { Metadata } from "next";
import { Manrope } from "next/font/google";

import { YandexMetrika } from "@/components/yandex-metrika";
import { SITE_NAME, SITE_URL } from "@/lib/site";

import "./globals.css";

const manrope = Manrope({
  subsets: ["latin", "cyrillic"],
  variable: "--font-manrope",
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: `${SITE_NAME} — перевод PDF с сохранением вёрстки`,
    template: `%s · ${SITE_NAME}`,
  },
  description:
    "Перевод PDF на русский с сохранением таблиц, схем и вёрстки. Первые 2 страницы бесплатно, дальше 2 ₽ за страницу.",
  alternates: {
    canonical: "/",
  },
  openGraph: {
    type: "website",
    locale: "ru_RU",
    url: SITE_URL,
    siteName: SITE_NAME,
    title: `${SITE_NAME} — перевод PDF с сохранением вёрстки`,
    description:
      "Перевод PDF на русский с таблицами и схемами на месте. Первые 2 страницы бесплатно, дальше 2 ₽ за страницу.",
  },
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "48x48", type: "image/x-icon" },
      { url: "/favicon-120.png", sizes: "120x120", type: "image/png" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  robots: {
    index: true,
    follow: true,
  },
  verification: {
    yandex: "5314ec82affd0ea1",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ru" className={`${manrope.variable} h-full antialiased`}>
      <body className="min-h-full bg-[#F8F9FA] text-[#1B242C]">
        {children}
        <YandexMetrika />
      </body>
    </html>
  );
}

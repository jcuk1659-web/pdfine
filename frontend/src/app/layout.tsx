import type { Metadata } from "next";
import { Manrope } from "next/font/google";
import "./globals.css";

const manrope = Manrope({
  subsets: ["latin", "cyrillic"],
  variable: "--font-manrope",
});

export const metadata: Metadata = {
  title: "Перевод технических PDF",
  description:
    "Перевод технических и бизнес-PDF с сохранением таблиц, схем и вёрстки.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ru" className={`${manrope.variable} h-full antialiased`}>
      <body className="min-h-full bg-[#F8F9FA] text-[#1B242C]">{children}</body>
    </html>
  );
}

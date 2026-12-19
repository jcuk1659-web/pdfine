import Link from "next/link";
import type { ReactNode } from "react";

export function LegalPage({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <main className="mx-auto min-h-screen w-full max-w-3xl px-4 py-10 sm:px-6">
      <Link href="/" className="text-sm font-medium text-[#18757E] hover:underline">
        ← На главную
      </Link>
      <h1 className="mt-6 text-3xl font-extrabold tracking-tight text-[#1B242C]">{title}</h1>
      <div className="prose-legal mt-8 space-y-4 text-[15px] leading-relaxed text-[#3C4953]">
        {children}
      </div>
    </main>
  );
}

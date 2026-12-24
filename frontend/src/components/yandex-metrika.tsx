"use client";

import { Suspense, useEffect, useRef } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import Script from "next/script";

import { METRIKA_ID, metrikaHit } from "@/lib/metrika";

function MetrikaHits() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const firstHit = useRef(true);

  useEffect(() => {
    if (firstHit.current) {
      firstHit.current = false;
      return;
    }
    const query = searchParams.toString();
    metrikaHit(query ? `${pathname}?${query}` : pathname);
  }, [pathname, searchParams]);

  return null;
}

/** Loads Yandex Metrika when NEXT_PUBLIC_YANDEX_METRIKA_ID is set. Webvisor stays off. */
export function YandexMetrika() {
  if (!/^\d+$/.test(METRIKA_ID)) return null;

  return (
    <>
      <Script id="yandex-metrika" strategy="afterInteractive">{`
        (function(m,e,t,r,i,k,a){m[i]=m[i]||function(){(m[i].a=m[i].a||[]).push(arguments)};
        m[i].l=1*new Date();
        for (var j = 0; j < document.scripts.length; j++) {if (document.scripts[j].src === r) { return; }}
        k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)})
        (window, document, "script", "https://mc.yandex.ru/metrika/tag.js", "ym");
        ym(${METRIKA_ID}, "init", {
          clickmap:true,
          trackLinks:true,
          accurateTrackBounce:true,
          webvisor:false
        });
      `}</Script>
      <noscript>
        <div>
          <img
            src={`https://mc.yandex.ru/watch/${METRIKA_ID}`}
            className="absolute -left-[9999px]"
            alt=""
          />
        </div>
      </noscript>
      <Suspense fallback={null}>
        <MetrikaHits />
      </Suspense>
    </>
  );
}

"""Check and connect Yandex Webmaster, Metrika, and Direct. Does not print the token."""

from __future__ import annotations

import argparse
import os
import sys

import httpx
from dotenv import load_dotenv

from backend.services.yandex_connect import (
    EXPECTED_GOALS,
    METRIKA_ID,
    SITE_URL,
    YandexConnectError,
    add_sitemap,
    add_webmaster_host,
    list_sitemaps,
    direct_campaign_report,
    direct_campaigns,
    find_site_host,
    goal_identifiers,
    metrika_counter,
    metrika_goal_stats,
    metrika_goals,
    start_meta_verification,
    webmaster_hosts,
    webmaster_user_id,
    webmaster_verification,
)


def _token() -> str:
    load_dotenv()
    token = (os.getenv("YANDEX_OAUTH_TOKEN") or "").strip()
    if not token:
        raise YandexConnectError("В .env нет YANDEX_OAUTH_TOKEN.")
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="Connect pdfine to Yandex APIs.")
    parser.add_argument("--verify", action="store_true", help="Start Webmaster META_TAG verification.")
    parser.add_argument("--sitemap", action="store_true", help="Submit sitemap after the site is verified.")
    parser.add_argument("--stats", action="store_true", help="Print Metrika visits and goal reaches since the campaign start.")
    args = parser.parse_args()

    try:
        token = _token()
        with httpx.Client(timeout=30) as client:
            _report_metrika(client, token, stats=args.stats)
            host = _report_webmaster(client, token, verify=args.verify, sitemap=args.sitemap)
            _report_direct(client, token)
            if host:
                print(f"host_id={host}")
    except (YandexConnectError, httpx.HTTPError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


def _report_metrika(client: httpx.Client, token: str, *, stats: bool = False) -> None:
    counter = metrika_counter(client, token)
    site = str(counter.get("site") or "")
    print(f"Метрика: счётчик {counter.get('id')}, сайт {site}")
    goals = metrika_goals(client, token)
    found = goal_identifiers(goals)
    missing = [name for name in EXPECTED_GOALS if name not in found]
    print(f"Метрика: целей {len(goals)}")
    if missing:
        print("Метрика: не найдены цели " + ", ".join(missing))
    else:
        print("Метрика: цели pdf_upload, payment_start, payment_success на месте")
    if str(counter.get("id")) != str(METRIKA_ID):
        raise YandexConnectError("Метрика: открыт другой счётчик.")
    if not stats:
        return
    goal_ids: list[int] = []
    labels: list[str] = []
    for goal in goals:
        goal_id = goal.get("id")
        if not isinstance(goal_id, int):
            continue
        names = goal_identifiers([goal])
        label = next((name for name in EXPECTED_GOALS if name in names), str(goal.get("name") or goal_id))
        goal_ids.append(goal_id)
        labels.append(label)
        print(f"Метрика: цель {label} id={goal_id}")
    payload = metrika_goal_stats(client, token, goal_ids)
    totals = payload.get("totals") or []
    print("Метрика: визиты", totals[0] if totals else 0, "посетители", totals[1] if len(totals) > 1 else 0)
    if len(totals) > 4:
        print(
            "Метрика: отказы",
            round(float(totals[2]), 1),
            "длительность",
            round(float(totals[3])),
            "глубина",
            round(float(totals[4]), 2),
        )
    for index, label in enumerate(labels):
        reaches = totals[5 + index * 2] if len(totals) > 5 + index * 2 else 0
        visits = totals[6 + index * 2] if len(totals) > 6 + index * 2 else 0
        print(f"Метрика: {label} достижений {reaches}, визитов с целью {visits}")
    for row in payload.get("data") or []:
        if not isinstance(row, dict):
            continue
        dims = row.get("dimensions") or []
        metrics = row.get("metrics") or []
        source = ""
        if dims and isinstance(dims[0], dict):
            source = str(dims[0].get("name") or "")
        print(f"Метрика: источник {source}, визиты {metrics[0] if metrics else 0}")


def _report_webmaster(client: httpx.Client, token: str, *, verify: bool, sitemap: bool) -> str:
    user_id = webmaster_user_id(client, token)
    hosts = webmaster_hosts(client, token, user_id)
    host = find_site_host(hosts)
    if host is None:
        added = add_webmaster_host(client, token, user_id)
        host_id = str(added.get("host_id") or "")
        print(f"Вебмастер: сайт {SITE_URL} добавлен")
    else:
        host_id = str(host.get("host_id") or "")
        print(f"Вебмастер: сайт уже есть, статус {host.get('verified')}")
    if not host_id:
        raise YandexConnectError("Вебмастер: нет host_id.")

    info = webmaster_verification(client, token, user_id, host_id)
    state = str(info.get("verification_state") or "")
    code = str(info.get("verification_uin") or "")
    print(f"Вебмастер: подтверждение {state}")
    if code:
        print(f"verification_uin={code}")
    if verify and state != "VERIFIED":
        started = start_meta_verification(client, token, user_id, host_id)
        print(f"Вебмастер: проверка запущена, статус {started.get('verification_state')}")
    if sitemap and state == "VERIFIED":
        try:
            add_sitemap(client, token, user_id, host_id)
            print("Вебмастер: sitemap отправлен")
        except YandexConnectError as exc:
            print(str(exc))
        sitemaps = list_sitemaps(client, token, user_id, host_id)
        print(f"Вебмастер: sitemap в кабинете {len(sitemaps)}")
    return host_id


def _report_direct(client: httpx.Client, token: str) -> None:
    try:
        campaigns = direct_campaigns(client, token)
    except YandexConnectError as exc:
        print(str(exc))
        return
    if not campaigns:
        print("Директ: доступ есть, список campaigns.get пуст")
        report = direct_campaign_report(client, token)
        if report:
            print("Директ: отчёт")
            print(report)
        else:
            print("Директ: отчёт за сегодня пока пуст")
        return
    for campaign in campaigns:
        print(
            "Директ: "
            f"{campaign.get('Id')} {campaign.get('Name')} "
            f"{campaign.get('State')} {campaign.get('Status')} "
            f"{campaign.get('StatusClarification') or ''}".strip()
        )


if __name__ == "__main__":
    raise SystemExit(main())

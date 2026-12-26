"""Connect pdfine to Yandex Webmaster, Metrika, and Direct APIs.

The OAuth token stays in the environment and is never logged.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

WEBMASTER_API = "https://api.webmaster.yandex.net/v4"
METRIKA_API = "https://api-metrika.yandex.net"
DIRECT_API = "https://api.direct.yandex.com/json/v5"
SITE_URL = "https://pdfine.ru"
METRIKA_ID = 115575751
EXPECTED_GOALS = ("pdf_upload", "payment_start", "payment_success")


class YandexConnectError(RuntimeError):
    """Raised when a Yandex API call fails."""


def _oauth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"OAuth {token.strip()}"}


def _raise_for_api(service: str, response: httpx.Response) -> None:
    if response.is_success:
        return
    detail = response.text.strip().replace("\n", " ")[:240]
    raise YandexConnectError(f"{service}: HTTP {response.status_code}. {detail}")


def webmaster_user_id(client: httpx.Client, token: str) -> int:
    response = client.get(f"{WEBMASTER_API}/user", headers=_oauth_headers(token))
    _raise_for_api("Вебмастер", response)
    user_id = response.json().get("user_id")
    if not isinstance(user_id, int):
        raise YandexConnectError("Вебмастер: не получен user_id.")
    return user_id


def webmaster_hosts(client: httpx.Client, token: str, user_id: int) -> list[dict[str, Any]]:
    response = client.get(
        f"{WEBMASTER_API}/user/{user_id}/hosts",
        headers=_oauth_headers(token),
    )
    _raise_for_api("Вебмастер", response)
    hosts = response.json().get("hosts") or []
    return [host for host in hosts if isinstance(host, dict)]


def find_site_host(hosts: list[dict[str, Any]], site_url: str = SITE_URL) -> dict[str, Any] | None:
    needle = site_url.rstrip("/").lower().removeprefix("https://").removeprefix("http://")
    for host in hosts:
        for key in ("ascii_host_url", "unicode_host_url", "host_url"):
            value = str(host.get(key) or "").lower()
            if needle in value:
                return host
    return None


def add_webmaster_host(client: httpx.Client, token: str, user_id: int, site_url: str = SITE_URL) -> dict[str, Any]:
    response = client.post(
        f"{WEBMASTER_API}/user/{user_id}/hosts",
        headers={**_oauth_headers(token), "Content-Type": "application/json"},
        json={"host_url": site_url},
    )
    _raise_for_api("Вебмастер", response)
    payload = response.json()
    if not isinstance(payload, dict):
        raise YandexConnectError("Вебмастер: сайт не добавлен.")
    return payload


def webmaster_verification(
    client: httpx.Client,
    token: str,
    user_id: int,
    host_id: str,
) -> dict[str, Any]:
    response = client.get(
        f"{WEBMASTER_API}/user/{user_id}/hosts/{quote(host_id, safe='')}/verification",
        headers=_oauth_headers(token),
    )
    _raise_for_api("Вебмастер", response)
    payload = response.json()
    if not isinstance(payload, dict):
        raise YandexConnectError("Вебмастер: нет данных подтверждения.")
    return payload


def start_meta_verification(
    client: httpx.Client,
    token: str,
    user_id: int,
    host_id: str,
) -> dict[str, Any]:
    response = client.post(
        f"{WEBMASTER_API}/user/{user_id}/hosts/{quote(host_id, safe='')}/verification",
        headers=_oauth_headers(token),
        params={"verification_type": "META_TAG"},
    )
    _raise_for_api("Вебмастер", response)
    payload = response.json()
    if not isinstance(payload, dict):
        raise YandexConnectError("Вебмастер: проверка прав не запущена.")
    return payload


def list_sitemaps(
    client: httpx.Client,
    token: str,
    user_id: int,
    host_id: str,
) -> list[dict[str, Any]]:
    response = client.get(
        f"{WEBMASTER_API}/user/{user_id}/hosts/{quote(host_id, safe='')}/user-added-sitemaps",
        headers=_oauth_headers(token),
    )
    _raise_for_api("Вебмастер", response)
    payload = response.json()
    sitemaps = payload.get("sitemaps") if isinstance(payload, dict) else None
    if not isinstance(sitemaps, list):
        return []
    return [item for item in sitemaps if isinstance(item, dict)]


def add_sitemap(
    client: httpx.Client,
    token: str,
    user_id: int,
    host_id: str,
    sitemap_url: str = f"{SITE_URL}/sitemap.xml",
) -> dict[str, Any]:
    response = client.post(
        f"{WEBMASTER_API}/user/{user_id}/hosts/{quote(host_id, safe='')}/user-added-sitemaps",
        headers={**_oauth_headers(token), "Content-Type": "application/json"},
        json={"url": sitemap_url},
        timeout=60,
    )
    if response.status_code in {409, 504}:
        existing = list_sitemaps(client, token, user_id, host_id)
        if any(sitemap_url in str(item.get("sitemap_url") or item.get("url") or "") for item in existing):
            return {"sitemap_url": sitemap_url, "already_added": True}
        if response.status_code == 409:
            return {"sitemap_url": sitemap_url, "already_added": True}
    _raise_for_api("Вебмастер", response)
    payload = response.json()
    return payload if isinstance(payload, dict) else {"sitemap_url": sitemap_url}


def metrika_counter(client: httpx.Client, token: str, counter_id: int = METRIKA_ID) -> dict[str, Any]:
    response = client.get(
        f"{METRIKA_API}/management/v1/counter/{counter_id}",
        headers=_oauth_headers(token),
    )
    _raise_for_api("Метрика", response)
    counter = response.json().get("counter")
    if not isinstance(counter, dict):
        raise YandexConnectError("Метрика: счётчик не найден.")
    return counter


def metrika_goals(client: httpx.Client, token: str, counter_id: int = METRIKA_ID) -> list[dict[str, Any]]:
    response = client.get(
        f"{METRIKA_API}/management/v1/counter/{counter_id}/goals",
        headers=_oauth_headers(token),
    )
    _raise_for_api("Метрика", response)
    goals = response.json().get("goals") or []
    return [goal for goal in goals if isinstance(goal, dict)]


def metrika_goal_stats(
    client: httpx.Client,
    token: str,
    goal_ids: list[int],
    *,
    date1: str = "2026-12-24",
    date2: str = "today",
    counter_id: int = METRIKA_ID,
) -> dict[str, Any]:
    metrics = ["ym:s:visits", "ym:s:users", "ym:s:bounceRate", "ym:s:avgVisitDurationSeconds", "ym:s:pageDepth"]
    for goal_id in goal_ids:
        metrics.append(f"ym:s:goal{goal_id}reaches")
        metrics.append(f"ym:s:goal{goal_id}visits")
    response = client.get(
        f"{METRIKA_API}/stat/v1/data",
        headers=_oauth_headers(token),
        params={
            "ids": str(counter_id),
            "metrics": ",".join(metrics),
            "dimensions": "ym:s:lastTrafficSource",
            "date1": date1,
            "date2": date2,
            "limit": "20",
            "accuracy": "full",
            "filters": "ym:s:lastTrafficSource=='ad'",
        },
    )
    _raise_for_api("Метрика", response)
    payload = response.json()
    if not isinstance(payload, dict):
        raise YandexConnectError("Метрика: нет статистики.")
    return payload


def goal_identifiers(goals: list[dict[str, Any]]) -> set[str]:
    found: set[str] = set()
    for goal in goals:
        for condition in goal.get("conditions") or []:
            if isinstance(condition, dict) and condition.get("url"):
                found.add(str(condition["url"]))
        name = str(goal.get("name") or "").strip()
        if name:
            found.add(name)
    return found


def direct_campaigns(client: httpx.Client, token: str) -> list[dict[str, Any]]:
    body = {
        "method": "get",
        "params": {
            "SelectionCriteria": {},
            "FieldNames": ["Id", "Name", "State", "Status", "StatusClarification", "Type"],
        },
    }
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Accept-Language": "ru",
        "Content-Type": "application/json",
    }
    last_error = ""
    saw_success = False
    for url in (f"{DIRECT_API}/campaigns", "https://api.direct.yandex.com/json/v501/campaigns"):
        response = client.post(url, headers=headers, json=body)
        payload = response.json() if response.content else {}
        if response.is_success and isinstance(payload, dict) and "error" not in payload:
            saw_success = True
            campaigns = ((payload.get("result") or {}).get("Campaigns")) or []
            found = [item for item in campaigns if isinstance(item, dict)]
            if found:
                return found
            continue
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            error = payload["error"]
            last_error = f"{error.get('error_code')}: {error.get('error_string') or error.get('error_detail')}"
        else:
            last_error = f"HTTP {response.status_code}"
    if saw_success:
        return []
    raise YandexConnectError(f"Директ: {last_error or 'нет ответа'}")


def direct_campaign_report(client: httpx.Client, token: str) -> str:
    """Return today's campaign report. Master campaigns appear here even when campaigns.get is empty."""

    body = {
        "params": {
            "SelectionCriteria": {},
            "FieldNames": ["CampaignId", "CampaignName", "Impressions", "Clicks", "Cost"],
            "ReportName": "pdfine-campaign-check-period",
            "ReportType": "CAMPAIGN_PERFORMANCE_REPORT",
            "DateRangeType": "LAST_5_DAYS",
            "Format": "TSV",
            "IncludeVAT": "YES",
        }
    }
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Accept-Language": "ru",
        "processingMode": "auto",
        "returnMoneyInMicros": "false",
        "skipReportHeader": "true",
        "skipReportSummary": "true",
        "Content-Type": "application/json",
    }
    response = client.post(
        "https://api.direct.yandex.com/json/v5/reports",
        headers=headers,
        json=body,
        timeout=60,
    )
    if response.status_code in {201, 202}:
        return ""
    if not response.is_success:
        detail = response.text.strip().replace("\n", " ")[:240]
        raise YandexConnectError(f"Директ: HTTP {response.status_code}. {detail}")
    return response.text.strip()

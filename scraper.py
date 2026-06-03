"""Core SerpApi + Playwright scraping workflow for the Streamlit app."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Generator, Iterable
from urllib.parse import urlparse

import requests
from playwright.sync_api import Browser, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

from extractors import ContactDetails, discover_contact_links, extract_contacts_from_html


@dataclass(slots=True)
class ScrapeResult:
    domain: str
    url: str
    phones: set[str] = field(default_factory=set)
    mobiles: set[str] = field(default_factory=set)
    emails: set[str] = field(default_factory=set)
    error: str = ""

    def as_row(self) -> dict[str, str]:
        return {
            "Domain": self.domain,
            "Phones": "; ".join(sorted(self.phones)),
            "Mobiles": "; ".join(sorted(self.mobiles)),
            "Emails": "; ".join(sorted(self.emails)),
            "Error": self.error,
        }


@dataclass(slots=True)
class ScrapeEvent:
    kind: str
    message: str
    current: int = 0
    total: int = 0
    result: ScrapeResult | None = None


class SerpApiError(RuntimeError):
    """Raised when SerpApi cannot return usable Google Search results."""


def normalize_domain(url: str) -> str:
    parsed = urlparse(url if "://" in url else f"https://{url}")
    return parsed.netloc.lower().removeprefix("www.")


def search_google_serpapi(query: str, api_key: str, max_results: int = 25) -> list[str]:
    """Return unique organic result URLs from Google Search via SerpApi."""

    if not api_key:
        raise SerpApiError("A SerpApi API key is required.")
    if not query.strip():
        raise SerpApiError("A search query is required.")

    params = {
        "engine": "google",
        "q": query,
        "api_key": api_key,
        "num": min(max(max_results, 1), 100),
    }
    response = requests.get("https://serpapi.com/search.json", params=params, timeout=30)
    if response.status_code >= 400:
        raise SerpApiError(f"SerpApi request failed ({response.status_code}): {response.text[:300]}")

    payload = response.json()
    if payload.get("error"):
        raise SerpApiError(str(payload["error"]))

    urls: list[str] = []
    seen_domains: set[str] = set()
    for item in payload.get("organic_results", []):
        link = item.get("link")
        if not link:
            continue
        parsed = urlparse(link)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        domain = normalize_domain(link)
        if domain in seen_domains:
            continue
        seen_domains.add(domain)
        urls.append(link)
        if len(urls) >= max_results:
            break

    return urls


def _page_html(page: Page, url: str, timeout_ms: int) -> str:
    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    try:
        page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 8_000))
    except PlaywrightTimeoutError:
        # Many modern sites keep connections open. DOM content is enough for extraction.
        pass
    return page.content()


def scrape_site(
    browser: Browser,
    url: str,
    *,
    default_region: str = "US",
    timeout_ms: int = 20_000,
    max_contact_pages: int = 4,
) -> ScrapeResult:
    """Render a site and extract contacts from home, header/footer, about/contact pages."""

    domain = normalize_domain(url)
    details = ContactDetails()
    visited: set[str] = set()

    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        viewport={"width": 1366, "height": 900},
        ignore_https_errors=True,
    )
    page = context.new_page()

    try:
        home_html = _page_html(page, url, timeout_ms)
        visited.add(page.url.split("#", 1)[0])
        details.merge(extract_contacts_from_html(home_html, default_region=default_region))

        contact_links = discover_contact_links(home_html, page.url, limit=max_contact_pages)
        for link in contact_links:
            if link in visited:
                continue
            try:
                html = _page_html(page, link, timeout_ms)
                visited.add(link)
                details.merge(extract_contacts_from_html(html, default_region=default_region))
            except Exception:
                # Individual subpages fail frequently; continue with the rest of the site.
                continue

        return ScrapeResult(
            domain=domain,
            url=url,
            phones=details.phones,
            mobiles=details.mobiles,
            emails=details.emails,
        )
    except Exception as exc:
        return ScrapeResult(domain=domain, url=url, error=str(exc))
    finally:
        context.close()


def run_scrape(
    query: str,
    api_key: str | None = None,
    *,
    max_results: int = 25,
    default_region: str = "US",
    timeout_ms: int = 20_000,
    delay_seconds: float = 0.25,
) -> Generator[ScrapeEvent, None, None]:
    """Yield progress/results while scraping Google results for contact details."""

    api_key = api_key or os.getenv("SERPAPI_API_KEY", "")
    yield ScrapeEvent(kind="status", message="Searching Google with SerpApi...")
    urls = search_google_serpapi(query, api_key, max_results=max_results)
    total = len(urls)

    if total == 0:
        yield ScrapeEvent(kind="done", message="No organic results found.", current=0, total=0)
        return

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            for index, url in enumerate(urls, start=1):
                domain = normalize_domain(url)
                yield ScrapeEvent(
                    kind="progress",
                    message=f"Processing [{index}/{total}]: {domain}",
                    current=index,
                    total=total,
                )
                result = scrape_site(
                    browser,
                    url,
                    default_region=default_region,
                    timeout_ms=timeout_ms,
                )
                yield ScrapeEvent(
                    kind="result",
                    message=(f"Completed {domain}" if not result.error else f"Error on {domain}: {result.error}"),
                    current=index,
                    total=total,
                    result=result,
                )
                if delay_seconds > 0:
                    time.sleep(delay_seconds)
        finally:
            browser.close()

    yield ScrapeEvent(kind="done", message=f"Finished processing {total} sites.", current=total, total=total)


def rows_from_results(results: Iterable[ScrapeResult]) -> list[dict[str, str]]:
    return [result.as_row() for result in results]

#!/usr/bin/env python3
"""
İzmir Cuma & Cumartesi Konser Etkinlik Scraper
===============================================
Kaynaklar: bubilet.com | biletix.com | biletinial.com

Kullanım:
    python izmir_concert_scraper.py
    python izmir_concert_scraper.py --output json
    python izmir_concert_scraper.py --headless false   # tarayıcıyı görünür aç
"""

import asyncio
import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict, field
from datetime import date, timedelta
from typing import Optional

from playwright.async_api import async_playwright, Page, Browser

# ---------------------------------------------------------------------------
# Veri modeli
# ---------------------------------------------------------------------------

@dataclass
class Event:
    title: str
    date: str
    time: str
    venue: str
    price: str
    source: str
    url: str = ""

# ---------------------------------------------------------------------------
# Yardımcı: cuma & cumartesi tarihlerini hesapla
# ---------------------------------------------------------------------------

def get_upcoming_friday_saturday() -> tuple[date, date]:
    """Bu haftanın (ya da geldiyse gelecek haftanın) cuma/cumartesisini döner."""
    today = date.today()
    days_until_friday = (4 - today.weekday()) % 7
    # Bugün cumaysa → bugünü dahil et; geçtiyse sonraki haftaya atla
    if days_until_friday == 0 and today.weekday() == 4:
        friday = today
    else:
        if days_until_friday == 0:
            days_until_friday = 7
        friday = today + timedelta(days=days_until_friday)
    saturday = friday + timedelta(days=1)
    return friday, saturday


def is_target_date(date_str: str, friday: date, saturday: date) -> bool:
    """Tarih stringinin cuma veya cumartesiye ait olup olmadığını kontrol eder."""
    if not date_str:
        return True  # tarih belirlenemezse dahil et, filtreleme yapma
    # Desteklenen formatlar: "14.04.2026", "14/04/2026", "2026-04-14",
    #                        "14 Nisan 2026", "Cuma 14 Nisan"
    tr_months = {
        "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4,
        "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8,
        "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
    }
    date_str_lower = date_str.lower().strip()
    parsed: Optional[date] = None

    # ISO format: 2026-04-14
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', date_str)
    if m:
        parsed = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    # dd.mm.yyyy veya dd/mm/yyyy
    if not parsed:
        m = re.search(r'(\d{1,2})[./](\d{1,2})[./](\d{4})', date_str)
        if m:
            parsed = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))

    # "14 Nisan 2026" veya "14 nisan"
    if not parsed:
        for tr_name, month_num in tr_months.items():
            if tr_name in date_str_lower:
                day_m = re.search(r'(\d{1,2})', date_str)
                year_m = re.search(r'(202\d)', date_str)
                if day_m:
                    year = int(year_m.group(1)) if year_m else friday.year
                    try:
                        parsed = date(year, month_num, int(day_m.group(1)))
                    except ValueError:
                        pass
                break

    if parsed:
        return parsed in (friday, saturday)

    # Türkçe gün adı geçiyorsa
    if "cuma" in date_str_lower and "cumartesi" not in date_str_lower:
        return True
    if "cumartesi" in date_str_lower:
        return True

    return False  # tarih parse edilemedi ve gün adı da yok → dışla


# ---------------------------------------------------------------------------
# Ortak sayfa yardımcıları
# ---------------------------------------------------------------------------

async def safe_text(page: Page, selector: str, default: str = "") -> str:
    """Selector varsa inner_text döner, yoksa default."""
    try:
        el = await page.query_selector(selector)
        if el:
            return (await el.inner_text()).strip()
    except Exception:
        pass
    return default


async def wait_and_scroll(page: Page, timeout: int = 8000) -> None:
    """Sayfa yüklendikten sonra lazy-load içerikleri tetiklemek için scroll yapar."""
    try:
        await page.wait_for_load_state("networkidle", timeout=timeout)
    except Exception:
        pass
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    await asyncio.sleep(1.5)
    await page.evaluate("window.scrollTo(0, 0)")
    await asyncio.sleep(0.5)


# ---------------------------------------------------------------------------
# Scraper 1 – bubilet.com
# ---------------------------------------------------------------------------

BUBILET_URLS = [
    "https://www.bubilet.com/izmir-etkinlikleri",
    "https://www.bubilet.com/konserler/izmir",
]

# CSS selector'lar: site güncellenirse buradan düzelt
BUBILET_SELECTORS = {
    "event_card":  ".event-card, .etkinlik-karti, [class*='EventCard'], [class*='event-item']",
    "title":       ".event-name, .title, h3, h2, [class*='title'], [class*='name']",
    "date":        ".event-date, .date, [class*='date'], [class*='tarih'], time",
    "time":        ".event-time, .time, [class*='time'], [class*='saat']",
    "venue":       ".event-venue, .venue, [class*='venue'], [class*='mekan'], [class*='location']",
    "price":       ".price, .fiyat, [class*='price'], [class*='fiyat']",
}


async def scrape_bubilet(browser: Browser, friday: date, saturday: date) -> list[Event]:
    events: list[Event] = []
    page = await browser.new_page()
    await page.set_extra_http_headers({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "tr-TR,tr;q=0.9",
    })

    url_used = None
    for url in BUBILET_URLS:
        try:
            resp = await page.goto(url, timeout=20000, wait_until="domcontentloaded")
            if resp and resp.status < 400:
                url_used = url
                break
        except Exception:
            continue

    if not url_used:
        print("[bubilet.com] Sayfa açılamadı.", file=sys.stderr)
        await page.close()
        return events

    await wait_and_scroll(page)

    cards = await page.query_selector_all(BUBILET_SELECTORS["event_card"])
    print(f"[bubilet.com] {len(cards)} etkinlik kartı bulundu.")

    for card in cards:
        async def get(sel):
            try:
                el = await card.query_selector(sel)
                return (await el.inner_text()).strip() if el else ""
            except Exception:
                return ""

        title  = await get(BUBILET_SELECTORS["title"])
        dt     = await get(BUBILET_SELECTORS["date"])
        time_  = await get(BUBILET_SELECTORS["time"])
        venue  = await get(BUBILET_SELECTORS["venue"])
        price  = await get(BUBILET_SELECTORS["price"])

        href = ""
        try:
            a = await card.query_selector("a")
            if a:
                href = (await a.get_attribute("href")) or ""
                if href and not href.startswith("http"):
                    href = "https://www.bubilet.com" + href
        except Exception:
            pass

        if not title:
            continue
        if not is_target_date(dt, friday, saturday):
            continue

        events.append(Event(
            title=title, date=dt, time=time_ or "—",
            venue=venue or "—", price=price or "—",
            source="bubilet.com", url=href,
        ))

    await page.close()
    return events


# ---------------------------------------------------------------------------
# Scraper 2 – biletix.com
# ---------------------------------------------------------------------------

BILETIX_URL = "https://www.biletix.com/search/IZMIR/tr#"

BILETIX_SELECTORS = {
    "event_card":  ".event, .event-item, [class*='eventCard'], [class*='EventItem'], .srch_event",
    "title":       ".title, .event-title, h3, h2, [class*='title']",
    "date":        ".date, [class*='date'], [class*='tarih'], time",
    "time":        ".time, [class*='time'], [class*='saat']",
    "venue":       ".venue, [class*='venue'], [class*='mekan'], [class*='hall']",
    "price":       ".price, [class*='price'], [class*='fiyat']",
}


async def scrape_biletix(browser: Browser, friday: date, saturday: date) -> list[Event]:
    events: list[Event] = []
    page = await browser.new_page()
    await page.set_extra_http_headers({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "tr-TR,tr;q=0.9",
    })

    try:
        resp = await page.goto(BILETIX_URL, timeout=25000, wait_until="domcontentloaded")
        if not resp or resp.status >= 400:
            print(f"[biletix.com] HTTP {resp.status if resp else '?'}", file=sys.stderr)
            await page.close()
            return events
    except Exception as e:
        print(f"[biletix.com] Sayfa açılamadı: {e}", file=sys.stderr)
        await page.close()
        return events

    # Biletix SPA olduğundan JS render için bekle
    await asyncio.sleep(3)
    await wait_and_scroll(page, timeout=12000)

    cards = await page.query_selector_all(BILETIX_SELECTORS["event_card"])
    print(f"[biletix.com] {len(cards)} etkinlik kartı bulundu.")

    for card in cards:
        async def get(sel):
            try:
                el = await card.query_selector(sel)
                return (await el.inner_text()).strip() if el else ""
            except Exception:
                return ""

        title  = await get(BILETIX_SELECTORS["title"])
        dt     = await get(BILETIX_SELECTORS["date"])
        time_  = await get(BILETIX_SELECTORS["time"])
        venue  = await get(BILETIX_SELECTORS["venue"])
        price  = await get(BILETIX_SELECTORS["price"])

        href = ""
        try:
            a = await card.query_selector("a")
            if a:
                href = (await a.get_attribute("href")) or ""
                if href and not href.startswith("http"):
                    href = "https://www.biletix.com" + href
        except Exception:
            pass

        if not title:
            continue
        if not is_target_date(dt, friday, saturday):
            continue

        events.append(Event(
            title=title, date=dt, time=time_ or "—",
            venue=venue or "—", price=price or "—",
            source="biletix.com", url=href,
        ))

    await page.close()
    return events


# ---------------------------------------------------------------------------
# Scraper 3 – biletinial.com
# ---------------------------------------------------------------------------

BILETINIAL_URLS = [
    "https://www.biletinial.com/izmir-etkinlikleri",
    "https://www.biletinial.com/etkinlikler?sehir=izmir",
    "https://www.biletinial.com/category/konser?city=izmir",
]

BILETINIAL_SELECTORS = {
    "event_card":  ".event-card, .event-item, [class*='EventCard'], [class*='event']",
    "title":       "h2, h3, .title, .event-title, [class*='title']",
    "date":        ".date, [class*='date'], [class*='tarih'], time",
    "time":        ".time, [class*='time'], [class*='saat']",
    "venue":       ".venue, .location, [class*='venue'], [class*='mekan'], [class*='location']",
    "price":       ".price, [class*='price'], [class*='fiyat']",
}


async def scrape_biletinial(browser: Browser, friday: date, saturday: date) -> list[Event]:
    events: list[Event] = []
    page = await browser.new_page()
    await page.set_extra_http_headers({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "tr-TR,tr;q=0.9",
    })

    url_used = None
    for url in BILETINIAL_URLS:
        try:
            resp = await page.goto(url, timeout=20000, wait_until="domcontentloaded")
            if resp and resp.status < 400:
                url_used = url
                break
        except Exception:
            continue

    if not url_used:
        print("[biletinial.com] Sayfa açılamadı.", file=sys.stderr)
        await page.close()
        return events

    await wait_and_scroll(page)

    cards = await page.query_selector_all(BILETINIAL_SELECTORS["event_card"])
    print(f"[biletinial.com] {len(cards)} etkinlik kartı bulundu.")

    for card in cards:
        async def get(sel):
            try:
                el = await card.query_selector(sel)
                return (await el.inner_text()).strip() if el else ""
            except Exception:
                return ""

        title  = await get(BILETINIAL_SELECTORS["title"])
        dt     = await get(BILETINIAL_SELECTORS["date"])
        time_  = await get(BILETINIAL_SELECTORS["time"])
        venue  = await get(BILETINIAL_SELECTORS["venue"])
        price  = await get(BILETINIAL_SELECTORS["price"])

        href = ""
        try:
            a = await card.query_selector("a")
            if a:
                href = (await a.get_attribute("href")) or ""
                if href and not href.startswith("http"):
                    href = "https://www.biletinial.com" + href
        except Exception:
            pass

        if not title:
            continue
        if not is_target_date(dt, friday, saturday):
            continue

        events.append(Event(
            title=title, date=dt, time=time_ or "—",
            venue=venue or "—", price=price or "—",
            source="biletinial.com", url=href,
        ))

    await page.close()
    return events


# ---------------------------------------------------------------------------
# Çıktı formatları
# ---------------------------------------------------------------------------

def print_table(events: list[Event], friday: date, saturday: date) -> None:
    """Terminale okunabilir tablo formatında yazar."""
    if not events:
        print("\nHiç etkinlik bulunamadı.\n")
        return

    # Kaynağa göre grupla
    by_source: dict[str, list[Event]] = {}
    for e in events:
        by_source.setdefault(e.source, []).append(e)

    header = f"\n{'=' * 70}"
    print(header)
    print(f"  İZMİR KONSER ETKİNLİKLERİ  |  "
          f"Cuma: {friday.strftime('%d.%m.%Y')}  |  "
          f"Cumartesi: {saturday.strftime('%d.%m.%Y')}")
    print(header)

    for source, evs in by_source.items():
        print(f"\n▶ {source.upper()}  ({len(evs)} etkinlik)\n")
        print(f"  {'Etkinlik Adı':<35} {'Tarih':<12} {'Saat':<8} {'Mekan':<25} {'Fiyat'}")
        print(f"  {'-'*35} {'-'*12} {'-'*8} {'-'*25} {'-'*12}")
        for e in evs:
            title  = e.title[:33] + ".." if len(e.title) > 35 else e.title
            venue  = e.venue[:23] + ".." if len(e.venue) > 25 else e.venue
            print(f"  {title:<35} {e.date:<12} {e.time:<8} {venue:<25} {e.price}")
        print()

    print(f"Toplam: {len(events)} etkinlik\n")


def print_json(events: list[Event]) -> None:
    print(json.dumps([asdict(e) for e in events], ensure_ascii=False, indent=2))


# ---------------------------------------------------------------------------
# Ana çalıştırıcı
# ---------------------------------------------------------------------------

async def run(headless: bool = True, output: str = "table") -> list[Event]:
    friday, saturday = get_upcoming_friday_saturday()
    print(f"Tarih aralığı: {friday.strftime('%d.%m.%Y')} (Cuma) – "
          f"{saturday.strftime('%d.%m.%Y')} (Cumartesi)")
    print("Tarayıcı başlatılıyor...\n")

    all_events: list[Event] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            headless=headless,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )

        # Üç scraper'ı paralel çalıştır
        results = await asyncio.gather(
            scrape_bubilet(browser, friday, saturday),
            scrape_biletix(browser, friday, saturday),
            scrape_biletinial(browser, friday, saturday),
            return_exceptions=True,
        )

        for r in results:
            if isinstance(r, Exception):
                print(f"[HATA] {r}", file=sys.stderr)
            else:
                all_events.extend(r)

        await browser.close()

    # Tarihe göre sırala
    all_events.sort(key=lambda e: (e.date, e.time, e.source))

    if output == "json":
        print_json(all_events)
    else:
        print_table(all_events, friday, saturday)

    return all_events


def main():
    parser = argparse.ArgumentParser(
        description="İzmir Cuma-Cumartesi Konser Scraper",
    )
    parser.add_argument(
        "--headless",
        type=lambda v: v.lower() != "false",
        default=True,
        metavar="true|false",
        help="Tarayıcı görünür açılsın mı? (default: true = gizli)",
    )
    parser.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Çıktı formatı (default: table)",
    )
    args = parser.parse_args()
    asyncio.run(run(headless=args.headless, output=args.output))


if __name__ == "__main__":
    main()

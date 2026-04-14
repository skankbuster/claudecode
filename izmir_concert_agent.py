#!/usr/bin/env python3
"""
İzmir Cuma & Cumartesi Konser Ajanı — Claude API (web_search)
==============================================================
Playwright'a gerek yok. Claude, web_search aracıyla siteleri tarar.

Kurulum:
    pip install anthropic

Kullanım:
    export ANTHROPIC_API_KEY="sk-ant-..."
    python izmir_concert_agent.py
    python izmir_concert_agent.py --output json
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta

import anthropic

# ---------------------------------------------------------------------------
# Tarih yardımcısı
# ---------------------------------------------------------------------------

def get_upcoming_friday_saturday() -> tuple[date, date]:
    today = date.today()
    days_until_friday = (4 - today.weekday()) % 7
    if days_until_friday == 0 and today.weekday() == 4:
        friday = today
    else:
        if days_until_friday == 0:
            days_until_friday = 7
        friday = today + timedelta(days=days_until_friday)
    return friday, friday + timedelta(days=1)

# ---------------------------------------------------------------------------
# Sistem promptu
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
Sen İzmir'deki konser etkinliklerini bulan bir ajan asistansın.
Görevin: verilen tarihlerde İzmir'deki konser/müzik etkinliklerini bulmak.

KURALLAR:
1. Yalnızca şu 3 siteden ara: bubilet.com, biletix.com, biletinial.com
2. Her site için ayrı arama yap
3. Bulduğun her etkinlik için şunları çıkar:
   - Etkinlik adı
   - Tarih (Cuma veya Cumartesi olduğunu belirt)
   - Saat
   - Mekan
   - Fiyat (bulunamazsa "Belirtilmemiş" yaz)
   - Kaynak site
4. Eğer bir sitede etkinlik bulamazsan bunu belirt
5. Sonunda tüm etkinlikleri düzenli bir liste halinde sun
"""

# ---------------------------------------------------------------------------
# Ana ajan
# ---------------------------------------------------------------------------

def run_agent(output_format: str = "table") -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("HATA: ANTHROPIC_API_KEY ortam değişkeni tanımlı değil.", file=sys.stderr)
        print("  export ANTHROPIC_API_KEY='sk-ant-...'", file=sys.stderr)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)
    friday, saturday = get_upcoming_friday_saturday()

    user_message = f"""\
Lütfen şu tarihlerde İzmir'deki konser etkinliklerini bul:
- Cuma: {friday.strftime('%d %B %Y')} ({friday.strftime('%d.%m.%Y')})
- Cumartesi: {saturday.strftime('%d %B %Y')} ({saturday.strftime('%d.%m.%Y')})

Şu siteleri tek tek ara: bubilet.com, biletix.com, biletinial.com

Her site için "{friday.strftime('%d.%m.%Y')} İzmir konser site:bubilet.com" gibi aramalar yap.
Etkinlikleri şu formatta listele:

| Etkinlik | Tarih | Saat | Mekan | Fiyat | Kaynak |
|----------|-------|------|-------|-------|--------|
| ...      | ...   | ...  | ...   | ...   | ...    |
"""

    print(f"Claude ajanı başlatılıyor...")
    print(f"Tarihler: {friday.strftime('%d.%m.%Y')} (Cuma) — {saturday.strftime('%d.%m.%Y')} (Cumartesi)")
    print("Arama yapılıyor...\n")
    print("-" * 60)

    # web_search aracıyla streaming yanıt
    with client.messages.stream(
        model="claude-opus-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": user_message}],
        tools=[
            {"type": "web_search_20260209", "name": "web_search"},
        ],
    ) as stream:
        full_text = ""
        for event in stream:
            # Thinking bloklarını atla, sadece metin çıktısını göster
            if hasattr(event, "type"):
                if event.type == "content_block_delta":
                    delta = event.delta
                    if hasattr(delta, "type") and delta.type == "text_delta":
                        print(delta.text, end="", flush=True)
                        full_text += delta.text
                    elif hasattr(delta, "type") and delta.type == "input_json_delta":
                        # Arama sorgusu yapılıyor
                        pass
                elif event.type == "content_block_start":
                    cb = event.content_block
                    if hasattr(cb, "type"):
                        if cb.type == "server_tool_use":
                            print(f"\n[Aranıyor: {cb.name}...]", flush=True)

        final = stream.get_final_message()

    print("\n" + "-" * 60)
    print(f"\nKullanılan token: {final.usage.input_tokens} giriş, "
          f"{final.usage.output_tokens} çıkış")

    if output_format == "json":
        # Ham metni JSON'a dönüştürmek için ikinci bir çağrı yap
        print("\n[JSON formatına dönüştürülüyor...]\n")
        json_response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=2048,
            messages=[
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": full_text},
                {
                    "role": "user",
                    "content": (
                        "Yukarıdaki etkinlik listesini düz JSON dizisi olarak ver. "
                        "Her etkinlik için: title, date, time, venue, price, source alanları olsun. "
                        "Sadece JSON döndür, başka hiçbir şey yazma."
                    ),
                },
            ],
        )
        raw = json_response.content[0].text.strip()
        # Kod bloğu varsa temizle
        if raw.startswith("```"):
            raw = "\n".join(raw.split("\n")[1:])
        if raw.endswith("```"):
            raw = "\n".join(raw.split("\n")[:-1])
        try:
            data = json.loads(raw)
            print(json.dumps(data, ensure_ascii=False, indent=2))
        except json.JSONDecodeError:
            print(raw)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="İzmir Cuma-Cumartesi Konser Ajanı (Claude API)"
    )
    parser.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Çıktı formatı (default: table)",
    )
    args = parser.parse_args()
    run_agent(output_format=args.output)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
İzmir Konser Ajanı — Managed Agent Çalıştırıcı
================================================
Her kullanımda bu script'i çalıştırın.
managed_agent_setup.py ile oluşturulmuş .agent_config.json gereklidir.

Kullanım:
    export ANTHROPIC_API_KEY="sk-ant-..."
    python managed_agent_run.py
    python managed_agent_run.py --output json
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import anthropic

CONFIG_FILE = Path(__file__).parent / ".agent_config.json"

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
# Event stream işleyici
# ---------------------------------------------------------------------------

def handle_stream(client: anthropic.Anthropic, session_id: str, user_message: str) -> str:
    """Mesajı gönderir, stream'i okur, tam metni döner."""
    full_text = ""

    # Stream-first: önce aç, sonra mesajı gönder
    with client.beta.sessions.stream(session_id=session_id) as stream:
        client.beta.sessions.events.send(
            session_id=session_id,
            events=[
                {
                    "type": "user.message",
                    "content": [{"type": "text", "text": user_message}],
                }
            ],
        )

        for event in stream:
            etype = event.type

            if etype == "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="", flush=True)
                        full_text += block.text

            elif etype == "agent.thinking":
                # Thinking bloklarını gösterme (sessizce geç)
                pass

            elif etype == "agent.tool_use":
                tool_name = getattr(event, "name", "?")
                tool_input = getattr(event, "input", {})
                query = tool_input.get("query", "") if isinstance(tool_input, dict) else ""
                if query:
                    print(f"\n  🔍 Aranıyor: {query}", flush=True)

            elif etype == "agent.mcp_tool_use":
                pass

            elif etype == "session.status_idle":
                stop = getattr(event, "stop_reason", None)
                stop_type = getattr(stop, "type", "") if stop else ""
                if stop_type != "requires_action":
                    break  # Normal bitiş

            elif etype == "session.status_terminated":
                break

            elif etype == "session.error":
                err = getattr(event, "error", event)
                print(f"\n[HATA] {err}", file=sys.stderr)
                break

    return full_text


# ---------------------------------------------------------------------------
# Ana çalıştırıcı
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="İzmir Konser Ajanı — Managed Agent Çalıştırıcı"
    )
    parser.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Çıktı formatı (default: table)",
    )
    args = parser.parse_args()

    # Config kontrol
    if not CONFIG_FILE.exists():
        print("HATA: .agent_config.json bulunamadı.", file=sys.stderr)
        print("Önce kurulum yapın:", file=sys.stderr)
        print("  python managed_agent_setup.py", file=sys.stderr)
        sys.exit(1)

    config = json.loads(CONFIG_FILE.read_text())
    agent_id = config["agent_id"]
    agent_version = config["agent_version"]
    environment_id = config["environment_id"]

    # API key
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("HATA: ANTHROPIC_API_KEY ortam değişkeni tanımlı değil.", file=sys.stderr)
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)
    friday, saturday = get_upcoming_friday_saturday()

    user_message = f"""\
Şu tarihlerde İzmir'deki konser etkinliklerini bul:
- Cuma: {friday.strftime('%d %B %Y')} ({friday.strftime('%d.%m.%Y')})
- Cumartesi: {saturday.strftime('%d %B %Y')} ({saturday.strftime('%d.%m.%Y')})

Şu 3 sitede arama yap:
1. bubilet.com → "İzmir konser {friday.strftime('%d.%m.%Y')} site:bubilet.com" gibi aramalar yap
2. biletix.com → "İzmir konser {friday.strftime('%d.%m.%Y')} site:biletix.com"
3. biletinial.com → "İzmir konser {friday.strftime('%d.%m.%Y')} site:biletinial.com"

Etkinlikleri Markdown tablo olarak sun: Etkinlik | Tarih | Saat | Mekan | Fiyat | Site
"""

    print("=" * 65)
    print("  İZMİR KONSER ETKİNLİKLERİ — Managed Agent")
    print(f"  Cuma: {friday.strftime('%d.%m.%Y')}  |  Cumartesi: {saturday.strftime('%d.%m.%Y')}")
    print("=" * 65)
    print(f"Agent  : {agent_id}  (v{agent_version})")
    print(f"Env    : {environment_id}")
    print("-" * 65)

    # Session oluştur
    print("Session başlatılıyor...")
    session = client.beta.sessions.create(
        agent={"type": "agent", "id": agent_id, "version": agent_version},
        environment_id=environment_id,
        title=f"İzmir Konser {friday.strftime('%d.%m.%Y')}",
    )
    print(f"Session: {session.id}\n")

    # Stream'i çalıştır
    full_text = handle_stream(client, session.id, user_message)

    print("\n" + "-" * 65)

    # JSON çıktısı isteniyorsa dönüştür
    if args.output == "json" and full_text.strip():
        print("\n[JSON formatına dönüştürülüyor...]\n")
        resp = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=2048,
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Aşağıdaki etkinlik listesini JSON dizisi olarak döndür. "
                        f"Her etkinlik için: title, date, time, venue, price, source alanları olsun. "
                        f"Sadece JSON yaz, başka bir şey ekleme.\n\n{full_text}"
                    ),
                }
            ],
        )
        raw = resp.content[0].text.strip()
        if raw.startswith("```"):
            raw = "\n".join(raw.split("\n")[1:])
        if raw.endswith("```"):
            raw = "\n".join(raw.split("\n")[:-1])
        try:
            print(json.dumps(json.loads(raw), ensure_ascii=False, indent=2))
        except json.JSONDecodeError:
            print(raw)

    # Session'ı arşivle
    try:
        client.beta.sessions.archive(session_id=session.id)
        print(f"\nSession arşivlendi: {session.id}")
    except Exception:
        pass


if __name__ == "__main__":
    main()

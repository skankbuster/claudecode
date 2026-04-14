#!/usr/bin/env python3
"""
İzmir Konser Ajanı — Managed Agent Kurulum (TEK SEFERLIK)
==========================================================
Bu script'i YALNIZCA BİR KEZ çalıştırın.
Oluşturulan agent_id ve environment_id → .agent_config.json dosyasına kaydedilir.
Sonraki çalıştırmalar için managed_agent_run.py kullanın.

Kurulum:
    pip install anthropic

Kullanım:
    export ANTHROPIC_API_KEY="sk-ant-..."
    python managed_agent_setup.py
"""

import json
import os
import sys
from pathlib import Path

import anthropic

CONFIG_FILE = Path(__file__).parent / ".agent_config.json"

SYSTEM_PROMPT = """\
Sen İzmir'deki konser etkinliklerini bulan bir ajan asistansın.
Görevin: kullanıcının belirttiği tarihlerde İzmir'deki konser/müzik etkinliklerini bulmak.

KURALLAR:
1. Yalnızca şu 3 siteden ara: bubilet.com, biletix.com, biletinial.com
2. Her site için ayrı web araması yap
3. Bulduğun her etkinlik için şunları çıkar:
   - Etkinlik adı
   - Tarih (Cuma mı Cumartesi mi belirt)
   - Saat
   - Mekan
   - Fiyat (bulunamazsa "Belirtilmemiş" yaz)
   - Kaynak site
4. Eğer bir sitede etkinlik bulamazsan bunu açıkça belirt
5. Sonunda tüm etkinlikleri Markdown tablo formatında sun
"""


def main() -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("HATA: ANTHROPIC_API_KEY ortam değişkeni tanımlı değil.", file=sys.stderr)
        print("  export ANTHROPIC_API_KEY='sk-ant-...'", file=sys.stderr)
        sys.exit(1)

    # Mevcut config varsa uyar
    if CONFIG_FILE.exists():
        cfg = json.loads(CONFIG_FILE.read_text())
        print(f"Mevcut config bulundu: {CONFIG_FILE}")
        print(f"  agent_id      : {cfg.get('agent_id')}")
        print(f"  environment_id: {cfg.get('environment_id')}")
        answer = input("\nYeniden oluşturmak istiyor musunuz? [e/H] ").strip().lower()
        if answer not in ("e", "evet"):
            print("İptal edildi. managed_agent_run.py ile çalıştırabilirsiniz.")
            return

    client = anthropic.Anthropic(api_key=api_key)

    # 1. Environment oluştur
    print("\n[1/2] Environment oluşturuluyor...")
    environment = client.beta.environments.create(
        name="izmir-concert-env",
        config={
            "type": "cloud",
            "networking": {"type": "unrestricted"},
        },
    )
    print(f"  environment_id: {environment.id}")

    # 2. Agent oluştur
    print("\n[2/2] Agent oluşturuluyor...")
    agent = client.beta.agents.create(
        name="İzmir Konser Ajanı",
        model="claude-opus-4-6",
        description="İzmir'deki cuma ve cumartesi konser etkinliklerini bubilet, biletix ve biletinial sitelerinden çeken ajan.",
        system=SYSTEM_PROMPT,
        tools=[
            {
                "type": "agent_toolset_20260401",
                "default_config": {"enabled": False},
                "configs": [
                    {"name": "web_search", "enabled": True},
                    {"name": "web_fetch",  "enabled": True},
                ],
            }
        ],
    )
    print(f"  agent_id : {agent.id}")
    print(f"  version  : {agent.version}")

    # Config kaydet
    config = {
        "agent_id": agent.id,
        "agent_version": agent.version,
        "environment_id": environment.id,
    }
    CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False))
    print(f"\nConfig kaydedildi → {CONFIG_FILE}")
    print("\nArtık şunu çalıştırabilirsiniz:")
    print("  python managed_agent_run.py")


if __name__ == "__main__":
    main()

# İzmir Cuma & Cumartesi Konser Scraper

bubilet.com, biletix.com ve biletinial.com'dan İzmir'deki cuma ve cumartesi konser etkinliklerini çeker.

## Kurulum

```bash
pip install playwright
playwright install chromium
```

## Kullanım

```bash
# Tablo formatında çalıştır
python izmir_concert_scraper.py

# JSON çıktısı
python izmir_concert_scraper.py --output json

# Tarayıcıyı görünür aç (debug için)
python izmir_concert_scraper.py --headless false
```

## Örnek Çıktı

```
Tarih aralığı: 18.04.2026 (Cuma) – 19.04.2026 (Cumartesi)

======================================================================
  İZMİR KONSER ETKİNLİKLERİ  |  Cuma: 18.04.2026  |  Cumartesi: 19.04.2026
======================================================================

▶ BUBILET.COM  (2 etkinlik)

  Etkinlik Adı                        Tarih        Saat     Mekan                     Fiyat
  ----------------------------------- ------------ -------- ------------------------- ------------
  Sertab Erener Konseri               18.04.2026   21:00    Ahmet Adnan Saygun        150 TL
  ...
```

## Selector Güncelleme

Siteler tasarımlarını değiştirirse `izmir_concert_scraper.py` dosyasındaki
`BUBILET_SELECTORS`, `BILETIX_SELECTORS`, `BILETINIAL_SELECTORS` sözlüklerini güncelleyin.

Siteyi tarayıcıda açıp F12 → Inspector ile doğru CSS selector'ı bulabilirsiniz.

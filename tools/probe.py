"""Geliştirici aracı: bir adresin GitHub sunucusundan nasıl göründüğünü yazdırır.

python tools/probe.py URL [URL ...] [--grep KELİME]
- JSON ise ilk kısmını, HTML ise başlık/metin özetini ve sayfanın JS dosyalarında geçen API yollarını yazar.
- --grep: sayfa metninde KELİME'nin geçtiği yerleri çevresiyle gösterir.
"""
import json
import re
import sys
from urllib.parse import urljoin

sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
from radar.extract import visible_text  # noqa: E402
from radar.fetch import _session  # noqa: E402

args = sys.argv[1:]
grep = None
if "--grep" in args:
    i = args.index("--grep")
    grep = args[i + 1]
    args = args[:i] + args[i + 2:]

for url in args:
    print(f"\n##### {url}")
    try:
        r = _session.get(url, timeout=25)
    except Exception as e:  # noqa: BLE001
        print("HATA:", e)
        continue
    ct = r.headers.get("content-type", "")
    print(f"durum={r.status_code} tür={ct} son_adres={r.url} boyut={len(r.content)}")
    if "json" in ct:
        try:
            data = r.json()
            print(json.dumps(data, ensure_ascii=False, indent=1)[:6000])
            dumped = json.dumps(data, ensure_ascii=False)
            print("JSON içindeki adresler:", sorted(set(re.findall(r"https?://[^\"\\ ]+", dumped)))[:60])
            if grep:
                for m in re.finditer(re.escape(grep), dumped, re.I):
                    print("  ~", dumped[max(0, m.start() - 150): m.end() + 150])
        except ValueError:
            print(r.text[:3000])
        continue
    r.encoding = r.apparent_encoding if (r.encoding or "").lower() == "iso-8859-1" else r.encoding
    html = r.text
    text = visible_text(html)
    print("metin:", text[:1500])
    if grep:
        for m in re.finditer(re.escape(grep), text, re.I):
            print("  ~", text[max(0, m.start() - 200): m.end() + 200])
    apis = set(re.findall(r"""["'`](/?api/[A-Za-z0-9_\-/{}.$?=&]+)""", html))
    for src in re.findall(r"""<script[^>]+src=["']([^"']+)""", html)[:15]:
        try:
            js = _session.get(urljoin(r.url, src), timeout=20).text
            apis |= set(re.findall(r"""["'`](/?api/[A-Za-z0-9_\-/{}.$?=&]+)""", js))
            apis |= set(re.findall(r"""["'`](https://[a-z0-9.\-]+/api/[A-Za-z0-9_\-/{}.$?=&]+)""", js))
        except Exception:  # noqa: BLE001
            pass
    if apis:
        print("API yolları:")
        for a in sorted(apis)[:80]:
            print("   ", a)

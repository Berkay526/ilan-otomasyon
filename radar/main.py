"""İlan Radarı: kaynakları tarar, yeni staj/aday mühendis/yarı zamanlı ilanları bulur,
bildirim gönderir ve docs/index.html panosunu üretir.

Kullanım:
  python -m radar                 # tam çalıştırma
  python -m radar --open          # bitince panoyu tarayıcıda aç
  python -m radar --debug FNSS    # adı 'FNSS' içeren kaynakların ham çıktısını göster (kaydetmez)
  python -m radar --no-notify     # bildirim göndermeden çalıştır
"""
from __future__ import annotations

import argparse
import time
import re
import logging
import sys
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

import yaml

from . import ics, notify, render, store
from .extract import extract_html, extract_page, extract_rss, item_id, norm_url, visible_text
from .fetch import Browser, http_get
from .text import Classifier, find_deadline, fold

log = logging.getLogger("radar")
ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- kaynak listesi
def build_sources(cfg: dict) -> list[dict]:
    srcs = [dict(s) for s in cfg.get("sources", []) if s.get("enabled", True)]
    for s in srcs:
        s.setdefault("kind", "official")
        s.setdefault("mode", "auto")
    news = cfg.get("news", {})
    if news.get("enabled", True):
        days = news.get("max_age_days", 10)
        terms = " OR ".join(news.get("terms", []))
        names = [c["name"] for c in cfg.get("companies", []) if c.get("news", True)]
        n = max(1, news.get("group_size", 4))
        queries = [f"({' OR '.join(chr(34) + x + chr(34) for x in names[i:i + n])}) ({terms})"
                   for i in range(0, len(names), n)]
        queries += news.get("extra_queries", [])
        for i, q in enumerate(queries, 1):
            srcs.append({
                "name": f"Haberler #{i}", "kind": "news", "mode": "rss", "query": q,
                "url": ("https://news.google.com/rss/search?q=" + quote_plus(f"{q} when:{days}d")
                        + "&hl=tr&gl=TR&ceid=TR:tr"),
            })
    return srcs


# ---------------------------------------------------------------- çekme ve ayıklama
def parse(src: dict, body: str) -> list[dict]:
    """Ham sayfa/akış -> aday öğeler."""
    if src["mode"] == "rss":
        return extract_rss(body)
    if src["kind"] == "watch":
        return [extract_page(body, src["url"])]
    return extract_html(body, src["url"])


def _richness(src, body) -> int:
    if src["kind"] == "watch":
        return len(visible_text(body))
    return len(extract_html(body, src["url"])) * 100 + min(len(visible_text(body)), 99)


def _err(e: Exception) -> str:
    first = str(e).strip().splitlines()[0] if str(e).strip() else ""
    return f"{type(e).__name__}: {first}"[:200]


def fetch_http(src: dict, min_links: int, min_text: int, timeout: int):
    """(gövde, yöntem, hata, tarayıcı_gerekli_mi)"""
    try:
        body = http_get(src["url"], timeout)
    except Exception as e:  # noqa: BLE001 - her türlü ağ hatası kaynak hatasıdır
        return None, "http", _err(e), src["mode"] == "auto"
    if src["mode"] == "rss":
        return body, "rss", None, False
    # JS ile dolan sayfalar (SPA) HTTP'de neredeyse boş gelir: o zaman tarayıcıya geç.
    thin = len(visible_text(body)) < min_text or (
        src["kind"] != "watch" and len(extract_html(body, src["url"])) < min_links)
    return body, "http", None, src["mode"] == "auto" and thin


def fetch_all(sources, state, settings, browser: Browser):
    timeout = settings.get("timeout", 25)
    min_links, min_text = settings.get("browser_min_links", 5), settings.get("browser_min_text", 400)
    results: dict[str, tuple] = {}
    # Daha önce tarayıcı gerektirdiği öğrenilen kaynaklar doğrudan tarayıcıya gider.
    need_browser = [s for s in sources if s["mode"] == "browser"
                    or (s["mode"] == "auto" and state["sources"].get(s["name"], {}).get("via") == "browser")]
    nb_names = {s["name"] for s in need_browser}
    rss_srcs = [s for s in sources if s["mode"] == "rss" and s["name"] not in nb_names]
    http_srcs = [s for s in sources if s["name"] not in nb_names and s["mode"] != "rss"]

    # Haber akışları aynı sunucuya gider: sırayla ve arada beklemeyle (429 'çok fazla istek' olmasın).
    for src in rss_srcs:
        for attempt in range(2):
            body, via, err, _ = fetch_http(src, min_links, min_text, timeout)
            if not (err and "429" in err) or attempt:
                break
            time.sleep(8)
        results[src["name"]] = (body, via, err)
        time.sleep(1.5)

    with ThreadPoolExecutor(max_workers=8) as ex:
        for src, res in zip(http_srcs, ex.map(lambda s: fetch_http(s, min_links, min_text, timeout), http_srcs)):
            body, via, err, wants_browser = res
            results[src["name"]] = (body, via, err)  # tarayıcı da başarısız olursa yedek
            if wants_browser:
                need_browser.append(src)

    for src in need_browser:
        try:
            body = browser.render(src["url"])
        except Exception as e:  # noqa: BLE001
            log.warning("Tarayıcı hatası %s: %s", src["name"], _err(e))
            if src["name"] not in results or results[src["name"]][2]:
                results[src["name"]] = (None, "browser", _err(e))
            continue
        prev = results.get(src["name"])
        # Tarayıcı HTTP'den daha azını bulduysa HTTP sonucunu koru.
        if prev and prev[0] and _richness(src, prev[0]) >= _richness(src, body):
            continue
        results[src["name"]] = (body, "browser", None)
        src["_xhr"], src["_final_url"] = list(browser.last_xhr), browser.last_url
    return results


# ---------------------------------------------------------------- otomatik program izleme
def _canon(url: str) -> str:
    """Aynı sayfanın farklı yazımları (Youthall: /en/ ~ /tr/, talent-programs ~ yetenek-programlari)."""
    return norm_url(url).replace("/en/", "/tr/").replace("/talent-programs/", "/yetenek-programlari/")


def auto_watch_sources(sources, results, settings) -> list[dict]:
    """`auto_watch: REGEX` olan toplayıcı kaynaklarda bu desene uyan (sabit program sayfası) bağlantılar,
    ayrı birer 'watch' kaynağına dönüşür: başvuru açılınca / yeni son tarih çıkınca bildirim gelir."""
    watched = {_canon(s["url"]) for s in sources if s["kind"] == "watch"}
    out = []
    for s in sources:
        pat = s.get("auto_watch")
        body = results.get(s["name"], (None,))[0]
        if not pat or not body or s["mode"] == "rss":
            continue
        rx = re.compile(pat)
        lp = re.compile(s["link_pattern"]) if s.get("link_pattern") else None
        for r in extract_html(body, s["url"]):
            n = _canon(r["url"])
            if rx.search(r["url"]) and (not lp or lp.search(r["url"])) and n not in watched:
                watched.add(n)
                out.append({"name": f"Program: {s.get('company') or ''} – {r['title'][:50]}".replace(":  – ", ": "),
                            "kind": "watch", "mode": "auto", "company": s.get("company"), "url": r["url"],
                            "auto": True})
    settings["_watched"] = watched
    return out[: settings.get("auto_watch_max", 30)]


# ---------------------------------------------------------------- süzme
def _title_score(clf: Classifier, t: str):
    n = len(t)
    return (bool(clf.tags(t)), clf.is_jobby(t), 8 <= n <= 120, -abs(n - 50))


def _group_by_url(raw: list[dict], src_url: str, clf: Classifier) -> list[dict]:
    """Aynı ilana giden birden çok bağlantıyı (başlık + 'Detaylı Bilgi' + kart) tek öğede birleştirir."""
    groups: dict[str, list[dict]] = {}
    out = []
    for r in raw:
        n = norm_url(r["url"])
        if n == src_url:
            out.append(dict(r, _unique=False))   # bağlantısız kart: başlığıyla ayrışır
        else:
            groups.setdefault(n, []).append(r)
    for rs in groups.values():
        best = max(rs, key=lambda r: _title_score(clf, r["title"]))
        ctx = max((r["context"] for r in rs), key=len)
        out.append(dict(best, context=ctx, _unique=True))
    return out


def to_records(src: dict, raw: list[dict], clf: Classifier, settings: dict) -> list[dict]:
    year = datetime.now().year
    src_url = norm_url(src["url"])
    news_cut = datetime.now(timezone.utc) - timedelta(days=settings.get("news_max_age_days", 10))

    if src["kind"] == "watch":
        r = raw[0]
        title = src.get("title") or r["title"].split(" | ")[0].strip()
        page = r["context"]
        return [{
            "id": item_id("watch|" + src["url"], "", unique_url=True), "title": title, "url": src["url"],
            "source": src["name"], "kind": "watch", "company": src.get("company"),
            "tags": src.get("tags") or clf.tags(f"{title} {page[:600]}") or ["aday"], "student": True,
            "field": clf.is_field(title), "status": "closed" if clf.is_closed(page) else "open",
            "deadline": find_deadline(page, year), "published": None, "publisher": None,
            "sector": clf.sectors.get(src.get("company")) or src.get("sector"),
        }]

    pattern = re.compile(src["link_pattern"]) if src.get("link_pattern") else None
    locs = [fold(x) for x in src.get("locations", [])]
    out = []
    for r in _group_by_url(raw, src_url, clf):
        title, ctx = r["title"], r["context"]
        text = f"{title} {ctx}"
        if pattern and not pattern.search(r["url"]):
            continue
        if _canon(r["url"]) in settings.get("_watched", ()):
            continue  # bu sayfa ayrıca 'program' olarak izleniyor
        if clf.is_excluded(text):
            continue
        if src["kind"] == "news":
            tags = clf.tags(title)
            if not tags:
                continue
            pub = store.parse_iso(r.get("published"))
            if pub and pub < news_cut:
                continue
            company = clf.company_of(title)
        else:
            # Etiketi başlık belirler; kart metni yalnızca başlık zaten ilana benziyorsa etiket ekler.
            t_tags = clf.tags(title)
            if not (t_tags or clf.is_jobby(title)):
                continue  # menü / sosyal medya / duyuru bağlantısı
            tags = sorted(set(t_tags) | set(clf.tags(ctx)), key=list(clf.student).index)
            known = (src.get("company") if pattern else None) or clf.company_of(text)
            if src["kind"] == "aggregator":
                if not known and not src.get("keep_unknown_companies"):
                    continue
                if not known and locs and not any(l in fold(text) for l in locs):
                    continue
                company = known or r.get("publisher") or src.get("company")
            else:
                company = src.get("company") or known
        out.append({
            "id": item_id(r["url"], title, unique_url=r.get("_unique", True) and norm_url(r["url"]) != src_url),
            "title": title, "url": r["url"], "source": src["name"], "kind": src["kind"],
            "company": company, "tags": tags, "student": bool(tags), "field": clf.is_field(text),
            "status": "closed" if clf.is_closed(ctx[:300]) else "open",
            "deadline": find_deadline(ctx, year), "published": r.get("published"),
            "publisher": r.get("publisher"),
            "sector": clf.sectors.get(company) or src.get("sector"),
        })
    uniq = {}
    for rec in out:
        uniq.setdefault(rec["id"], rec)
    return list(uniq.values())


# ---------------------------------------------------------------- durum güncelleme
UPDATABLE = ("title", "url", "company", "tags", "student", "field", "status", "deadline", "publisher", "sector")


def merge(state: dict, src: dict, records, via, err, fail_alert: int, n_raw: int = 0):
    now = store.now_iso()
    name = src["name"]
    ss = state["sources"].setdefault(name, {"fails": 0, "seeded": False})
    ss.update(url=src["url"], kind=src["kind"], last_run=now)
    new, reopened, health = [], [], []

    # Sayfa neredeyse boş geldiyse (önceden ilan vardı) yapı bozulmuş olabilir: ilanları kapatma.
    suspicious = (not err and not records and n_raw < 5 and ss.get("count", 0) >= 3
                  and src["kind"] not in ("news", "watch"))
    if err or suspicious:
        ss["fails"] = ss.get("fails", 0) + 1
        ss["last_error"] = err or "0 ilan bulundu (önceden vardı) - sayfa yapısı değişmiş olabilir"
        if ss["fails"] == fail_alert:
            health.append((name, ss["last_error"]))
        return new, reopened, health

    found = set()
    items = state["items"]
    for rec in records:
        found.add(rec["id"])
        old = items.get(rec["id"])
        if old is None:
            rec.update(first_seen=now, last_seen=now, active=True)
            items[rec["id"]] = rec
            if ss.get("seeded") and rec["student"] and rec["status"] == "open":
                new.append(rec)
        else:
            was_closed = old.get("status") == "closed"
            # Yeni ve ileri tarihli bir son başvuru tarihi = büyük olasılıkla yeni başvuru dönemi.
            new_deadline = (rec.get("deadline") and rec["deadline"] != old.get("deadline")
                            and rec["deadline"] >= now[:10])
            for k in UPDATABLE:
                if rec.get(k) is not None:
                    old[k] = rec[k]
            old.update(last_seen=now, active=True, source=name)
            if rec["student"] and rec["status"] == "open" and (was_closed or new_deadline):
                reopened.append(old)
    if src["kind"] != "news":
        for it in items.values():
            if it["source"] == name and it["id"] not in found:
                it["active"] = False
    ss.update(seeded=True, fails=0, last_ok=now, last_error=None, count=len(records), via=via)
    return new, reopened, health


# ---------------------------------------------------------------- son tarih zenginleştirme
def enrich_deadlines(state: dict, settings: dict) -> int:
    """Listede son başvuru tarihi görünmeyen öğrenci ilanlarının detay sayfasına bir kez girip
    tarihi oradan okur (takvim için). Her ilan en fazla haftada bir kontrol edilir."""
    now = datetime.now(timezone.utc)
    week = timedelta(days=7)
    cands = [it for it in state["items"].values()
             if it.get("student") and it.get("active") and not it.get("deadline")
             and it.get("kind") in ("official", "aggregator") and it["url"].startswith("http")
             and not (store.parse_iso(it.get("detail_checked")) and now - store.parse_iso(it["detail_checked"]) < week)]
    cands = cands[: settings.get("detail_max", 25)]
    if not cands:
        return 0
    timeout = settings.get("timeout", 25)
    browser, found = Browser(timeout), 0
    try:
        for it in cands:
            it["detail_checked"] = store.now_iso()
            try:
                text = visible_text(http_get(it["url"], timeout))
                if len(text) < settings.get("browser_min_text", 400) or "selectedJob=" in it["url"]:
                    text = visible_text(browser.render(it["url"]))  # JS ile dolan detay sayfası
            except Exception as e:  # noqa: BLE001
                log.info("Detay okunamadı %s: %s", it["url"][:80], _err(e))
                continue
            dl = find_deadline(text)
            if dl:
                it["deadline"] = dl
                found += 1
    finally:
        browser.close()
    return found


# ---------------------------------------------------------------- giriş noktası
def main(argv=None):
    ap = argparse.ArgumentParser(prog="radar", description="Staj / aday mühendis ilan radarı")
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--state", default=str(ROOT / "data" / "state.json"))
    ap.add_argument("--out", default=str(ROOT / "docs" / "index.html"))
    ap.add_argument("--debug", metavar="AD", help="adında AD geçen kaynakları ayrıntılı göster, kaydetme")
    ap.add_argument("--dump", action="store_true", help="--debug ile: sayfa metnini ve tüm bağlantıları da yaz")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--open", action="store_true", help="bitince panoyu tarayıcıda aç")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    settings = dict(cfg.get("settings", {}))
    settings["news_max_age_days"] = cfg.get("news", {}).get("max_age_days", 10)
    clf = Classifier.from_config(cfg)
    state = store.load(Path(args.state))
    sources = build_sources(cfg)
    if args.debug:
        sources = [dict(s, _debug=True) for s in sources if args.debug.lower() in s["name"].lower()]
        if not sources:
            sys.exit(f"'{args.debug}' adlı kaynak yok")

    browser = Browser(settings.get("timeout", 25))
    browser.debug = bool(args.debug and args.dump)
    try:
        results = fetch_all(sources, state, settings, browser)
        # Toplayıcı sayfalarda görülen program sayfalarını da otomatik izle (açılınca bildirim için).
        auto = auto_watch_sources(sources, results, settings)
        if auto:
            results.update(fetch_all(auto, state, settings, browser))
            sources += auto
    finally:
        browser.close()

    def process(s):
        body, via, err = results[s["name"]]
        raw = []
        if not err:
            try:
                raw = parse(s, body)
            except Exception as e:  # noqa: BLE001
                err = "Ayrıştırma hatası: " + _err(e)
        return raw, via, err

    if args.debug:
        for s in sources:
            raw, via, err = process(s)
            recs = to_records(s, raw, clf, settings) if raw else []
            print(f"\n=== {s['name']} [{via}] {s['url']}\n    ham bağlantı: {len(raw)}  süzülmüş: {len(recs)}"
                  + (f"\n    HATA: {err}" if err else ""))
            for r in recs:
                print(f"  {'*' if r['student'] else ' '} {r['title'][:90]}  {r['tags']} {r['status']}"
                      f" {r['deadline'] or ''}\n      {r['url']}")
            if args.dump and results[s["name"]][0]:
                body = results[s["name"]][0]
                print(f"--- son adres: {s.get('_final_url')}\n--- JSON istekleri:")
                for x in s.get("_xhr", [])[:40]:
                    print("    " + x[:2200])
                print("--- metin:\n" + visible_text(body)[:2500])
                print("--- bağlantılar:")
                for r in (extract_html(body, s["url"]) if s["mode"] != "rss" else [])[:120]:
                    print(f"    {r['title'][:70]!r} -> {r['url'][:140]}")
        return

    all_new, all_reopen, all_health = [], [], []
    for s in sources:
        raw, via, err = process(s)
        recs = to_records(s, raw, clf, settings) if raw else []
        n, r, h = merge(state, s, recs, via, err, settings.get("fail_alert_after", 3), len(raw))
        all_new += n
        all_reopen += r
        all_health += h
        log.info("%-32s %-7s %3d ilan%s", s["name"][:32], via, len(recs), f"  HATA: {err}" if err else "")

    # Haberler birden çok sorguda aynı başlıkla gelebilir: bildirimi başlığa göre tekilleştir.
    seen_titles, uniq_new = set(), []
    for it in all_new:
        k = (it["title"].lower(), it.get("company"))
        if k not in seen_titles:
            seen_titles.add(k)
            uniq_new.append(it)

    # Artık yapılandırmada olmayan kaynakları sağlık tablosundan çıkar.
    names = {s["name"] for s in sources}
    for gone in [n for n in state["sources"] if n not in names]:
        del state["sources"][gone]
    for iid in [i for i, it in state["items"].items() if it["source"] not in names and it["kind"] != "news"]:
        del state["items"][iid]

    applied = [fold(x) for x in cfg.get("applied") or []]
    for it in state["items"].values():
        it["applied"] = any(a in fold(it["title"]) for a in applied)
    n_dl = enrich_deadlines(state, settings)
    if n_dl:
        log.info("Detay sayfalarından %d son başvuru tarihi bulundu", n_dl)
    removed = store.prune(state, settings.get("stale_days", 45), cfg.get("news", {}).get("keep_days", 21))
    state["last_run"] = store.now_iso()
    store.save(state, Path(args.state))
    render.write(state, Path(args.out))
    n_cal = ics.write(state, Path(args.out).with_name("takvim.ics"))
    log.info("Takvim: %d son başvuru tarihi", n_cal)
    log.info("Bitti: %d yeni, %d yeniden açılan, %d silinen. Pano: %s",
             len(uniq_new), len(all_reopen), removed, args.out)

    if not args.no_notify:
        notify.send(uniq_new, all_reopen, all_health)
    if args.open:
        webbrowser.open(Path(args.out).resolve().as_uri())


if __name__ == "__main__":
    main()

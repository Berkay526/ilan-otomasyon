"""Bildirimler: Telegram ve/veya ntfy.sh. İkisi de isteğe bağlı, ortam değişkenleriyle açılır.

TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID  -> Telegram mesajı
NTFY_TOPIC (ör. ilan-radar-x7k2q9)      -> ntfy.sh anlık bildirimi
DASHBOARD_URL                           -> mesajdaki "Panoyu aç" bağlantısı
"""
from __future__ import annotations

import html
import logging
import os

import requests

log = logging.getLogger("radar")

TAG_LABEL = {"staj": "Staj", "aday": "Aday Müh./Program", "yari_zamanli": "Yarı zamanlı",
             "yeni_mezun": "Yeni mezun"}
MAX_LINES = 15


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return ""
    y, m, d = iso[:10].split("-")
    return f"{d}.{m}.{y}"


def _line(it: dict, rich: bool) -> str:
    tags = ", ".join(TAG_LABEL.get(t, t) for t in it.get("tags", []))
    extra = " · ".join(x for x in (tags, ("son: " + _fmt_date(it["deadline"])) if it.get("deadline") else "") if x)
    star = "⭐ " if it.get("field") else ""
    comp = it.get("company") or it.get("publisher") or it.get("source")
    if rich:
        return (f"• {star}<b>{html.escape(comp)}</b> — <a href=\"{html.escape(it['url'])}\">"
                f"{html.escape(it['title'])}</a>" + (f"\n   <i>{html.escape(extra)}</i>" if extra else ""))
    return f"• {star}[{comp}] {it['title']}" + (f" ({extra})" if extra else "")


def build(new: list[dict], reopened: list[dict], health: list[tuple[str, str]], rich: bool):
    parts = []
    if new:
        parts.append(("🎯 <b>%d yeni ilan</b>" if rich else "%d yeni ilan") % len(new))
        parts += [_line(i, rich) for i in new[:MAX_LINES]]
        if len(new) > MAX_LINES:
            parts.append(f"… ve {len(new) - MAX_LINES} tane daha")
    if reopened:
        parts.append(("🔓 <b>Başvurusu açılan / tarihi güncellenen</b>" if rich
                      else "Başvurusu açılan / tarihi güncellenen"))
        parts += [_line(i, rich) for i in reopened[:MAX_LINES]]
    if health:
        parts.append("⚠️ Okunamayan kaynak: " + "; ".join(
            f"{html.escape(n) if rich else n} ({html.escape(e[:80]) if rich else e[:80]})" for n, e in health))
    return "\n".join(parts)


def send(new: list[dict], reopened: list[dict], health: list[tuple[str, str]]) -> None:
    if not (new or reopened or health):
        return
    # Önemli olanlar önce: alanla ilgili (⭐) ve son tarihi olanlar.
    key = lambda i: (not i.get("field"), i.get("deadline") or "9999")
    new, reopened = sorted(new, key=key), sorted(reopened, key=key)
    url = os.getenv("DASHBOARD_URL", "").strip()

    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if tok and chat:
        text = build(new, reopened, health, rich=True)
        if url:
            text += f"\n\n<a href=\"{html.escape(url)}\">📋 Panoyu aç</a>"
        try:
            r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", timeout=20, json={
                "chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                "disable_web_page_preview": True})
            r.raise_for_status()
            log.info("Telegram bildirimi gönderildi")
        except requests.RequestException as e:
            log.warning("Telegram bildirimi başarısız: %s", e)

    topic = os.getenv("NTFY_TOPIC")
    if topic:
        n = len(new) + len(reopened)
        payload = {"topic": topic, "title": f"{n} yeni staj/ilan" if n else "Kaynak uyarısı",
                   "message": build(new, reopened, health, rich=False)[:3500], "tags": ["briefcase"],
                   "priority": 4 if any(i.get("field") for i in new) else 3}
        if url:
            payload["click"] = url
        try:
            r = requests.post("https://ntfy.sh/", timeout=20, json=payload)
            r.raise_for_status()
            log.info("ntfy bildirimi gönderildi")
        except requests.RequestException as e:
            log.warning("ntfy bildirimi başarısız: %s", e)

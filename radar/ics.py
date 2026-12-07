"""docs/takvim.ics: son başvuru tarihleri için abone olunabilir takvim (Google/Apple/Outlook)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TAG = {"staj": "Staj", "aday": "Aday Müh./Program", "yari_zamanli": "Yarı zamanlı", "yeni_mezun": "Yeni mezun"}
REMIND_DAYS = 3


def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545: satırlar 75 baytı geçmez, devamı boşlukla başlar."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def _event(uid: str, day: date, summary: str, desc: str, url: str, stamp: str, alarm: bool) -> list[str]:
    ev = ["BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}",
          f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
          f"SUMMARY:{_esc(summary)}", f"DESCRIPTION:{_esc(desc)}", f"URL:{url}", "TRANSP:TRANSPARENT"]
    if alarm:  # Google abone takvimlerde yok sayar; Apple/Outlook gösterir (önceki gün 09:00)
        ev += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(summary)}",
               "TRIGGER:-PT15H", "END:VALARM"]
    return ev + ["END:VEVENT"]


def write(state: dict, out: Path) -> int:
    today = date.today()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ilan-radar//TR", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:İlan Radarı – Son Başvurular", "X-WR-TIMEZONE:Europe/Istanbul",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    n = 0
    for it in sorted(state["items"].values(), key=lambda i: i.get("deadline") or ""):
        dl = it.get("deadline")
        if not dl or not it.get("student") or it.get("status") == "closed" or it.get("applied"):
            continue
        if it.get("kind") != "news" and not it.get("active"):
            continue
        d = date.fromisoformat(dl)
        if d < today - timedelta(days=7):
            continue
        who = it.get("company") or it.get("publisher") or ""
        name = f"{who} – {it['title']}" if who else it["title"]
        tags = ", ".join(TAG.get(t, t) for t in it.get("tags", []))
        desc = f"{tags}\n{it['url']}\nKaynak: {it.get('source', '')}"
        star = "★ " if it.get("field") else ""
        lines += _event(f"{it['id']}@ilan-radar", d, f"⏳ {star}Son başvuru: {name}", desc, it["url"], stamp, True)
        r = d - timedelta(days=REMIND_DAYS)
        if r >= today:
            lines += _event(f"{it['id']}-r@ilan-radar", r, f"⏰ {REMIND_DAYS} gün kaldı: {name}", desc,
                            it["url"], stamp, False)
        n += 1
    lines.append("END:VCALENDAR")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\r\n".join(_fold(x) for x in lines) + "\r\n", encoding="utf-8", newline="")
    return n

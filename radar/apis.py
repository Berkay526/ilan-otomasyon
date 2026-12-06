"""Herkese açık JSON API'si olan siteler için doğrudan okuyucular (HTML'den çok daha sağlam).

Her fonksiyon (src, timeout) alır ve ham öğe listesi döndürür: {title, url, context, published}.
"""
from __future__ import annotations

import logging
import re

from bs4 import BeautifulSoup

from .fetch import _session

log = logging.getLogger("radar")


def _txt(html: str | None, n: int = 500) -> str:
    if not html:
        return ""
    return re.sub(r"\s+", " ", BeautifulSoup(html, "lxml").get_text(" ")).strip()[:n]


def _first(d: dict, *keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, dict):
            v = v.get("name") or v.get("title") or v.get("companyName")
        if v:
            return v
    return None


def savunmakariyer(src: dict, timeout: int) -> list[dict]:
    """savunmakariyer.com ilan listesi (sitenin kendi kullandığı herkese açık uç nokta)."""
    url = "https://savunmakariyer.com/api/career-core/public/jobs"
    out, page, size = [], 1, 100
    while page <= 20:
        body = {"page": page, "size": size, "sortBy": "updatedAt", "sortDirection": "DESC",
                "companyId": None, "jobLocation": None, "jobTitle": None, "jobType": None, "isBgbg": False}
        r = _session.post(url, json=body, timeout=timeout,
                          headers={"Origin": "https://www.savunmakariyer.com",
                                   "Referer": "https://www.savunmakariyer.com/ilanlar"})
        r.raise_for_status()
        data = (r.json() or {}).get("data") or {}
        content = data.get("content") or []
        if page == 1 and content and src.get("_debug"):
            print("    API alanları:", sorted(content[0].keys()))
        for j in content:
            jid = j.get("id")
            title = (j.get("jobTitle") or "").strip()
            if not (jid and title):
                continue
            company = _first(j, "companyName", "company", "corporateName", "companyTitle")
            loc = _first(j, "jobLocation", "city", "location", "cityName")
            if isinstance(loc, list):
                loc = ", ".join(str(x.get("name", x)) if isinstance(x, dict) else str(x) for x in loc)
            jtype = _first(j, "jobType", "workType", "employmentType")
            deadline = _first(j, "applicationDeadline", "deadline", "endDate", "lastApplicationDate",
                              "applicationEndDate", "expireDate")
            dl_txt = ""
            if isinstance(deadline, str) and re.match(r"\d{4}-\d{2}-\d{2}", deadline):
                y, m, d = deadline[:10].split("-")
                dl_txt = f"Son başvuru: {d}.{m}.{y}"
            ctx = " · ".join(str(x) for x in (title, company, loc, jtype, dl_txt) if x)
            ctx += " " + _txt(j.get("jobDescription"), 400)
            out.append({"title": title, "url": f"https://www.savunmakariyer.com/ilanlar?selectedJob={jid}",
                        "context": ctx, "published": j.get("createdAt"), "publisher": company})
        total_pages = data.get("totalPages")
        if not content or len(content) < size or (total_pages and page >= total_pages):
            break
        page += 1
    return out


FETCHERS = {"savunmakariyer": savunmakariyer}

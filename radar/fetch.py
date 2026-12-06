"""Sayfa indirme: önce hızlı HTTP, gerekirse gerçek tarayıcı (Playwright/Chromium)."""
from __future__ import annotations

import logging

import requests

log = logging.getLogger("radar")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7"}

_session = requests.Session()
_session.headers.update(HEADERS)


def http_get(url: str, timeout: int = 25) -> str:
    r = _session.get(url, timeout=timeout)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r.text


class Browser:
    """Tek Chromium örneği açılır ve tüm JS sayfaları için paylaşılır (yavaş başlatma bir kez)."""

    def __init__(self, timeout: int = 25):
        self.timeout_ms = timeout * 1000
        self._pw = self._browser = None
        self.available = True
        self.last_xhr: list[str] = []  # --debug için: sayfanın çağırdığı JSON API adresleri
        self.last_url = None
        self.debug = False

    def _start(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.available = False
            raise RuntimeError("Playwright kurulu değil (pip install playwright && "
                               "python -m playwright install chromium)")
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)

    def render(self, url: str) -> str:
        if self._browser is None:
            self._start()
        ctx = self._browser.new_context(user_agent=UA, locale="tr-TR",
                                        extra_http_headers={"Accept-Language": HEADERS["Accept-Language"]})
        # Görsel/yazı tipi/medya indirme: hız için engelle.
        ctx.route("**/*", lambda route: route.abort()
                  if route.request.resource_type in ("image", "font", "media") else route.continue_())
        page = ctx.new_page()
        self.last_xhr = []
        json_resps = []

        def on_resp(r):
            if r.request.resource_type in ("xhr", "fetch") and "json" in (r.headers.get("content-type") or ""):
                json_resps.append(r)
        page.on("response", on_resp)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            # Tembel yüklenen listeler için birkaç kez aşağı kaydır.
            for _ in range(3):
                page.mouse.wheel(0, 4000)
                page.wait_for_timeout(600)
            self.last_url = page.url
            html = page.content()
            if self.debug:
                for r in json_resps:
                    line = f"{r.status} {r.request.method} {r.url}"
                    if r.request.post_data:
                        line += f"\n        GÖVDE: {r.request.post_data[:400]}"
                    if any(k in r.url.lower() for k in ("job", "ilan", "position", "posting", "career")):
                        try:
                            line += f"\n        YANIT: {r.text()[:1500]}"
                        except Exception:  # noqa: BLE001
                            pass
                    self.last_xhr.append(line)
            return html
        finally:
            ctx.close()

    def close(self):
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

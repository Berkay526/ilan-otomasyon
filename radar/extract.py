"""HTML ve RSS'ten aday ilan öğelerini çıkarır. Siteye özel ayrıştırıcı yok:
bağlantılar ve kartlar genel kurallarla toplanır, sonra anahtar kelimelerle süzülür."""
from __future__ import annotations

import email.utils
import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .text import fold

# Tek başına bir şey söylemeyen bağlantı metinleri: başlığı kartın içinden alırız.
GENERIC_LINK = {
    "detayli bilgi", "detay", "detaylar", "basvur", "hemen basvur", "basvuru yap", "incele",
    "devamini oku", "devami", "read more", "apply", "apply now", "tumunu gor", "daha fazla",
    "goruntule", "ilani gor", "ilana git", "view", "details", "more", ">", "»",
}
NAV_TEXT = {
    "kariyer", "hakkimizda", "iletisim", "kvkk", "anasayfa", "ana sayfa", "home", "giris",
    "giris yap", "kayit ol", "uye ol", "english", "turkce", "en", "tr", "sss", "login",
    "cerez politikasi", "gizlilik politikasi", "aydinlatma metni", "basin", "haberler",
    "ilanlar", "is ilanlari", "tum ilanlar", "acik pozisyonlar", "kariyer firsatlari", "tum ilanlari gor",
}
TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|refsrc$|trk)")
CARD_TAGS = ("li", "article", "tr", "div", "section")


def norm_url(url: str) -> str:
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)]
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urlencode(q), ""))


def item_id(url: str, title: str, unique_url: bool) -> str:
    """Kendine ait bağlantısı olan öğe URL'siyle tanımlanır; bağlantı paylaşılıyorsa
    (JS kartı, ortak 'Başvur' sayfası) URL + başlıkla."""
    key = norm_url(url) if unique_url else f"{norm_url(url)}|{fold(title)}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


_HEADINGS = ["h1", "h2", "h3", "h4", "h5"]


def _card_of(el, max_len=700):
    """Elemanı içeren en küçük 'kart' kapsayıcısı: kendisinden belirgin şekilde fazla metin
    (ya da bir başlık) içeren ilk li/article/div... Komşu ilanları yutmamak için küçük olanı seçer."""
    node, base = el, len(_clean(el.get_text(" ")))
    for _ in range(6):
        node = node.parent
        if node is None or node.name in ("body", "html", "[document]"):
            return None
        n = len(_clean(node.get_text(" ")))
        if n > max_len:
            return None
        if node.name in CARD_TAGS and (n >= base + 25 or node.find(_HEADINGS)):
            return node
    return None


def _heading_in(card):
    if card is None:
        return None
    for tag in ("h1", "h2", "h3", "h4", "h5", "strong", "b"):
        h = card.find(tag)
        if h:
            t = _clean(h.get_text(" "))
            if 6 <= len(t) <= 160:
                return t
    return None


def extract_html(html: str, base_url: str) -> list[dict]:
    """Sayfadaki tüm aday öğeler: {title, url, context}. Süzme işi sonra yapılır."""
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
        t.decompose()

    out, seen = [], set()

    def add(title, url, context):
        title = _clean(title)
        if not (6 <= len(title) <= 180):
            return
        if fold(title) in NAV_TEXT:
            return
        key = (norm_url(url), fold(title))
        if key in seen:
            return
        seen.add(key)
        out.append({"title": title, "url": url, "context": _clean(context)[:600]})

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = urljoin(base_url, href)
        if not url.startswith("http"):
            continue
        text = _clean(a.get_text(" ")) or a.get("title") or a.get("aria-label") or ""
        card = _card_of(a)
        inner = _heading_in(a)  # bağlantı bütün kartı sarıyorsa kartın başlığını kullan
        if inner and len(inner) < len(text):
            text = inner
        elif len(text) > 120:
            text = text[:117].rsplit(" ", 1)[0] + "…"
        if fold(text) in GENERIC_LINK or len(text) < 6:
            text = _heading_in(card) or text
        context = card.get_text(" ") if card is not None else a.get_text(" ")
        add(text, url, context)

    # Bağlantısız kartlar (tıklaması JS ile çalışan SPA listeleri) için başlıkları da al.
    for h in soup.find_all(["h2", "h3", "h4", "h5"]):
        if h.find_parent("a") or h.find("a"):
            continue
        card = _card_of(h)
        if card is not None and card.find("a", href=True):
            continue  # zaten bağlantı üzerinden yakalandı
        context = card.get_text(" ") if card is not None else h.get_text(" ")
        add(h.get_text(" "), base_url, context)

    return out


def visible_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    return _clean(soup.get_text(" "))


def extract_page(html: str, url: str) -> dict:
    """'İzlenen sayfa' kaynakları için sayfanın tamamını tek öğe olarak döndürür
    (ör. bir yetenek programının sabit sayfası: başvuru açıldı mı, son tarih değişti mi)."""
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        t.decompose()
    h1 = soup.find("h1")
    title = _clean(h1.get_text(" ")) if h1 else _clean(soup.title.get_text(" ") if soup.title else "")
    return {"title": title or url, "url": url, "context": _clean(soup.get_text(" "))[:30000]}


def extract_rss(xml_text: str) -> list[dict]:
    """RSS 2.0 (Google Haberler dahil) -> {title, url, context, published, publisher}."""
    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        title = _clean(it.findtext("title"))
        link = _clean(it.findtext("link"))
        src = _clean(it.findtext("source"))
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        pub = it.findtext("pubDate")
        published = None
        if pub:
            try:
                published = email.utils.parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError):
                pass
        desc = BeautifulSoup(it.findtext("description") or "", "lxml").get_text(" ")
        if title and link:
            out.append({"title": title, "url": link, "context": _clean(f"{title} {desc}")[:600],
                        "published": published, "publisher": src})
    return out

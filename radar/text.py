"""Metin normalleştirme ve anahtar kelime sınıflandırma."""
from __future__ import annotations

import re
from datetime import date
from dataclasses import dataclass, field

_FOLD = str.maketrans({
    "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
    "â": "a", "î": "i", "û": "u", "’": "'", " ": " ",
})


def fold(s: str) -> str:
    """Türkçe-duyarlı küçük harf + ASCII'ye katlama: 'İŞ İLANI' -> 'is ilani'."""
    s = (s or "").replace("I", "ı").replace("İ", "i").lower()
    s = s.translate(_FOLD)
    return re.sub(r"\s+", " ", s).strip()


def compile_kw(kw: str) -> re.Pattern:
    """'re:' ile başlayan anahtar kelime ham regex'tir. Diğerleri: kelime başından eşleşir,
    3 harf ve altındakiler tam kelime olarak eşleşir (ör. 'rf', 'pcb')."""
    if kw.startswith("re:"):
        return re.compile(kw[3:])
    k = re.escape(fold(kw))
    return re.compile(r"\b" + k + (r"\b" if len(kw) <= 3 else ""))


def compile_list(words) -> list[re.Pattern]:
    return [compile_kw(w) for w in (words or [])]


def any_match(pats, text: str) -> bool:
    return any(p.search(text) for p in pats)


@dataclass
class Classifier:
    student: dict[str, list[re.Pattern]]
    field_kw: list[re.Pattern]
    exclude: list[re.Pattern]
    jobby: list[re.Pattern]
    closed: list[re.Pattern]
    companies: list[tuple[str, list[re.Pattern]]] = field(default_factory=list)
    sectors: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_config(cls, cfg: dict) -> "Classifier":
        kw = cfg.get("keywords", {})
        return cls(
            student={tag: compile_list(ws) for tag, ws in kw.get("student", {}).items()},
            field_kw=compile_list(kw.get("field")),
            exclude=compile_list(kw.get("exclude")),
            jobby=compile_list(kw.get("jobby")),
            closed=compile_list(kw.get("closed")),
            companies=[(c["name"], compile_list([c["name"], *c.get("aliases", [])]))
                       for c in cfg.get("companies", [])],
            sectors={c["name"]: c.get("sector") for c in cfg.get("companies", []) if c.get("sector")},
        )

    def tags(self, text: str) -> list[str]:
        t = fold(text)
        return [tag for tag, pats in self.student.items() if any_match(pats, t)]

    def is_field(self, text: str) -> bool:
        return any_match(self.field_kw, fold(text))

    def is_excluded(self, text: str) -> bool:
        return any_match(self.exclude, fold(text))

    def is_jobby(self, text: str) -> bool:
        return any_match(self.jobby, fold(text))

    def is_closed(self, text: str) -> bool:
        return any_match(self.closed, fold(text))

    def company_of(self, text: str) -> str | None:
        t = fold(text)
        for name, pats in self.companies:
            if any_match(pats, t):
                return name
        return None


_MONTHS = {
    "ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6,
    "temmuz": 7, "agustos": 8, "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12,
}
_DL_ANCHOR = re.compile(r"(son basvuru|son gun|bitis tarihi|deadline|kapanis)")
_NUM_DATE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2})\b")
_TXT_DATE = re.compile(r"\b(\d{1,2}) (" + "|".join(_MONTHS) + r")(?: (20\d{2}))?\b")
# "14 Aralık'ta sona erecek", "26 Kasım'a kadar", "31.03.2026 tarihine kadar"
_BEFORE_END = re.compile(r"\b(\d{1,2})(?:[./-](\d{1,2})[./-](20\d{2})| (" + "|".join(_MONTHS)
                         + r")(?: (20\d{2}))?)[' ]?\w{0,8} (?:tarihine kadar|kadar|sona er|son gun)")


def _iso(day: int, mon: int, yr: int | None, today: date) -> str | None:
    if not (1 <= day <= 31 and 1 <= mon <= 12):
        return None
    if yr is None:  # yıl yazmıyorsa: geçmiş aylar gelecek yıla aittir (Aralık'ta "15 Ocak" = gelecek yıl)
        yr = today.year + (1 if mon < today.month - 1 else 0)
    try:
        return date(yr, mon, day).isoformat()
    except ValueError:
        return None


def find_deadline(text: str, default_year: int | None = None) -> str | None:
    """'Son başvuru: 14.10.2026', 'son gün 26 Kasım', '14 Aralık'ta sona erecek' -> ISO tarih."""
    t = fold(text)
    today = date.today()
    m = _DL_ANCHOR.search(t)
    if m:
        window = t[m.end(): m.end() + 60]
        d = _NUM_DATE.search(window)
        if d:
            return _iso(int(d.group(1)), int(d.group(2)), int(d.group(3)), today)
        d = _TXT_DATE.search(window)
        if d:
            return _iso(int(d.group(1)), _MONTHS[d.group(2)], int(d.group(3)) if d.group(3) else None, today)
    d = _BEFORE_END.search(t)
    if d:
        if d.group(2):
            return _iso(int(d.group(1)), int(d.group(2)), int(d.group(3)), today)
        return _iso(int(d.group(1)), _MONTHS[d.group(4)], int(d.group(5)) if d.group(5) else None, today)
    return None

"""Metin normalleştirme ve anahtar kelime sınıflandırma."""
from __future__ import annotations

import re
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


def find_deadline(text: str, default_year: int) -> str | None:
    """'Son başvuru: 14.10.2026' / 'son gün 26 Kasım' gibi ifadelerden ISO tarih çıkarır."""
    t = fold(text)
    m = _DL_ANCHOR.search(t)
    if not m:
        return None
    window = t[m.end(): m.end() + 60]
    d = _NUM_DATE.search(window)
    try:
        if d:
            day, mon, yr = int(d.group(1)), int(d.group(2)), int(d.group(3))
        else:
            d = _TXT_DATE.search(window)
            if not d:
                return None
            day, mon = int(d.group(1)), _MONTHS[d.group(2)]
            yr = int(d.group(3)) if d.group(3) else default_year
        if 1 <= day <= 31 and 1 <= mon <= 12:
            return f"{yr:04d}-{mon:02d}-{day:02d}"
    except (ValueError, KeyError):
        pass
    return None

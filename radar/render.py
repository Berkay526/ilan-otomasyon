"""docs/index.html panosunu üretir: tek dosya, veri gömülü (internet olmadan da açılır)."""
from __future__ import annotations

import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("dashboard.html")
FIELDS = ("id", "title", "url", "source", "kind", "company", "tags", "student", "field", "status",
          "deadline", "published", "publisher", "first_seen", "last_seen", "active", "applied", "sector")


def write(state: dict, out: Path) -> None:
    data = {
        "generated": state.get("last_run"),
        "items": [{k: it.get(k) for k in FIELDS} for it in state["items"].values()],
        "sources": [{"name": n, **{k: s.get(k) for k in ("url", "kind", "via", "count", "fails",
                                                        "last_ok", "last_error", "last_run")}}
                    for n, s in sorted(state["sources"].items())],
    }
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", blob)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")

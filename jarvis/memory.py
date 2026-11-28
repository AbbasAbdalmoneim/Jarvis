"""
Long-term memory: facts the user explicitly asks Jarvis to remember.
Stored in data/memory.json and given to Claude at the start of every session.
"""
from __future__ import annotations

import difflib
import json
import logging
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger("jarvis.memory")
MAX_ITEMS = 300
PROMPT_ITEMS = 80


def _norm(s: str) -> str:
    s = s.strip().lower()
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ة", "ه"), ("ى", "ي")):
        s = s.replace(a, b)
    return " ".join(s.split())


class Memory:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.items: list[dict] = []
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.items = [d for d in data if isinstance(d, dict) and d.get("text")]
        except Exception as e:
            log.warning("Could not read memory file: %s", e)

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, text: str) -> dict:
        text = " ".join(text.split())
        if not text:
            raise ValueError("nothing to remember")
        with self.lock:
            n = _norm(text)
            for it in self.items:
                if _norm(it["text"]) == n:
                    return it
            item = {"text": text, "added": datetime.now().strftime("%Y-%m-%d %H:%M")}
            self.items.append(item)
            self.items = self.items[-MAX_ITEMS:]
            self._save()
            log.info("Remembered: %s", text)
            return item

    def search(self, query: str | None = None, limit: int = 15) -> list[dict]:
        with self.lock:
            items = list(self.items)
        if not query:
            return items[-limit:]
        q = _norm(query)
        words = [w for w in q.split() if len(w) > 1]

        def score(it):
            t = _norm(it["text"])
            s = difflib.SequenceMatcher(None, q, t).ratio()
            s += sum(1.0 for w in words if w in t)
            return s

        ranked = sorted(items, key=score, reverse=True)
        return [it for it in ranked[:limit] if score(it) > 0.35]

    def delete(self, query: str) -> list[dict]:
        """Delete the memory that best matches query ('all' clears everything)."""
        with self.lock:
            if _norm(query) in ("all", "everything", "كل حاجه", "كلو", "الكل"):
                gone, self.items = self.items, []
                self._save()
                return gone
        hits = self.search(query, limit=1)
        if not hits:
            return []
        with self.lock:
            self.items = [it for it in self.items if it is not hits[0] and it != hits[0]]
            self._save()
        log.info("Forgot: %s", hits[0]["text"])
        return hits

    def prompt_block(self) -> str:
        with self.lock:
            items = self.items[-PROMPT_ITEMS:]
        if not items:
            return ""
        lines = "\n".join(f"- ({it['added'][:10]}) {it['text']}" for it in items)
        return "\n\nThings he asked you to remember (use them when relevant, don't recite them unprompted):\n" + lines

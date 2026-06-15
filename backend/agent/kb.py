"""Knowledge base retrieval over backend/data/kb/.

Whole-document BM25 with exact-ID/SKU boosts, synonym expansion, and snippets.
"""

from __future__ import annotations

import re
from pathlib import Path

from rank_bm25 import BM25Okapi

_KB_DIR = Path(__file__).resolve().parent.parent / "data" / "kb"
_DEFAULT_K = 5
_SNIPPET_LEN = 420

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DOC_ID = re.compile(r"\bDOC-\d{3}\b", re.IGNORECASE)
_SKU = re.compile(r"\bPAS-[A-Z]{3}-\d{3}\b", re.IGNORECASE)

# Small synonym expansion for policy/price/capitolato paraphrases.
_SYNONYMS: dict[str, list[str]] = {
    "return": ["returns", "refund", "credit note", "replacement", "complaint", "non-conformity"],
    "refund": ["return", "credit", "returns policy", "quality complaint"],
    "price": ["price list", "wholesale", "list price", "EUR", "carton"],
    "allergen": ["allergens", "gluten", "contains", "may contain"],
    "shelf life": ["TMC", "best before", "durability", "months"],
    "capitolato": ["GDO supply", "private label", "supply specification", "requirements"],
    "quality": ["HACCP", "complaint", "defect", "non-conforming"],
    "broken pasta": ["broken", "fragments", "quality complaint"],
}


def _tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def _expand_query(query: str) -> str:
    q = query.lower()
    extra: list[str] = []
    for key, syns in _SYNONYMS.items():
        if key in q:
            extra.extend(syns)
        elif any(s in q for s in syns):
            extra.append(key)
    if extra:
        return query + " " + " ".join(dict.fromkeys(extra))
    return query


def _snippet(text: str, query: str) -> str:
    """Return a short excerpt most relevant to the query tokens."""
    tokens = [t for t in _tokenize(query) if len(t) >= 3]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    best_i, best_score = 0, -1
    for i, ln in enumerate(lines):
        low = ln.lower()
        score = sum(1 for t in tokens if t in low)
        if score > best_score:
            best_score, best_i = score, i
    if best_score <= 0:
        chunk = " ".join(lines[:6])
    else:
        chunk = " ".join(lines[max(0, best_i - 1) : best_i + 4])
    chunk = re.sub(r"\s+", " ", chunk).strip()
    if len(chunk) > _SNIPPET_LEN:
        chunk = chunk[: _SNIPPET_LEN - 3] + "..."
    return chunk


class _KB:
    def __init__(self) -> None:
        self.ids: list[str] = []
        self.titles: list[str] = []
        self.texts: list[str] = []
        self._bm25: BM25Okapi | None = None
        self._load()

    def _load(self) -> None:
        for path in sorted(_KB_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            doc_id = path.stem.upper()
            title = text.splitlines()[0].lstrip("# ").strip() if text else doc_id
            self.ids.append(doc_id)
            self.titles.append(title)
            self.texts.append(text)
        corpus = [_tokenize(t) for t in self.texts]
        self._bm25 = BM25Okapi(corpus) if corpus else None

    def _exact_doc_ids(self, query: str) -> list[str]:
        return [m.group(0).upper() for m in _DOC_ID.finditer(query)]

    def _boost_score(self, idx: int, query: str, base: float) -> float:
        score = base
        q = query.lower()
        doc_id = self.ids[idx].lower()
        title = self.titles[idx].lower()
        text = self.texts[idx].lower()
        if doc_id in q:
            score += 50
        for m in _SKU.finditer(query):
            if m.group(0).lower() in text:
                score += 30
        # title token overlap
        for tok in _tokenize(q):
            if len(tok) >= 4 and tok in title:
                score += 8
        return score

    def get(self, doc_id: str) -> dict | None:
        doc_id = doc_id.strip().upper()
        if doc_id not in self.ids:
            return None
        i = self.ids.index(doc_id)
        return self._hit(i, doc_id, score=999.0)

    def _hit(self, idx: int, query: str, score: float | None = None) -> dict:
        return {
            "doc_id": self.ids[idx],
            "title": self.titles[idx],
            "score": round(float(score if score is not None else 999), 3),
            "snippet": _snippet(self.texts[idx], query),
            "content": self.texts[idx],
            "match_reason": "exact_id" if score and score >= 50 else "bm25",
        }

    def search(self, query: str, k: int = _DEFAULT_K) -> list[dict]:
        if not self._bm25:
            return []
        results: dict[str, dict] = {}

        for doc_id in self._exact_doc_ids(query):
            hit = self.get(doc_id)
            if hit:
                results[doc_id] = hit

        expanded = _expand_query(query)
        scores = self._bm25.get_scores(_tokenize(expanded))
        order = sorted(
            range(len(scores)),
            key=lambda i: self._boost_score(i, query, scores[i]),
            reverse=True,
        )
        for i in order:
            boosted = self._boost_score(i, query, scores[i])
            if boosted <= 0:
                continue
            doc_id = self.ids[i]
            if doc_id not in results:
                results[doc_id] = self._hit(i, query, boosted)
            if len(results) >= k:
                break

        ranked = sorted(results.values(), key=lambda h: h["score"], reverse=True)
        return ranked[:k]


_kb: _KB | None = None


def kb() -> _KB:
    global _kb
    if _kb is None:
        _kb = _KB()
    return _kb


def search(query: str, k: int = _DEFAULT_K) -> list[dict]:
    return kb().search(query, k)


def get(doc_id: str) -> dict | None:
    return kb().get(doc_id)

"""Module RAG tra cứu tài liệu chính sách & FAQ có trích dẫn [doc#n] và đo Recall@3."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from src.config import POLICIES_DIR

VI_STOPWORDS = {
    "là", "và", "của", "cho", "bao", "nhiêu", "nào", "không",
    "có", "khi", "được", "mất", "từ", "với", "ở", "trong",
    "hay", "số", "gì", "để", "tại", "lâu", "bằng",
}

def _tokenize(text: str) -> list[str]:
    """Tách từ tiếng Việt, lọc stop-words và bổ sung bigram (cụm 2 từ)."""
    words = [
        w
        for w in re.findall(r"[0-9a-zA-ZÀ-ỹ]+", text.lower())
        if w not in VI_STOPWORDS
    ]
    bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
    return words + bigrams


def load_policy_docs() -> list[dict[str, str]]:
    """Nạp toàn bộ tài liệu trong data/policies/*.md và gắn nhãn [doc#1]..[doc#N]."""
    docs: list[dict[str, str]] = []
    for idx, path in enumerate(sorted(POLICIES_DIR.glob("*.md")), start=1):
        text = path.read_text(encoding="utf-8").strip()
        first_line = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
        docs.append(
            {
                "doc_id": f"doc#{idx}",
                "filename": path.name,
                "title": first_line,
                "content": text,
            }
        )
    return docs


def retrieve_policies(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    """Tìm top_k tài liệu chính sách liên quan nhất bằng TF-IDF nhẹ + thưởng khớp tiêu đề."""
    docs = load_policy_docs()
    q_tokens = _tokenize(query)
    if not q_tokens or not docs:
        return []

    doc_tokens_list = [_tokenize(d["content"]) for d in docs]
    n_docs = len(docs)

    scored: list[tuple[float, dict[str, str]]] = []
    for doc, tokens in zip(docs, doc_tokens_list):
        total = max(len(tokens), 1)
        title_tokens = set(_tokenize(doc["title"]))
        score = 0.0
        for tok in set(q_tokens):
            df = sum(1 for dt in doc_tokens_list if tok in dt)
            if df == 0:
                continue
            idf = math.log((n_docs + 1) / (df + 0.5)) + 1.0
            tf = tokens.count(tok) / total
            score += tf * idf
            if tok in title_tokens:
                score += 0.35 * idf

        if score > 0:
            scored.append((round(score, 4), doc))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [{**doc, "score": score} for score, doc in scored[:top_k]]


def verify_citations(
    answer: str, allowed_doc_ids: list[str]
) -> tuple[bool, list[str], str | None]:
    """Kiểm tra bằng code xem câu trả lời có nhãn [doc#n] hợp lệ hay không."""
    found = [f"doc#{num}" for num in re.findall(r"\[doc#(\d+)\]", answer)]
    if not found:
        return False, [], "Câu trả lời chính sách thiếu trích dẫn dạng [doc#n]."

    invalid = [cid for cid in found if cid not in set(allowed_doc_ids)]
    if invalid:
        return False, found, f"Trích dẫn không thuộc tài liệu đã truy xuất: {invalid}"

    return True, found, None


def evaluate_recall_at_3(golden_path: Path) -> dict[str, Any]:
    """Đánh giá Recall@3 trên bộ câu hỏi golden set."""
    cases = json.loads(golden_path.read_text(encoding="utf-8"))
    hits = 0
    details = []
    for case in cases:
        results = retrieve_policies(case["query"], top_k=3)
        top_ids = [r["doc_id"] for r in results]
        expected = case["expected_doc_id"]
        hit = expected in top_ids
        hits += int(hit)
        details.append(
            {"query": case["query"], "expected": expected, "top_3": top_ids, "hit": hit}
        )

    recall = hits / len(cases) if cases else 0.0
    return {
        "total": len(cases),
        "hits": hits,
        "recall_at_3": round(recall, 4),
        "details": details,
    }

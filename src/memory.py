"""Module quản lý trí nhớ hội thoại nhiều lượt & hồ sơ khách quay lại (lưu theo fact kèm nguồn và ngày)."""
from __future__ import annotations

import json
import re
from datetime import date

from src.config import DATA_DIR

MEMORY_FILE = DATA_DIR / "customer_memory.json"
MAX_FACTS_PER_CUSTOMER = 10

def normalize_customer_id(customer_id: str) -> str:
    """Chuẩn hóa SĐT/mã khách hàng làm khóa lưu trữ."""
    digits = re.sub(r"\D", "", customer_id)
    return digits if len(digits) >= 9 else customer_id.strip().upper()

def _read_all_memory() -> dict[str, list[dict[str, str]]]:
    if not MEMORY_FILE.exists():
        return {}
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def _write_all_memory(data: dict[str, list[dict[str, str]]]) -> None:
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_customer_facts(customer_id: str) -> list[dict[str, str]]:
    """Đọc danh sách fact đã lưu của khách hàng (mỗi fact gồm fact, source, date)."""
    cid = normalize_customer_id(customer_id)
    if not cid:
        return []
    return _read_all_memory().get(cid, [])

def save_customer_fact(
    customer_id: str,
    fact: str,
    source: str,
    fact_date: str | None = None,
    max_facts: int = MAX_FACTS_PER_CUSTOMER,
) -> dict[str, str] | None:
    """Lưu thêm một fact mới có nguồn và ngày cho khách hàng; giữ tối đa max_facts fact gần nhất."""
    cid = normalize_customer_id(customer_id)
    fact_clean = fact.strip()
    if not cid or not fact_clean:
        return None

    record = {
        "fact": fact_clean,
        "source": source,
        "date": fact_date or date.today().isoformat(),
    }
    store = _read_all_memory()
    existing = store.setdefault(cid, [])
    if any(item.get("fact") == fact_clean for item in existing):
        return None

    existing.append(record)
    if len(existing) > max_facts:
        store[cid] = existing[-max_facts:]
    _write_all_memory(store)
    return record
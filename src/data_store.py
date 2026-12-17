"""Tiện ích đọc dữ liệu JSON và chuẩn hóa tham số tra cứu."""

from __future__ import annotations
from typing import Any
import json
import re


from src.config import DATA_DIR


def load_json(filename: str) -> list[dict[str, Any]]:
    """Đọc danh sách bản ghi từ file JSON trong thư mục data/."""
    with open(DATA_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)


def load_flights() -> list[dict[str, Any]]:
    """Đọc toàn bộ danh sách chuyến bay từ data/flights.json."""
    return load_json("flights.json")


def load_bookings() -> list[dict[str, Any]]:
    """Đọc toàn bộ danh sách đặt chỗ từ data/bookings.json."""
    return load_json("bookings.json")


def normalize_airport(value: str) -> str:
    """Chuẩn hóa tên thành phố hoặc mã sân bay về mã IATA (SGN, DAD, HAN, PQC, CXR)."""
    v = value.strip().lower()
    if not v:
        return ""
    aliases = {
        "sgn": "SGN",
        "hcm": "SGN",
        "tp.hcm": "SGN",
        "tphcm": "SGN",
        "hồ chí minh": "SGN",
        "ho chi minh": "SGN",
        "sài gòn": "SGN",
        "dad": "DAD",
        "đà nẵng": "DAD",
        "da nang": "DAD",
        "han": "HAN",
        "hà nội": "HAN",
        "ha noi": "HAN",
        "pqc": "PQC",
        "phú quốc": "PQC",
        "phu quoc": "PQC",
        "cxr": "CXR",
        "nha trang": "CXR",
        "cam ranh": "CXR",
    }
    for key, code in aliases.items():
        if key in v:
            return code
    return value.strip().upper()


def normalize_date(value: str) -> str:
    """Chuẩn hóa ngày dạng '15/12' hoặc '2026-12-15' về 'YYYY-MM-DD'."""
    v = value.strip()
    if not v:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return v
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", v)
    if match:
        day, month = int(match.group(1)), int(match.group(2))
        year = int(match.group(3) or 2026)
        return f"{year:04d}-{month:02d}-{day:02d}"
    return v


def normalize_slot(value: str) -> str:
    """Chuẩn hóa khung giờ tiếng Việt/Anh về morning, afternoon hoặc evening."""
    v = value.strip().lower()
    if not v:
        return ""
    if "sáng" in v or "sang" in v or "morning" in v:
        return "morning"
    if "chiều" in v or "chieu" in v or "afternoon" in v:
        return "afternoon"
    if "tối" in v or "toi" in v or "evening" in v:
        return "evening"
    return v

def save_json(filename, data) -> None:
    """Ghi danh sách bản ghi vào file JSON trong thư mục data/."""
    with open(DATA_DIR / filename, 'w', encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        
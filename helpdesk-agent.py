# Lab 1: Vietnam Airlines Helpdesk Agent
import json
from pathlib import Path
from dotenv import load_dotenv
import os
from pydantic import BaseModel, Field
from typing import Literal, Optional
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool

load_dotenv('.env')
api_key = os.getenv("FIT-API-KEY")
assert api_key, "Can not found FIT-API-KEY in .env"

DATA_DIR = Path(__file__).resolve().parent / "data"

# Helper function
def _load_json(filename: str) -> list[dict]:
    with open(DATA_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)

def _normalize_airport(value: str) -> str:
    v = value.strip().lower()
    if not v:
        return ""
    aliases = {
        "sgn": "SGN", "hcm": "SGN", "hồ chí minh": "SGN", "tp.hcm": "SGN",
        "dad": "DAD", "đà nẵng": "DAD", "da nang": "DAD",
        "han": "HAN", "hà nội": "HAN", "ha noi": "HAN",
    }
    for k, code in aliases.items():
        if k in v:
            return code
    return value.strip().upper()

def _normalize_date(value: str) -> str:
    v = value.strip()
    if "/" in v:  # VD: "15/12" -> "2026-12-15"
        parts = v.split("/")
        day, month = int(parts[0]), int(parts[1])
        year = int(parts[2]) if len(parts) == 3 else 2026
        return f"{year:04d}-{month:02d}-{day:02d}"
    return v

def _normalize_slot(value: str) -> str:
    v = value.strip().lower()
    if "sáng" in v or "morning" in v:
        return "morning"
    if "chiều" in v or "afternoon" in v:
        return "afternoon"
    if "tối" in v or "evening" in v:
        return "evening"
    return v

llm = ChatOpenAI(
    model="Qwen-27B",
    max_tokens=2000,
    base_url="https://api-fit.hcmus.edu.vn/v1",
    api_key=api_key,
    temperature=0,
)

class IntentClassification(BaseModel):
    intent: Literal["search_flight", "check_flight_status", "lookup_booking", "missing_info", "general_faq"]
    booking_code: Optional[str] = None
    flight_code: Optional[str] = None
    phone: Optional[str] = None

def classify_intent(user_text: str) -> IntentClassification:
    """Call Model to intent classification with structured output."""
    structured_llm = llm.with_structured_output(IntentClassification, method="json_schema")
    response = structured_llm.invoke([
        ("system", "Phân loại ý định câu hỏi khách hàng Vietnam Airlines và trích xuất booking_code, flight_code, phone nếu có."),
        ("user", user_text),
    ])
    return response

@tool
def lookup_booking(booking_code: str = "", phone: str = "") -> dict:
    """Tra cứu tình trạng đặt chỗ/vé trong bookings.json bằng booking_code hoặc phone."""
    code = booking_code.strip().upper()
    phone_clean = phone.strip()
    if not code and not phone_clean:
        return {"found": False, "error": "Cần cung cấp booking_code hoặc phone."}

    bookings = _load_json("bookings.json")
    matches = [
        b for b in bookings
        if (code and b["booking_code"].upper() == code)
        or (phone_clean and b["phone"] == phone_clean)
    ]
    return {"found": len(matches) > 0, "count": len(matches), "bookings": matches}

@tool
def check_flights(
    flight_code: str = "",
    origin: str = "",
    destination: str = "",
    date: str = "",
    time_slot: str = "",
) -> dict:
    """Tra cứu chuyến bay, giờ bay và số ghế trống trong flights.json."""
    fc = flight_code.strip().upper()
    orig = _normalize_airport(origin)
    dest = _normalize_airport(destination)
    dt = _normalize_date(date)
    slot = _normalize_slot(time_slot)

    flights = _load_json("flights.json")
    matches = [
        f for f in flights
        if (not fc or f["flight_code"].upper() == fc)
        and (not orig or f["origin_code"] == orig)
        and (not dest or f["destination_code"] == dest)
        and (not dt or f["date"] == dt)
        and (not slot or f["time_slot"] == slot)
    ]
    return {"found": len(matches) > 0, "count": len(matches), "flights": matches}

if __name__ == "__main__":
    print(lookup_booking.invoke({"booking_code": "VNA8899"}))
    print(check_flights.invoke({"origin": "HCM", "destination": "DAD", "date": "15/12", "time_slot": "sáng"}))

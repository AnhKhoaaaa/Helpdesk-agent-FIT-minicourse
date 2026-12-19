"""Các Tool tra cứu dữ liệu cho CowCanFly Airlines Helpdesk Agent."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from langchain_core.tools import tool

from src.data_store import (
    load_bookings,
    load_flights,
    load_json,
    normalize_airport,
    normalize_date,
    normalize_slot,
    save_json,
)
from src.rag import retrieve_policies


@tool
def lookup_booking(booking_code: str = "", phone: str = "") -> dict[str, Any]:
    """Tra cứu tình trạng đặt chỗ/vé trong bookings.json bằng booking_code hoặc phone."""
    code = booking_code.strip().upper()
    phone_clean = re.sub(r"\D", "", phone)
    if not code and not phone_clean:
        return {
            "found": False,
            "error": "Cần cung cấp booking_code hoặc phone.",
        }

    bookings = load_bookings()
    matches = [
        b
        for b in bookings
        if (code and str(b.get("booking_code", "")).upper() == code)
        or (phone_clean and re.sub(r"\D", "", str(b.get("phone", ""))) == phone_clean)
    ]
    return {"found": len(matches) > 0, "count": len(matches), "bookings": matches}


@tool
def check_flights(
    flight_code: str = "",
    origin: str = "",
    destination: str = "",
    date: str = "",
    time_slot: str = "",
) -> dict[str, Any]:
    """Tra cứu chuyến bay, giờ bay và số ghế trống trong flights.json."""
    fc = flight_code.strip().upper()
    orig = normalize_airport(origin)
    dest = normalize_airport(destination)
    dt = normalize_date(date)
    slot = normalize_slot(time_slot)

    flights = load_flights()
    matches = [
        f
        for f in flights
        if (not fc or str(f.get("flight_code", "")).upper() == fc)
        and (not orig or str(f.get("origin_code", "")).upper() == orig)
        and (not dest or str(f.get("destination_code", "")).upper() == dest)
        and (not dt or str(f.get("date", "")) == dt)
        and (not slot or str(f.get("time_slot", "")).lower() == slot)
    ]
    return {"found": len(matches) > 0, "count": len(matches), "flights": matches}


VALID_ISSUE_TYPES = {
    "name_correction",
    "vat_invoice",
    "flight_complaint",
    "general_support",
}


@tool
def create_ticket(
    customer_phone: str,
    issue_type: str,
    description: str,
    booking_code: str = "",
) -> dict[str, Any]:
    """Tạo phiếu hỗ trợ khách hàng (ticket) và lưu vào data/tickets.json.

    Tool Contract:
    1. Mục đích: Ghi nhận yêu cầu cần nhân viên xử lý (sửa tên, xuất hóa đơn VAT, khiếu nại...).
    2. Đầu vào:
       - customer_phone: SĐT liên hệ (10 chữ số, VD: '0900000001').
       - issue_type: Một trong {'name_correction', 'vat_invoice', 'flight_complaint', 'general_support'}.
       - description: Mô tả chi tiết vấn đề (ít nhất 10 ký tự).
       - booking_code: Mã đặt chỗ liên quan nếu có (VD: 'CCF8899').
    3. Đầu ra:
       - Thành công: {"ok": True, "ticket": {...}}
       - Lỗi: {"ok": False, "error": "...", "hint": "..."}
    4. Tác dụng phụ: Ghi thêm 1 ticket trạng thái 'open' vào data/tickets.json; không sửa vé hay hoàn tiền.
    """
    phone_clean = re.sub(r"\D", "", customer_phone)
    if len(phone_clean) < 10:
        return {
            "ok": False,
            "error": "Số điện thoại không hợp lệ.",
            "hint": "Yêu cầu khách cung cấp số điện thoại đủ 10 chữ số (VD: 0900000001).",
        }
    issue_norm = issue_type.strip().lower()
    if issue_norm not in VALID_ISSUE_TYPES:
        return {
            "ok": False,
            "error": f"issue_type '{issue_type}' không hợp lệ.",
            "hint": f"Chọn một trong các giá trị: {sorted(VALID_ISSUE_TYPES)}.",
        }

    desc_clean = description.strip()
    if len(desc_clean) < 10:
        return {
            "ok": False,
            "error": "Mô tả vấn đề quá ngắn.",
            "hint": "Cần mô tả chi tiết tối thiểu 10 ký tự để nhân viên tiếp nhận.",
        }

    code_norm = booking_code.strip().upper()
    if code_norm:
        bookings = load_bookings()
        if not any(
            str(b.get("booking_code", "")).upper() == code_norm for b in bookings
        ):
            return {
                "ok": False,
                "error": f"Không tìm thấy mã đặt chỗ '{code_norm}'.",
                "hint": "Kiểm tra lại booking_code bằng tool lookup_booking hoặc bỏ trống nếu không có mã.",
            }

    tickets = load_json("tickets.json")
    ticket = {
        "ticket_id": f"TK-{len(tickets) + 1:04d}",
        "customer_phone": phone_clean,
        "booking_code": code_norm or None,
        "issue_type": issue_norm,
        "description": desc_clean,
        "status": "open",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    tickets.append(ticket)
    save_json("tickets.json", tickets)
    return {"ok": True, "ticket": ticket}


@tool
def search_policy(
    query: str,
    top_k: int = 3,
) -> dict[str, Any]:
    """Truy vấn tài liệu chính sách & FAQ của CowCanFly Airlines để trả lời có trích dẫn [doc#n].

    Tool Contract:
    1. Mục đích: Tra cứu quy định hành lý, hoàn vé, đổi lịch bay, check-in, trẻ em, trễ/hủy chuyến, FAQ.
    (KHÔNG dùng để tra trạng thái vé hay số ghế trống — dùng lookup_booking / check_flights).
    2. Đầu vào:
       - query: Câu hỏi hoặc từ khóa chính sách (VD: 'hành lý xách tay', 'phí hoàn vé Economy Flex')..
       - top_k: Số tài liệu liên quan nhất cần lấy (mặc định 3).
    3. Đầu ra:
       - Thành công: {"ok": True, "count": int, "docs": [{"doc_id": "doc#1", "title": ..., "content": ...}]}
       - Lỗi: {"ok": False, "error": "...", "hint": "..."}
    4. Tác dụng phụ: Chỉ đọc tài liệu trong data/policies/*.md, không sửa hay tạo file.
    """
    query_clean = query.strip()
    if not query_clean:
        return {
            "ok": False,
            "error": "Từ khoá tìm kiếm chính sách đang rỗng",
            "hint": "Truyền câu hỏi hoặc từ khoá chính sách cụ thể (VD: 'hành lý xách tay').",
        }
    docs = retrieve_policies(query_clean, top_k=top_k)
    if not docs:
        return {
            "ok": False,
            "error": f"Không tìm thấy tài liệu chính sách khớp với {query_clean}.",
            "hint": "Thử diễn đạt lại bằng từ khóa khác (hành lý, hoàn vé, đổi vé, check-in, trẻ em, delay) hoặc tạo ticket.",
        }
    return {"ok": True, "count": len(docs), "docs": docs}


REFUND_FEE_VND = {
    "Economy Flex": 300_000,
    "Business": 200_000,
}


@tool
def process_refund(booking_code: str, reason: str) -> dict[str, Any]:
    """Thực hiện hoàn vé và cập nhật trạng thái trong data/bookings.json (CHỈ chạy sau khi nhân viên duyệt).

    Tool Contract:
    1. Mục đích: Ghi nhận hoàn tiền cho mã đặt chỗ đủ điều kiện hoàn vé.
    2. Đầu vào:
       - booking_code: Mã đặt chỗ cần hoàn (VD: 'CCF8899').
       - reason: Lý do hoàn vé của khách hàng (tối thiểu 5 ký tự).
    3. Đầu ra:
       - Thành công: {"ok": True, "booking_code": str, "refund_fee_vnd": int, "refund_amount_vnd": int, "status": "refunded"}
       - Lỗi: {"ok": False, "error": "...", "hint": "..."}
    4. Tác dụng phụ: Mức 3 — thay đổi trạng thái vé thành 'refunded' trong data/bookings.json; bắt buộc qua phê duyệt.
    """
    code = booking_code.strip().upper()
    reason_clean = reason.strip()
    if not code:
        return {
            "ok": False,
            "error": "Thiếu mã đặt chỗ.",
            "hint": "Yêu cầu khách cung cấp booking_code hợp lệ (VD: CCF8899).",
        }
    if len(reason_clean) < 5:
        return {
            "ok": False,
            "error": "Lý do hoàn vé quá ngắn.",
            "hint": "Cần ghi rõ lý do hoàn vé tối thiểu 5 ký tự.",
        }

    bookings = load_bookings()
    target = next(
        (b for b in bookings if str(b.get("booking_code", "")).upper() == code),
        None,
    )
    if target is None:
        return {
            "ok": False,
            "error": f"Không tìm thấy mã đặt chỗ '{code}'.",
            "hint": "Dùng lookup_booking để kiểm tra lại mã đặt chỗ.",
        }
    if target.get("status") != "confirmed":
        return {
            "ok": False,
            "error": f"Vé '{code}' đang ở trạng thái '{target.get('status')}', không thể hoàn.",
            "hint": "Chỉ vé ở trạng thái 'confirmed' mới đủ điều kiện hoàn tiền.",
        }
    if not target.get("refundable"):
        return {
            "ok": False,
            "error": f"Vé '{code}' hạng '{target.get('seat_class')}' không thuộc diện hoàn tiền.",
            "hint": "Tra search_policy về chính sách hoàn vé hoặc gợi ý đổi lịch bay.",
        }

    fee = REFUND_FEE_VND.get(str(target.get("seat_class", "")), 0)
    refund_amount = max(int(target.get("price_vnd", 0)) - fee, 0)
    target["status"] = "refunded"
    target["refund_reason"] = reason_clean
    target["refund_amount_vnd"] = refund_amount
    target["refunded_at"] = datetime.now().isoformat(timespec="seconds")
    save_json("bookings.json", bookings)

    return {
        "ok": True,
        "booking_code": code,
        "refund_fee_vnd": fee,
        "refund_amount_vnd": refund_amount,
        "status": "refunded",
    }


TOOLS_LIST = [
    lookup_booking,
    check_flights,
    create_ticket,
    search_policy,
    process_refund,
]
TOOLS_MAP = {t.name: t for t in TOOLS_LIST}
HIGH_RISK_TOOLS = {"process_refund"}

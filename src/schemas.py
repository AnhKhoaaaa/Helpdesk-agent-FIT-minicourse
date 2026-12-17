"""Các Pydantic schema cho Helpdesk Agent."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class IntentClassification(BaseModel):
    """Schema phân loại ý định khách hàng và trích xuất thực thể chính."""

    intent: Literal[
        "search_flight",
        "check_flight_status",
        "lookup_booking",
        "missing_info",
        "general_faq",
        "create_ticket",
    ] = Field(description="Ý định chính của câu hỏi khách hàng")
    booking_code: Optional[str] = Field(
        default=None, description="Mã đặt chỗ (VD: CCF8899)"
    )
    flight_code: Optional[str] = Field(
        default=None, description="Mã chuyến bay (VD: CCF101)"
    )
    phone: Optional[str] = Field(
        default=None, description="Số điện thoại đặt vé (VD: 0900000001)"
    )

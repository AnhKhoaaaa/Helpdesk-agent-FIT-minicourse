# Lab 1: Vietnam Airlines Helpdesk Agent

from dotenv import load_dotenv
import os
from pydantic import BaseModel, Field
from typing import Literal, Optional
from langchain_openai import ChatOpenAI

load_dotenv('.env')
api_key = os.getenv("FIT-API-KEY")
assert api_key, "Thiếu FIT-API-KEY trong .env"

llm = ChatOpenAI(
    model="Qwen-27B",
    max_tokens=2000,
    base_url="https://api-fit.hcmus.edu.vn/v1",
    api_key=api_key,
)

class IntentClassification(BaseModel):
    intent: Literal["search_flight", "check_flight_status", "lookup_booking", "missing_info", "general_faq"] = Field(description="user question's intent")
    booking_code: Optional[str] = None
    flight_code: Optional[str] = None
    phone: Optional[str] = None
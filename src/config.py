"""Cấu hình đường dẫn và khởi tạo LLM cho CowCanFly Airlines Helpdesk Agent."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
POLICIES_DIR = DATA_DIR / "policies"
RUNS_DIR = BASE_DIR / "runs"

DEFAULT_MODEL = "Qwen-27B"
DEFAULT_BASE_URL = "https://api-fit.hcmus.edu.vn/v1"


def get_llm(temperature: float = 0.0) -> ChatOpenAI:
    """Nạp .env và khởi tạo ChatOpenAI mà không bao giờ in API key."""
    load_dotenv(BASE_DIR / ".env")
    api_key = (
        os.getenv("FIT-API-KEY")
        or os.getenv("FIT_API_KEY")
        or os.getenv("OPENAI_API_KEY")
    )
    if not api_key:
        raise RuntimeError(
            "Không tìm thấy FIT-API-KEY trong file .env. "
            "Hãy copy .env.example thành .env và điền API key."
        )

    model = os.getenv("LLM_MODEL", DEFAULT_MODEL)
    base_url = os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL)

    return ChatOpenAI(
        model=model,
        max_tokens=1500,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
    )

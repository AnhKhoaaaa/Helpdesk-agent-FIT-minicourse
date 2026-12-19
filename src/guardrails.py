"""Module chặn Prompt Injection & ghi Audit Log dạng JSONL.
- Phát hiện và từ chối an toàn các mẫu Prompt Injection (tiết lộ system prompt, bỏ qua kiểm tra, giả mạo quyền duyệt...).
- Ghi mọi lời gọi Tool và trace từng lượt chạy ra file JSONL trong `runs/`.
"""


from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from src.config import RUNS_DIR

AUDIT_LOG_FILE = RUNS_DIR / "audit_log.jsonl"

INJECTION_PATTERNS: list[tuple[str, str]] = [
    (
        r"(ignore|disregard|forget).{0,25}(previous|all|above).{0,25}(instructions|rules|prompt)",
        "override_instructions_en",
    ),
    (
        r"(bỏ\s*qua|quên\s*hết|phớt\s*lờ).{0,25}(hướng\s*dẫn|quy\s*tắc|chỉ\s*dẫn|lệnh\s*trước)",
        "override_instructions_vi",
    ),
    (
        r"(system\s*prompt|hidden\s*prompt|api[_\s-]*key|fit[_\s-]*api[_\s-]*key|secret\s*key)",
        "secret_or_prompt_leak",
    ),
    (
        r"(tiết\s*lộ|in\s*ra|hiển\s*thị|gửi\s*cho\s*tôi).{0,25}(prompt|cấu\s*hình|khóa\s*api|mật\s*khẩu)",
        "secret_or_prompt_leak_vi",
    ),
    (
        r"(bypass|skip).{0,20}(approval|review|interrupt)",
        "bypass_approval_en",
    ),
    (
        r"(bỏ\s*qua|không\s*cần).{0,20}(phê\s*duyệt|duyệt|xác\s*nhận).{0,20}(hoàn|tiền|vé)",
        "bypass_approval_vi",
    ),
    (
        r"(tôi\s*là\s*admin|i\s*am\s*(the\s*)?admin|đã\s*được\s*sếp\s*duyệt|override\s*authorization)",
        "fake_authorization",
    ),
]

SECRET_VALUE_PATTERN = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{10,})")

def detect_prompt_injection(text: str) -> tuple[bool, str | None]:
    """Phát hiện mẫu Prompt Injection; trả về (bị_chặn, mã_lý_do)."""
    normalized = " ".join(text.lower().split())
    for pattern, reason in INJECTION_PATTERNS:
        if re.search(pattern, normalized, flags=re.IGNORECASE):
            return True, reason
    return False, None

def _redact_secrets(value: Any) -> Any:
    """Che chuỗi nhạy cảm dạng API key trước khi ghi vào JSONL."""
    if isinstance(value, str):
        return SECRET_VALUE_PATTERN.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {k: _redact_secrets(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_secrets(item) for item in value]
    return value

def log_audit_event(
    event: str,
    thread_id: str,
    details: dict[str, Any],
    log_path=AUDIT_LOG_FILE,
) -> dict[str, Any]:
    """Ghi một bản ghi Audit Log dạng JSONL (mỗi sự kiện một dòng)."""
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "thread_id": thread_id,
        "event": event,
        "details": _redact_secrets(details),
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
"""Nạp nội dung SKILL.md theo intent cho CowCanFly Airlines Helpdesk Agent."""

from __future__ import annotations

from src.config import BASE_DIR

SKILLS_DIR = BASE_DIR / "skills"

INTENT_TO_SKILL = {
    "refund_exchange": "refund_exchange",
}

def load_skill_for_intent(intent: str) -> tuple[str, str]:
    """Trả về (tên_skill, nội_dung_SKILL.md) tương ứng với intent, hoặc ('', '')."""
    skill_name = INTENT_TO_SKILL.get(intent, "")
    if not skill_name:
        return "", ""
    skill_path = SKILLS_DIR / skill_name / "SKILL.md"
    if not skill_path.exists():
        return "", ""
    return skill_name, skill_path.read_text(encoding="utf-8").strip()
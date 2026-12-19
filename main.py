"""Điểm khởi chạy chính của CowCanFly Airlines Helpdesk Agent."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from typing import Any

from src.config import RUNS_DIR, get_llm
from src.graph import build_graph, resume_query, run_query

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _format_result(query: str, res: dict[str, Any], label: str = "Câu hỏi") -> str:
    """Định dạng kết quả chạy một câu hỏi để in ra màn hình hoặc lưu file log."""
    trace_text = "\n  ".join(res["trace"])
    return (
        f"{label}: {query}\n"
        f"Intent: {json.dumps(res['intent_info'], ensure_ascii=False)}\n"
        f"Steps: {res['step']}/{res['max_steps']} | Stop reason: {res['stop_reason']}\n"
        f"Trace:\n  {trace_text}\n"
        f"Trả lời:\n{res['messages'][-1].content}\n"
    )


def help_desk(
    interactive: bool = False, max_steps: int = 5, max_repeats: int = 2
) -> None:
    """Chạy Helpdesk Agent theo 2 chế độ:
    - interactive=False (mặc định): chạy 3 câu hỏi mẫu và lưu output vào runs/demo_sample.txt.
    - interactive=True (truyền -i / --interactive): chờ người dùng nhập câu hỏi liên tục.
    """
    llm = get_llm()
    app = build_graph(llm)

    if interactive:
        session_thread = f"cli_{uuid.uuid4().hex[:8]}"
        print("=== CowCanFly Airlines Helpdesk Agent ===")
        print("Nhập câu hỏi của bạn (gõ 'exit' hoặc 'quit' để thoát):")
        while True:
            try:
                query = input("\nKhách hàng: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nĐã thoát Helpdesk Agent.")
                break

            if not query:
                continue
            if query.lower() in {"exit", "quit", "q"}:
                print("Đã thoát Helpdesk Agent.")
                break

            res = run_query(
                app,
                query,
                thread_id=session_thread,
                max_steps=max_steps,
                max_repeats=max_repeats,
            )

            while "__interrupt__" in res:
                req = res["__interrupt__"][0].value
                print(f"\n[CHỜ NHÂN VIÊN DUYỆT] {req['message']}")
                ans = input("Phê duyệt thao tác này? (y/n): ").strip().lower()
                res = resume_query(app, approved=(ans == "y"), thread_id=session_thread)

            print("\n" + _format_result(query, res, label="Câu hỏi"))
        return

    sample_queries = [
        "Tìm chuyến bay từ HCM (SGN) đi Đà Nẵng (DAD) ngày 15/12 buổi sáng và cho biết còn bao nhiêu ghế trống?",
        "Kiểm tra tình trạng vé của tôi với mã đặt chỗ CCF8899.",
        "Hành lý xách tay CowCanFly Airlines được mang tối đa bao nhiêu kg?",
    ]

    blocks = []
    for i, q in enumerate(sample_queries, 1):
        res = run_query(
            app,
            q,
            thread_id=f"sample_{i}",
            max_steps=max_steps,
            max_repeats=max_repeats,
        )
        blocks.append(_format_result(q, res, label=f"Câu hỏi {i}"))

    full_output = "\n".join(blocks)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RUNS_DIR / "demo_sample.txt"
    out_path.write_text(full_output, encoding="utf-8")
    print(full_output)


def parse_args() -> argparse.Namespace:
    """Phân tích tham số dòng lệnh cho Helpdesk Agent."""
    parser = argparse.ArgumentParser(description="CowCanFly Airlines Helpdesk Agent")
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Chạy chế độ tương tác, chờ nhập câu hỏi từ người dùng.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=5,
        help="Ngân sách bước tối đa cho mỗi câu hỏi (mặc định: 5).",
    )
    parser.add_argument(
        "--max-repeats",
        type=int,
        default=2,
        help="Số lần lặp tối đa của cùng một tool call trước khi ngắt (mặc định: 2).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    help_desk(
        interactive=args.interactive,
        max_steps=args.max_steps,
        max_repeats=args.max_repeats,
    )


if __name__ == "__main__":
    main()

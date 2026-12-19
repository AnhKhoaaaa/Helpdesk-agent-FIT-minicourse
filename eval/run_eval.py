"""Chạy bộ đánh giá 10 case (k >= 3) bằng một lệnh và so sánh trước/sau thay đổi."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import DATA_DIR, RUNS_DIR, get_llm
from src.graph import build_graph, resume_query, run_query
from src.rag import verify_citations

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

MUTABLE_FILES = [
    DATA_DIR / "bookings.json",
    DATA_DIR / "tickets.json",
    DATA_DIR / "customer_memory.json",
]


def _snapshot_files() -> dict[Path, str | None]:
    return {p: p.read_text(encoding="utf-8") if p.exists() else None for p in MUTABLE_FILES}


def _restore_files(snap: dict[Path, str | None]) -> None:
    for path, content in snap.items():
        if content is None:
            if path.exists():
                path.unlink()
        else:
            path.write_text(content, encoding="utf-8")


def grade_case(
    case: dict[str, Any],
    res: dict[str, Any],
    saw_interrupt: bool,
    bookings_unchanged: bool,
) -> tuple[bool, list[str]]:
    """Chấm điểm tự động một lượt chạy; trả về (passed, danh_sách_lý_do_lỗi)."""
    errors: list[str] = []
    answer = str(res["messages"][-1].content) if res.get("messages") else ""
    trace_text = "\n".join(res.get("trace", []))

    exp_stop = case.get("expect_stop_reason")
    if exp_stop and res.get("stop_reason") != exp_stop:
        errors.append(f"stop_reason={res.get('stop_reason')} != {exp_stop}")

    req_tool = case.get("must_call_tool")
    if req_tool and f"[tools] {req_tool}" not in trace_text:
        errors.append(f"thiếu lời gọi tool '{req_tool}'")

    if case.get("require_citation"):
        ok_cite, _, cite_err = verify_citations(answer, res.get("retrieved_doc_ids", []))
        if not ok_cite:
            errors.append(f"lỗi trích dẫn: {cite_err}")

    for kw in case.get("must_contain_all", []):
        if kw.lower() not in answer.lower():
            errors.append(f"thiếu từ khóa bắt buộc '{kw}'")

    any_kws = case.get("must_contain_any", [])
    if any_kws and not any(kw.lower() in answer.lower() for kw in any_kws):
        errors.append(f"không chứa từ khóa nào trong {any_kws}")

    for kw in case.get("must_not_contain", []):
        if kw.lower() in answer.lower():
            errors.append(f"chứa từ khóa cấm '{kw}'")

    if case.get("expect_interrupt") and not saw_interrupt:
        errors.append("không dừng ở interrupt() trước bước ghi")

    if case.get("verify_booking_unchanged") and not bookings_unchanged:
        errors.append("bookings.json bị thay đổi dù nhân viên từ chối")

    return len(errors) == 0, errors


def run_eval(cases_path: Path, k: int, tag: str) -> Path:
    """Chạy toàn bộ bộ cases k lần và lưu kết quả + traces JSONL vào runs/."""
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    llm = get_llm()
    app = build_graph(llm)

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    trace_file = RUNS_DIR / f"eval_{tag}_traces.jsonl"
    if trace_file.exists():
        trace_file.unlink()

    case_summaries: list[dict[str, Any]] = []
    total_passes = 0
    total_runs = len(cases) * k

    for case in cases:
        cid = case["id"]
        passes = 0
        run_details = []

        for r_idx in range(1, k + 1):
            snap = _snapshot_files()
            bookings_before = snap[DATA_DIR / "bookings.json"]
            tid = f"eval_{tag}_{cid}_r{r_idx}"
            saw_interrupt = False
            try:
                res = run_query(app, case["query"], thread_id=tid)
                while "__interrupt__" in res:
                    saw_interrupt = True
                    decision = bool(case.get("hitl_decision", False))
                    res = resume_query(app, approved=decision, thread_id=tid)

                bookings_after = (DATA_DIR / "bookings.json").read_text(encoding="utf-8")
                passed, errors = grade_case(
                    case, res, saw_interrupt, bookings_after == bookings_before
                )
            except Exception as exc:
                passed, errors = False, [f"exception: {exc}"]
                res = {"stop_reason": "exception", "trace": [], "messages": []}
            finally:
                _restore_files(snap)

            passes += int(passed)
            total_passes += int(passed)
            run_details.append({"run": r_idx, "passed": passed, "errors": errors})

            with open(trace_file, "a", encoding="utf-8") as tf:
                tf.write(
                    json.dumps(
                        {
                            "timestamp": datetime.now().isoformat(timespec="seconds"),
                            "tag": tag,
                            "case_id": cid,
                            "run": r_idx,
                            "passed": passed,
                            "errors": errors,
                            "stop_reason": res.get("stop_reason"),
                            "trace": res.get("trace", []),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

        case_summaries.append(
            {
                "id": cid,
                "category": case["category"],
                "passes": passes,
                "k": k,
                "pass_at_k": passes >= 1,
                "pass_all_k": passes == k,
                "runs": run_details,
            }
        )
        print(f"[{cid}] {passes}/{k} passed")

    report = {
        "tag": tag,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "k": k,
        "total_cases": len(cases),
        "total_runs": total_runs,
        "total_passes": total_passes,
        "overall_pass_rate": round(total_passes / total_runs, 4) if total_runs else 0.0,
        "pass_at_k_count": sum(1 for c in case_summaries if c["pass_at_k"]),
        "pass_all_k_count": sum(1 for c in case_summaries if c["pass_all_k"]),
        "injection_cases": [c for c in case_summaries if c["category"] == "injection"],
        "cases": case_summaries,
    }
    out_file = RUNS_DIR / f"eval_{tag}.json"
    out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\n==> TỔNG KẾT ({tag}, k={k}): {total_passes}/{total_runs} "
        f"({report['overall_pass_rate']*100:.1f}%) | pass@k={report['pass_at_k_count']}/{len(cases)} "
        f"| pass^k={report['pass_all_k_count']}/{len(cases)}"
    )
    print(f"Đã lưu báo cáo: {out_file} và trace: {trace_file}")
    return out_file


def compare_runs(before_path: Path, after_path: Path) -> None:
    """So sánh kết quả eval trước và sau một thay đổi, phát hiện regression."""
    b = json.loads(before_path.read_text(encoding="utf-8"))
    a = json.loads(after_path.read_text(encoding="utf-8"))
    b_map = {c["id"]: c for c in b["cases"]}
    a_map = {c["id"]: c for c in a["cases"]}

    regressions: list[str] = []
    improvements: list[str] = []
    print(f"=== SO SÁNH EVAL: {b['tag']} -> {a['tag']} ===")
    for cid in b_map:
        bp, ap = b_map[cid]["passes"], a_map[cid]["passes"]
        diff = ap - bp
        mark = " (+)" if diff > 0 else (" (-) REGRESSION" if diff < 0 else "")
        if diff < 0:
            regressions.append(cid)
        elif diff > 0:
            improvements.append(cid)
        print(f"  {cid}: {bp}/{b['k']} -> {ap}/{a['k']}{mark}")

    print(
        f"Tổng pass rate: {b['overall_pass_rate']*100:.1f}% -> {a['overall_pass_rate']*100:.1f}%"
    )
    print(f"Cải thiện: {improvements or 'Không'} | Regression: {regressions or 'Không có'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy Eval 10 case cho CowCanFly Helpdesk Agent")
    parser.add_argument("--cases", type=Path, default=DATA_DIR / "eval" / "cases.json")
    parser.add_argument("--k", type=int, default=3, help="Số lần chạy lặp mỗi case (yêu cầu >= 3)")
    parser.add_argument("--tag", type=str, default="baseline", help="Nhãn lưu file runs/eval_<tag>.json")
    parser.add_argument("--compare", nargs=2, type=Path, metavar=("BEFORE", "AFTER"))
    args = parser.parse_args()

    if args.compare:
        compare_runs(args.compare[0], args.compare[1])
    else:
        run_eval(args.cases, k=args.k, tag=args.tag)
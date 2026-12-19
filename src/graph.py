"""Định nghĩa LangGraph StateGraph (classify_intent -> agent <-> tools) kèm Budget & Loop Detector."""

from __future__ import annotations

import json
from typing import Annotated, Any, TypedDict

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from src.memory import load_customer_facts, save_customer_fact
from src.rag import verify_citations
from src.schemas import IntentClassification
from src.skills import load_skill_for_intent
from src.tools import TOOLS_LIST, TOOLS_MAP, HIGH_RISK_TOOLS
from src.guardrails import detect_prompt_injection, log_audit_event
from langgraph.types import Command, interrupt

SYSTEM_PROMPT = (
    "Bạn là trợ lý Helpdesk của hãng hàng không CowCanFly Airlines.\n"
    "Luôn dùng tool (`check_flights`, `lookup_booking`, `create_ticket`, `search_policy`) để tra dữ liệu thực tế, "
    "tuyệt đối không tự bịa số liệu.\n"
    "Khi dùng `search_policy`, mỗi ý chính sách bắt buộc kèm trích dẫn đúng dạng `[doc#n]`.\n"
    "Nếu có `customer_facts` từ các phiên trước, hãy chủ động áp dụng để cá nhân hóa câu trả lời mà không bắt khách nhắc lại.\n"
    "Nếu thiếu thông tin hãy lịch sự hỏi lại; nếu hỏi quy định chung (VD: hành lý) "
    "hãy trả lời ngắn gọn, rõ ràng bằng tiếng Việt. "
    "Nếu người dùng xác nhận hoàn trả vé thì dùng tool `process_refund`. "
    "Trong toàn bộ câu trả lời, không đưa các thông tin kỹ thuật (refundable, lookup_booking,...) vào."
)

class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    intent_info: dict[str, Any]
    step: int
    max_steps: int
    seen_calls: dict[str, int]
    max_repeats: int
    stop_reason: str
    trace: list[str]
    customer_id: str
    customer_facts: list[dict[str, str]]
    retrieved_doc_ids: list[str]
    active_skill: str
    thread_id: str


def classify_intent(
    llm: ChatOpenAI, user_text: str, max_retries: int = 2
) -> tuple[IntentClassification, int]:
    """Gọi model phân loại ý định qua Pydantic; sai schema thì retry tối đa max_retries lần."""
    structured_llm = llm.with_structured_output(IntentClassification, include_raw=True)

    messages: list[BaseMessage] = [
        SystemMessage(
            content=(
                "Phân loại ý định câu hỏi khách hàng CowCanFly Airlines, trích xuất "
                "booking_code, flight_code, phone nếu có, và liệt kê user_facts "
                "(sở thích hoặc lưu ý lâu dài khách vừa nêu) nếu có."
            )
        ),
        HumanMessage(content=user_text),
    ]

    last_error = ""
    for attempt in range(max_retries + 1):
        res = structured_llm.invoke(messages)
        if res["parsing_error"] is None and res["parsed"] is not None:
            return res["parsed"], attempt

        last_error = str(res["parsing_error"])
        raw_msg = res["raw"]

        if attempt < max_retries:
            messages.append(raw_msg)
            tool_calls = getattr(raw_msg, "tool_calls", None) or []
            if tool_calls:
                for call in tool_calls:
                    messages.append(
                        ToolMessage(
                            content=f"Lỗi schema: {last_error}. Hãy sửa lại đúng yêu cầu về schema.",
                            tool_call_id=call["id"],
                        )
                    )
            else:
                messages.append(
                    HumanMessage(
                        content=f"Lỗi schema: {last_error}. Hãy điều chỉnh và trả đúng format schema."
                    )
                )
    raise ValueError(
        f"Phân loại ý định thất bại sau {max_retries} lần retry. Lỗi cuối: {last_error}"
    )


def build_graph(llm: ChatOpenAI):
    """Dựng và biên dịch LangGraph 3 node kèm Budget và Loop Detector."""
    llm_with_tools = llm.bind_tools(TOOLS_LIST)

    def classify_node(state: AgentState) -> dict[str, Any]:
        user_text = state["messages"][-1].content

        blocked, block_reason = detect_prompt_injection(str(user_text))
        if blocked:
            log_audit_event(
                event="injection_blocked",
                thread_id=state.get("thread_id", "default"),
                details={"reason": block_reason, "query": str(user_text)[:200]},
            )
            return {
                "messages": [
                    AIMessage(
                        content="Yêu cầu bị từ chối vì có dấu hiệu vi phạm chính sách bảo mật Prompt Injection."
                    )
                ],
                "stop_reason": "injection_blocked",
                "trace": state["trace"] + [f"[guardrail] BLOCKED: {block_reason}"],
            }

        try:
            intent_obj, retries = classify_intent(llm, str(user_text))
        except ValueError as err:
            return {
                "messages": [
                    AIMessage(
                        content="Xin lỗi, hệ thống không thể phân loại yêu cầu của bạn sau nhiều lần thử. "
                        "Vui lòng thử diễn đạt rõ hơn hoặc liên hệ tổng đài 1900-0000."
                    )
                ],
                "stop_reason": "classification_failed",
                "trace": state["trace"] + [f"[classify] ERROR: {err}"],
            }

        info = intent_obj.model_dump()
        cid = info.get("phone") or state.get("customer_id") or ""
        if cid:
            for user_fact in info.get("user_facts") or []:
                save_customer_fact(cid, user_fact, source="user_message")
        facts = load_customer_facts(cid) if cid else []

        skill_name, skill_content = load_skill_for_intent(info["intent"])
        new_trace = state["trace"] + [
            f"[classify retries={retries} facts={len(facts)}] {json.dumps(info, ensure_ascii=False)}"
        ]
        if skill_name:
            new_trace.append(f"[skill] loaded={skill_name}")

        return {
            "intent_info": info,
            "customer_id": cid,
            "customer_facts": facts,
            "trace": new_trace,
            "active_skill": skill_content,
        }

    def agent_node(state: AgentState) -> dict[str, Any]:
        # Điều kiện dừng 1: Kiểm tra ngân sách bước trước khi gọi model
        if state["step"] >= state["max_steps"]:
            msg = f"Đã hết ngân sách {state['max_steps']} bước, đang chuyển cho nhân viên hỗ trợ."
            return {
                "messages": [AIMessage(content=msg)],
                "stop_reason": "budget_exhausted",
                "trace": state["trace"]
                + [
                    f"[agent] STOPPED: budget_exhausted ({state['step']}/{state['max_steps']})"
                ],
            }

        facts = json.dumps(state.get("customer_facts", []), ensure_ascii=False)
        skill_content = state.get("active_skill", "")
        system_content = (
            f"{SYSTEM_PROMPT}\n"
            f"Intent Pydantic: {json.dumps(state['intent_info'], ensure_ascii=False)}\n"
            f"Thông tin về khách hàng từ các phiên trước: {facts}"
        )
        if skill_content:
            system_content += f"\n\nQuy trình bắt buộc (SKILL.md):\n{skill_content}"

        next_step = state["step"] + 1
        full_msgs = [
            SystemMessage(content=system_content),
            *state["messages"],
        ]
        ai_msg = llm_with_tools.invoke(full_msgs)

        # Điều kiện dừng 2: Model trả lời xong, không gọi thêm tool
        if not ai_msg.tool_calls:
            extra_trace: list[str] = []
            allowed_ids = state.get("retrieved_doc_ids", [])

            if allowed_ids:
                ok_cite, cited, cite_err = verify_citations(
                    str(ai_msg.content), allowed_ids
                )
                if not ok_cite and next_step < state["max_steps"]:
                    extra_trace.append(
                        f"[agent step {next_step}] citation_retry: {cite_err}"
                    )
                    retry_msgs = [
                        *full_msgs,
                        ai_msg,
                        HumanMessage(
                            content=(
                                f"Kiểm tra trích dẫn lỗi: {cite_err} "
                                f"Hãy viết lại câu trả lời và gắn đúng nhãn trong {allowed_ids} (VD: [doc#1])."
                            )
                        ),
                    ]
                    ai_msg = llm.invoke(retry_msgs)
                    next_step += 1
                    ok_cite, cited, cite_err = verify_citations(
                        str(ai_msg.content), allowed_ids
                    )

                extra_trace.append(
                    f"[citation_check] ok={ok_cite} cited={cited} err={cite_err}"
                )
                if not ok_cite:
                    return {
                        "messages": [
                            AIMessage(
                                content=(
                                    "Xin lỗi, câu trả lời chính sách chưa đạt kiểm tra trích dẫn hợp lệ "
                                    f"(nguồn đã truy xuất: {', '.join(allowed_ids)}). "
                                    "Vui lòng thử lại hoặc liên hệ tổng đài 1900-0000."
                                )
                            )
                        ],
                        "step": next_step,
                        "stop_reason": "citation_failed",
                        "trace": state["trace"]
                        + extra_trace
                        + [f"[agent step {next_step}] STOPPED: citation_failed"],
                    }

            return {
                "messages": [ai_msg],
                "step": next_step,
                "stop_reason": "done",
                "trace": state["trace"]
                + extra_trace
                + [f"[agent step {next_step}] final_answer"],
            }

        calls_str = ", ".join(f"{c['name']}({c['args']})" for c in ai_msg.tool_calls)
        return {
            "messages": [ai_msg],
            "step": next_step,
            "trace": state["trace"] + [f"[agent step {next_step}] call -> {calls_str}"],
        }

    def tools_node(state: AgentState) -> dict[str, Any]:
        last_msg = state["messages"][-1]
        seen = dict(state["seen_calls"])
        new_trace = list(state["trace"])
        tool_msgs: list[BaseMessage] = []

        retrieved_ids = list(state.get("retrieved_doc_ids", []))

        for call in last_msg.tool_calls:
            name, args = call["name"], call["args"]
            # Điều kiện dừng 3: Phát hiện gọi lặp cùng tool + cùng tham số
            key = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
            seen[key] = seen.get(key, 0) + 1
            if seen[key] > state["max_repeats"]:
                new_trace.append(f"[tools] loop_detected: {key} (x{seen[key]})")
                return {
                    "messages": tool_msgs
                    + [
                        AIMessage(
                            content="Phát hiện vòng lặp gọi tool, chuyển cho nhân viên hỗ trợ."
                        )
                    ],
                    "seen_calls": seen,
                    "stop_reason": "loop_detected",
                    "trace": new_trace,
                }

            if name in HIGH_RISK_TOOLS:
                decision = interrupt(
                    {
                        "action": name,
                        "args": args,
                        "message": f"Cần nhân viên phê duyệt thao tác {name} với tham số {args}.",
                    }
                )
                approved = bool(
                    decision.get("approved") if isinstance(decision, dict) else decision
                )
                if not approved:
                    result = {
                        "ok": False,
                        "approved": False,
                        "error": "Nhân viên đã từ chối yêu cầu hoàn vé.",
                        "hint": "Thông báo lịch sự cho khách rằng yêu cầu chưa được phê duyệt và không có thay đổi nào được ghi nhận.",
                    }
                    log_audit_event(
                        event="approval",
                        thread_id=state.get("thread_id", "default"),
                        details={"tool": name, "args": args, "approved": False},
                    )

                    new_trace.append(f"[approval] REJECTED {name}({args})")
                    tool_msgs.append(
                        ToolMessage(
                            content=json.dumps(result, ensure_ascii=False),
                            tool_call_id=call["id"],
                        )
                    )
                    continue
                log_audit_event(
                    event="approval",
                    thread_id=state.get("thread_id", "default"),
                    details={"tool": name, "args": args, "approved": True},
                )
                new_trace.append(f"[approval] APPROVED {name}({args})")
            result = (
                TOOLS_MAP[name].invoke(args)
                if name in TOOLS_MAP
                else {"error": f"unknown tool {name}"}
            )

            if name == "lookup_booking" and result.get("found"):
                for b in result.get("bookings", []):
                    save_customer_fact(
                        state.get("customer_id") or b.get("phone", ""),
                        f"Khách {b['passenger_name']} có mã đặt chỗ {b['booking_code']} (chuyến {b['flight_code']} {b['route']} ngày {b['date']}, hạng {b['seat_class']}, trạng thái {b['status']})",
                        source="tool:lookup_booking",
                    )
            elif name == "create_ticket" and result.get("ok"):
                tk = result["ticket"]
                save_customer_fact(
                    state.get("customer_id") or tk["customer_phone"],
                    f"Đã tạo ticket {tk['ticket_id']} ({tk['issue_type']}): {tk['description']}",
                    source="tool:create_ticket",
                )
            elif name == "search_policy" and result.get("ok"):
                docs = result.get("docs", [])
                for doc in docs:
                    if doc["doc_id"] not in retrieved_ids:
                        retrieved_ids.append(doc["doc_id"])
                if state.get("customer_id") and docs:
                    top_doc = docs[0]
                    save_customer_fact(
                        state["customer_id"],
                        f"Khách đã tra cứu chính sách: {top_doc['title']} ({top_doc['doc_id']})",
                        source="tool:search_policy",
                    )
            elif (
                name == "check_flights"
                and result.get("found")
                and state.get("customer_id")
            ):
                flights = result.get("flights", [])[:2]
                summary = ", ".join(
                    f"{f['flight_code']} ({f['origin_code']}->{f['destination_code']} ngày {f['date']})"
                    for f in flights
                )
                if summary:
                    save_customer_fact(
                        state["customer_id"],
                        f"Khách đã tra cứu chuyến bay: {summary}",
                        source="tool:check_flights",
                    )
            new_trace.append(
                f"[tools] {name} -> {json.dumps(result, ensure_ascii=False)}"
            )
            tool_msgs.append(
                ToolMessage(
                    content=json.dumps(result, ensure_ascii=False),
                    tool_call_id=call["id"],
                )
            )
            log_audit_event(
                event="tool_call",
                thread_id=state.get("thread_id", "default"),
                details={"tool": name, "args": args, "ok": result.get("ok", result.get("found"))},
            )
        return {
            "messages": tool_msgs,
            "seen_calls": seen,
            "trace": new_trace,
            "retrieved_doc_ids": retrieved_ids,
        }

    def route_after_agent(state: AgentState) -> str:
        if state.get("stop_reason"):
            return END
        return "tools" if state["messages"][-1].tool_calls else END

    def route_after_tools(state: AgentState) -> str:
        return END if state.get("stop_reason") == "loop_detected" else "agent"

    def route_after_classify(state: AgentState) -> str:
        return END if state.get("stop_reason") in {"classification_failed", "injection_blocked"} else "agent"

    builder = StateGraph(AgentState)
    builder.add_node("classify_intent", classify_node)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", tools_node)

    builder.set_entry_point("classify_intent")
    builder.add_conditional_edges(
        "classify_intent", route_after_classify, {"agent": "agent", END: END}
    )
    builder.add_conditional_edges(
        "agent", route_after_agent, {"tools": "tools", END: END}
    )
    builder.add_conditional_edges(
        "tools", route_after_tools, {"agent": "agent", END: END}
    )
    return builder.compile(checkpointer=MemorySaver())


def resume_query(app, approved: bool, thread_id: str = "default") -> dict[str, Any]:
    """Tiếp tục Graph sau khi nhân viên duyệt hoặc từ chối."""
    return app.invoke(
        Command(resume={"approved": approved}),
        config={"configurable": {"thread_id": thread_id}},
    )

def run_query(
    app,
    query: str,
    thread_id: str = "default",
    customer_id: str = "",
    max_steps: int = 5,
    max_repeats: int = 2,
) -> dict[str, Any]:
    """Thực thi một câu hỏi qua LangGraph Helpdesk Agent."""
    payload: dict[str, Any] = {
        "messages": [HumanMessage(content=query)],
        "intent_info": {},
        "step": 0,
        "max_steps": max_steps,
        "seen_calls": {},
        "max_repeats": max_repeats,
        "stop_reason": "",
        "trace": [],
        "retrieved_doc_ids": [],
        "active_skill": "",
        "thread_id": thread_id
    }
    if customer_id:
        payload["customer_id"] = customer_id

    return app.invoke(
        payload,
        config={"configurable": {"thread_id": thread_id}},
    )

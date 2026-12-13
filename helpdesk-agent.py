# Lab 1: Vietnam Airlines Helpdesk Agent
import json
from pathlib import Path
from dotenv import load_dotenv
import os
from pydantic import BaseModel, Field
from typing import Literal, Optional, Annotated, Any, TypedDict
from langchain_openai import ChatOpenAI
from langchain_core.tools import tool
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages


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
    max_tokens=1500,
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
    structured_llm = llm.with_structured_output(IntentClassification)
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

TOOLS_LIST = [lookup_booking, check_flights]
TOOLS_MAP = {t.name: t for t in TOOLS_LIST}
llm_with_tools = llm.bind_tools(TOOLS_LIST)

SYSTEM_PROMPT = (
    """Bạn là trợ lý Helpdesk của hãng Vietnam Airlines. 
    Luôn dùng tool để tra dữ liệu chuyến bay/đặt chỗ, không tự bịa số liệu.
    Nếu thiếu thông tin hãy hỏi lại; nếu hỏi quy định chung (VD: hành lý) hãy trả lời ngắn gọn."""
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

def classify_node(state: AgentState) -> dict:
    user_text = state["messages"][-1].content
    intent_object = classify_intent(str(user_text))
    info = intent_object.model_dump()
    return {
        "intent_info": info,
        "trace": state["trace"] + [f"[classify] {json.dumps(info, ensure_ascii=False)}"],
    }

def agent_node(state: AgentState) -> dict:
    if state["step"] >= state["max_steps"]:
        msg = f"Đã hết ngân sách {state['max_steps']} bước, đang chuyển cho nhân viên hỗ trợ."
        return {
            "messages": [AIMessage(content=msg)],
            "stop_reason": "budget_exhausted",
            "trace": state["trace"] + [f"[agent] STOPPED: budget_exhausted ({state['step']}/{state['max_steps']})"],
        }

    next_step = state["step"] + 1
    full_msgs = [
        SystemMessage(content=f"{SYSTEM_PROMPT}\nIntent Pydantic: {json.dumps(state['intent_info'], ensure_ascii=False)}"),
        *state["messages"],
    ]
    ai_msg = llm_with_tools.invoke(full_msgs)

    if not ai_msg.tool_calls:
        return {
            "messages": [ai_msg],
            "step": next_step,
            "stop_reason": "done",
            "trace": state["trace"] + [f"[agent step {next_step}] final_answer"],
        }
    
    calls_str = ", ".join(f"{c['name']}({c['args']})" for c in ai_msg.tool_calls)
    return {
        "messages": [ai_msg],
        "step": next_step,
        "trace": state["trace"] + [f"[agent step {next_step}] call -> {calls_str}"],
    }

def tools_node(state: AgentState) -> dict:
    last_msg = state["messages"][-1]
    seen = dict(state["seen_calls"])
    new_trace = list(state["trace"])
    tool_msgs = []

    for call in last_msg.tool_calls:
        name, args = call["name"], call["args"]
        
        key = f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > state["max_repeats"]:
            new_trace.append(f"[tools] loop_detected: {key} (x{seen[key]})")
            return {
                "messages": tool_msgs + [AIMessage(content="Phát hiện vòng lặp gọi tool, chuyển cho nhân viên hỗ trợ.")],
                "seen_calls": seen,
                "stop_reason": "loop_detected",
                "trace": new_trace,
            }

        result = TOOLS_MAP[name].invoke(args) if name in TOOLS_MAP else {"error": f"unknown tool {name}"}
        new_trace.append(f"[tools] {name} -> {json.dumps(result, ensure_ascii=False)}")
        tool_msgs.append(ToolMessage(content=json.dumps(result, ensure_ascii=False), tool_call_id=call["id"]))

    return {"messages": tool_msgs, "seen_calls": seen, "trace": new_trace}

def route_after_agent(state: AgentState) -> str:
    if state.get("stop_reason"):
        return END
    return "tools" if state["messages"][-1].tool_calls else END

def route_after_tools(state: AgentState) -> str:
    return END if state.get("stop_reason") == "loop_detected" else "agent"

builder = StateGraph(AgentState)
builder.add_node("classify_intent", classify_node)
builder.add_node("agent", agent_node)
builder.add_node("tools", tools_node)

builder.set_entry_point("classify_intent")
builder.add_edge("classify_intent", "agent")
builder.add_conditional_edges("agent", route_after_agent, {"tools": "tools", END: END})
builder.add_conditional_edges("tools", route_after_tools, {"agent": "agent", END: END})
app = builder.compile()

def run_query(query: str, max_steps: int = 5, max_repeats: int = 2) -> dict:
    return app.invoke({
        "messages": [HumanMessage(content=query)],
        "intent_info": {},
        "step": 0,
        "max_steps": max_steps,
        "seen_calls": {},
        "max_repeats": max_repeats,
        "stop_reason": "",
        "trace": [],
    })

if __name__ == "__main__":
    sample_queries = [
        "Tìm chuyến bay từ HCM (SGN) đi Đà Nẵng (DAD) ngày 15/12 buổi sáng và cho biết còn bao nhiêu ghế trống?",
        "Kiểm tra tình trạng vé của tôi với mã đặt chỗ VNA8899.",
        "Hành lý xách tay Vietnam Airlines được mang tối đa bao nhiêu kg?",
    ]

    blocks = []
    for i, q in enumerate(sample_queries, 1):
        res = run_query(q, max_steps=5, max_repeats=2)
        block = (
            f"Câu hỏi {i}: {q}\n"
            f"Intent: {json.dumps(res['intent_info'], ensure_ascii=False)}\n"
            f"Steps: {res['step']}/{res['max_steps']} | Stop reason: {res['stop_reason']}\n"
            f"Trace:\n  " + "\n  ".join(res["trace"]) + "\n"
            f"Trả lời:\n{res['messages'][-1].content}\n"
        )
        blocks.append(block)

    full_output = "\n".join(blocks)
    out_path = Path(__file__).resolve().parent / "runs" / "buoi1.txt"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(full_output, encoding="utf-8")
    print(full_output)
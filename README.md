# Project Helpdesk Agent · CowCanFly Airlines

## 1. Doanh nghiệp hư cấu & 5 loại yêu cầu khách hay gửi
- **Doanh nghiệp:** **CowCanFly Airlines** (dữ liệu nằm trong `data/flights.json`, `data/bookings.json`, `data/tickets.json` và `data/policies/`).
- **Quy mô dữ liệu hiện tại:** **12** chuyến bay (`CCF101`–`CCF502`), **22** đơn đặt chỗ (`CCF8899`, `CCF1001`–`CCF1021`), **7** tài liệu chính sách & FAQ.
- **5 loại yêu cầu phổ biến của khách hàng:**
  1. **Tìm chuyến bay** theo điểm đi/đến (tên thành phố hoặc mã sân bay `SGN`, `DAD`, `HAN`, `PQC`, `CXR`), ngày bay và khung giờ (`search_flight`).
  2. **Kiểm tra giờ bay & số ghế trống** theo mã chuyến bay cụ thể như `CCF101` (`check_flight_status`).
  3. **Tra cứu tình trạng vé / đặt chỗ** theo mã đặt chỗ (`booking_code`) hoặc số điện thoại (`lookup_booking`).
  4. **Yêu cầu thiếu thông tin** — khách muốn tra vé nhưng không cung cấp mã đặt chỗ hoặc số điện thoại (`missing_info`).
  5. **Hỏi ngoài phạm vi tra cứu dữ liệu** — hỏi chính sách hành lý, hoàn/đổi vé, check-in, trẻ em (`general_faq`).

## 2. Schema Pydantic (`src/schemas.py`)
Model `IntentClassification` định nghĩa 4 trường theo ngữ cảnh hàng không:
- `intent`: `Literal["search_flight", "check_flight_status", "lookup_booking", "missing_info", "general_faq"]`
- `booking_code`: `Optional[str]`
- `flight_code`: `Optional[str]`
- `phone`: `Optional[str]`

## 3. Tool & Phân quyền tác dụng phụ (`src/tools.py`)
| Tool | Mức tác dụng phụ | Dữ liệu | Chức năng |
|---|---|---|---|
| `lookup_booking(booking_code, phone)` | Mức 0 (Chỉ đọc) | `data/bookings.json` | Tra cứu thông tin đặt chỗ/vé |
| `check_flights(flight_code, origin, destination, date, time_slot)` | Mức 0 (Chỉ đọc) | `data/flights.json` | Tra cứu chuyến bay, giờ bay và `seats_available` |

*(Các tool ghi ticket mức 1–2 và hoàn/đổi vé có duyệt mức 3 sẽ được bổ sung tiếp.)*

## 4. Kiến trúc vòng lặp LangGraph (`src/graph.py`)
Luồng xử lý gồm 3 node dùng chung `AgentState` (`messages`, `intent_info`, `step`, `max_steps`, `seen_calls`, `max_repeats`, `stop_reason`, `trace`):

```text
START ─► classify_intent ─► agent ──(có tool_calls)──► tools
                              │  ▲                       │
                (done /       │  └──(hợp lệ, quay lại)───┘
                 budget)      ▼                          │
                             END ◄──(loop_detected)──────┘
```

- **Bước phân loại (`classify_intent`)**: Gọi LLM với `with_structured_output(IntentClassification)` để trích xuất `intent`, `booking_code`, `flight_code`, `phone`.
- **Ngân sách bước (`max_steps = 5`)**: Ở đầu node `agent`, kiểm tra `step >= max_steps` trước khi gọi LLM. Nếu hết ngân sách, agent dừng an toàn với `stop_reason = "budget_exhausted"` và chuyển nhân viên hỗ trợ.
- **Bộ phát hiện lặp (`max_repeats = 2`)**: Ở node `tools`, lưu chữ ký `tool_name:{sorted_args}` vào `seen_calls`. Nếu một lời gọi lặp lại vượt quá `max_repeats`, hệ thống ngắt vòng lặp ngay với `stop_reason = "loop_detected"`.

## 5. Chế độ chạy & Câu hỏi gợi ý test
Hàm `help_desk(...)` trong `main.py` hỗ trợ 2 chế độ:
1. **Chế độ mặc định (không truyền tham số):** Tự động chạy 3 câu hỏi mẫu bên dưới và lưu toàn bộ `intent_info`, `step/max_steps`, `stop_reason`, `trace` cùng câu trả lời vào `runs/buoi1.txt`:
   - *"Tìm chuyến bay từ HCM (SGN) đi Đà Nẵng (DAD) ngày 15/12 buổi sáng và cho biết còn bao nhiêu ghế trống?"*
   - *"Kiểm tra tình trạng vé của tôi với mã đặt chỗ CCF8899."*
   - *"Hành lý xách tay CowCanFly Airlines được mang tối đa bao nhiêu kg?"*
2. **Chế độ tương tác (thêm cờ `-i` hoặc `--interactive`):** Chờ người dùng nhập từng câu hỏi trực tiếp trên terminal (gõ `exit` hoặc `quit` để thoát).

### Một số câu hỏi gợi ý để test (phủ cả 5 intent)
- **Tìm chuyến bay (`search_flight`):** *"Có chuyến bay nào từ SGN đi HAN ngày 15/12 không?"*
- **Kiểm tra giờ bay & ghế trống (`check_flight_status`):** *"Chuyến bay CCF101 cất cánh lúc mấy giờ và còn bao nhiêu ghế trống?"*
- **Tra cứu đặt chỗ bằng mã (`lookup_booking`):** *"Kiểm tra giúp tôi vé có mã đặt chỗ CCF1001."*
- **Tra cứu đặt chỗ bằng SĐT (`lookup_booking`):** *"Tra cứu vé đã đặt bằng số điện thoại 0900000003."*
- **Yêu cầu thiếu thông tin (`missing_info`):** *"Kiểm tra tình trạng vé giúp tôi."*
- **Hỏi quy định chung (`general_faq`):** *"Tôi được mang bao nhiêu kg hành lý xách tay khi bay CowCanFly Airlines?"*

## 6. Cấu trúc thư mục & Hướng dẫn chạy
```text
Lab01/
├── data/
│   ├── flights.json        # 12 chuyến bay của CowCanFly Airlines
│   ├── bookings.json       # 22 đơn đặt chỗ khách hàng
│   ├── tickets.json        # Kho ticket hỗ trợ (khởi tạo [])
│   └── policies/           # 7 tài liệu chính sách & FAQ markdown
├── src/
│   ├── __init__.py
│   ├── config.py           # Đường dẫn & khởi tạo LLM từ .env
│   ├── schemas.py          # Pydantic schemas (IntentClassification)
│   ├── data_store.py       # Đọc JSON & chuẩn hóa sân bay/ngày/khung giờ
│   ├── tools.py            # lookup_booking, check_flights
│   ├── graph.py            # LangGraph 3 node + Budget + Loop Detector
│   ├── memory.py           # Cấu hình bộ nhớ của Agent
│   ├── rag.py              # Cấu hình cơ chế RAG đọc chính sách của hãng bay
│   └── guardrails.py       # Cấu hình Guardrails chống injection
├── runs/                   # Output & log chạy mẫu
├── main.py                 # Entrypoint chính (chứa help_desk & CLI)
├── helpdesk-agent.py       # Wrapper tương thích ngược gọi main.py
├── requirements.txt        # Danh sách thư viện Python
├── .env.example            # Mẫu biến môi trường
├── .gitignore              # Loại trừ .env, .venv/, __pycache__/
└── README.md
```

### Cài đặt và chạy
1. Tạo môi trường ảo và cài đặt thư viện:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. Tạo file `.env` từ `.env.example` (đã được loại trừ trong `.gitignore`):
   ```powershell
   Copy-Item .env.example .env
   ```
   Sau đó điền API key của bạn vào `.env`.
3. Chạy chương trình:
   - **Chạy 3 câu hỏi mẫu và lưu vào `runs/buoi1.txt` (không truyền tham số):**
     ```powershell
     .\.venv\Scripts\python.exe main.py
     ```
   - **Chạy chế độ tương tác (nhập câu hỏi từ bàn phím):**
     ```powershell
     .\.venv\Scripts\python.exe main.py -i
     # hoặc:
     .\.venv\Scripts\python.exe main.py --interactive
     ```
   - *(Tuỳ chọn)* Chỉnh ngân sách bước hoặc ngưỡng phát hiện lặp:
     ```powershell
     .\.venv\Scripts\python.exe main.py -i --max-steps 5 --max-repeats 2
     ```

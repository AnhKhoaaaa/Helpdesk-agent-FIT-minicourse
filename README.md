# Lab Buổi 1 · Helpdesk Agent (Vietnam Airlines)

## 1. 5 loại yêu cầu khách hay gửi
- **Doanh nghiệp:** Vietnam Airlines (dữ liệu giả lập trong `data/flights.json` và `data/bookings.json`).
- **5 loại yêu cầu phổ biến của khách hàng:**
  1. **Tìm chuyến bay** theo điểm đi/đến (tên thành phố hoặc mã sân bay `SGN`, `DAD`, `HAN`), ngày bay và khung giờ (tương ứng với intent: `search_flight`).
  2. **Kiểm tra giờ bay & số ghế trống** theo mã chuyến bay cụ thể như `VN120` (tương ứng với intent: `check_flight_status`).
  3. **Tra cứu tình trạng vé / đặt chỗ** theo mã đặt chỗ (`booking_code`) hoặc số điện thoại (tương ứng với intent: `lookup_booking`).
  4. **Yêu cầu thiếu thông tin** — khách muốn tra vé nhưng không cung cấp mã đặt chỗ hoặc số điện thoại (tương ứng với intent: `missing_info`).
  5. **Hỏi ngoài phạm vi tra cứu dữ liệu** — hỏi chính sách hành lý, thủ tục chung (tương ứng với intent: `general_faq`).

## 2. Schema Pydantic
Model `IntentClassification` trong `helpdesk-agent.py` định nghĩa 4 trường theo ngữ cảnh hàng không:
- `intent`: `Literal["search_flight", "check_flight_status", "lookup_booking", "missing_info", "general_faq"]`
- `booking_code`: `Optional[str]`
- `flight_code`: `Optional[str]`
- `phone`: `Optional[str]`

## 3. 2 Tool đọc dữ liệu giả JSON
- `lookup_booking(booking_code, phone)`: đọc `data/bookings.json` (tương ứng tra đơn hàng).
- `check_flights(flight_code, origin, destination, date, time_slot)`: đọc `data/flights.json` để lấy giờ bay và `seats_available` (tương ứng tra tồn kho).

## 4. Kiến trúc vòng lặp LangGraph
```text
START ─► classify_intent ─► agent ──(có tool_calls)──► tools
                              │  ▲                       │
                (done /       │  └──(hợp lệ, quay lại)───┘
                 budget)      ▼                          │
                             END ◄──(loop_detected)──────┘
```

- **Bước phân loại (`classify_intent`)**: Gọi LLM với `with_structured_output(IntentClassification)` để trích xuất `intent`, `booking_code`, `flight_code`, `phone`.
- **Ngân sách bước (`max_steps = 5`, theo `s1_03`)**: Ở đầu node `agent`, kiểm tra `step >= max_steps` trước khi gọi LLM. Nếu hết ngân sách, agent dừng an toàn với `stop_reason = "budget_exhausted"` và chuyển nhân viên hỗ trợ.
- **Bộ phát hiện lặp (`max_repeats = 2`, theo `s1_04`)**: Ở node `tools`, lưu chữ ký `tool_name:{sorted_args}` vào `seen_calls`. Nếu một lời gọi lặp lại vượt quá `max_repeats`, hệ thống ngắt vòng lặp ngay với `stop_reason = "loop_detected"`.

## 5. 3 câu hỏi mẫu & Output (`runs/buoi1.txt`)
Khi chạy `helpdesk-agent.py`, chương trình thực thi 3 câu hỏi mẫu và lưu toàn bộ `intent_info`, `step/max_steps`, `stop_reason`, `trace` cùng câu trả lời vào `runs/buoi1.txt`:
1. *"Tìm chuyến bay từ HCM (SGN) đi Đà Nẵng (DAD) ngày 15/12 buổi sáng và cho biết còn bao nhiêu ghế trống?"*
2. *"Kiểm tra tình trạng vé của tôi với mã đặt chỗ VNA8899."*
3. *"Hành lý xách tay Vietnam Airlines được mang tối đa bao nhiêu kg?"*

## 6. Cấu trúc thư mục & Hướng dẫn chạy
```text
Lab01/
├── data/
│   ├── flights.json       # Dữ liệu chuyến bay giả lập
│   └── bookings.json      # Dữ liệu đặt chỗ giả lập
├── runs/
│   └── buoi1.txt          # Kết quả chạy 3 câu hỏi mẫu
├── helpdesk-agent.py      # Chương trình chính (LangGraph Helpdesk Agent)
├── requirements.txt       # Danh sách thư viện Python
├── .gitignore             # Loại trừ .env, .venv/, __pycache__/
└── README.md
```

### Cài đặt và chạy
1. Tạo môi trường ảo và cài đặt thư viện:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. Cấu hình file `.env` (đã được loại trừ trong `.gitignore`):
   ```env
   FIT-API-KEY=sk-...
   ```
3. Chạy chương trình để sinh output vào `runs/buoi1.txt`:
   ```powershell
   .\.venv\Scripts\python.exe helpdesk-agent.py
   ```



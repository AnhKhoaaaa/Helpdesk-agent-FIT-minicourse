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

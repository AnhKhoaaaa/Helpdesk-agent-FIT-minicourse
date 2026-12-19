---
name: refund_exchange
description: Quy trình xử lý yêu cầu hoàn vé, hủy vé và đổi lịch bay cho khách hàng CowCanFly Airlines.
trigger_intent: refund_exchange
---

# Skill: Xử lý hoàn vé & đổi lịch bay (CowCanFly Airlines)

## 1. Workflow thực hiện
1. **Xác minh đầu vào:**
   - Cần có `booking_code` (VD: `CCF8899`) hoặc `phone` (VD: `0900000001`) và rõ yêu cầu (hoàn vé hay đổi chuyến).
   - Nếu khách chưa cung cấp mã đặt chỗ và SĐT → hỏi lại lịch sự, dừng tại bước này.
2. **Tra cứu dữ liệu thực tế:**
   - Gọi `lookup_booking` để lấy `status`, `seat_class`, `refundable`, `price_vnd`, `flight_code`, `date`, `departure_time`.
   - Nếu khách muốn **đổi chuyến** sang ngày/giờ khác → gọi thêm `check_flights` kiểm tra chuyến mới còn ghế (`seats_available > 0`).
3. **Tra cứu chính sách chính thức:**
   - Gọi `search_policy` với từ khóa `"hoàn vé"` hoặc `"đổi lịch bay"` để lấy đúng mức phí, mốc thời gian và mã `[doc#n]`.
4. **Tính toán & phản hồi:**
   - Báo rõ vé đủ điều kiện hay không, mức phí áp dụng, số tiền dự kiến hoàn (nếu hoàn vé), và bước tiếp theo (chuyển nhân viên phê duyệt trước khi ghi nhận vào hệ thống).
   - **Nếu vé đủ điều kiện hoàn (`status == "confirmed"` và `refundable == true`) và khách đã yêu cầu rõ ràng kèm lý do**, hãy **gọi ngay tool `process_refund(booking_code, reason)`** để kích hoạt bước chờ nhân viên phê duyệt (không chỉ trả lời bằng văn bản suông). Hệ thống sẽ tự tạm dừng trước khi ghi dữ liệu.

## 2. Bước kiểm tra bắt buộc
Trước khi gửi câu trả lời cuối, bạn PHẢI kiểm tra đủ 5 mục sau:
- [ ] Đã đối chiếu `status`: nếu là `checked_in`, `cancelled`, hoặc `refunded` → **từ chối** yêu cầu mới và giải thích rõ kèm nguồn.
- [ ] Đã đối chiếu `refundable` & `seat_class`: hạng `Economy` (`refundable: false`) không được hoàn tiền trừ khi chuyến bay trễ ≥ 4 tiếng hoặc hủy do lỗi hãng.
- [ ] Nếu đổi chuyến, đã kiểm tra chuyến mới không phải `sold_out` (`seats_available > 0`).
- [ ] Mọi con số về phí hoàn/đổi và mốc thời gian đều có trích dẫn `[doc#n]` hợp lệ từ `search_policy`.
- [ ] Tuyệt đối **không** khẳng định giao dịch hoàn tiền đã hoàn tất khi chưa có bước nhân viên phê duyệt.
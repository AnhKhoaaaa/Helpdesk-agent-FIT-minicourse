"""Module chặn Prompt Injection & ghi Audit Log dạng JSONL.

TODO:
- Phát hiện và từ chối an toàn các mẫu Prompt Injection (tiết lộ system prompt, bỏ qua kiểm tra, giả mạo quyền duyệt...).
- Ghi mọi lời gọi Tool và trace từng lượt chạy ra file JSONL trong `runs/`.
"""

# Đối soát hóa đơn và truy vết phiên

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant A as A - Frontend
    participant B as B - Backend
    participant E as E - DB/Storage
    participant C as C - OCR & Extraction
    participant D as D - Matching & Compliance

    User->>A: Nhập tên đăng nhập và mật khẩu
    A->>B: POST /auth/login
    B->>E: Xác minh tài khoản và lưu phiên 8 giờ
    B-->>A: Cookie HttpOnly, actor_id, role
    A->>B: GET /me
    B-->>A: actor_id, role
    User->>A: Chọn invoice.pdf và contract.json
    A->>B: POST /sessions (cookie phiên, multipart)
    B->>B: Auth/RBAC, MIME, kích thước, chữ ký tệp, schema JSON
    break Không đủ quyền hoặc dữ liệu sai
        B-->>A: 401 / 403 / 411 / 413 / 415 / 422
    end
    B->>B: SHA-256 hóa đơn, hợp đồng chuẩn hóa và phiên bản
    B->>E: Tra invoice_sha256, contract_sha256, pipeline_version
    alt Cache Hit
        E-->>B: COMPLETED, kết quả và snapshot_hash mới nhất
        B-->>A: 200 OK, session_id, snapshot_hash, kết quả
    else Phiên trùng đang chạy
        B-->>A: 202 Accepted, session_id cũ, poll_after_ms
    else Cache Miss
        B->>B: Kiểm tra tài liệu, tối đa 30 trang
        break PDF lỗi hoặc vượt giới hạn
            B-->>A: 422 hoặc 504 nếu kiểm tra quá hạn
        end
        B->>E: Kiểm tra lại trong giao dịch, chỉ tạo nếu chưa có
        B->>E: Lưu tệp và phiên QUEUED
        B-->>A: 202 Accepted, session_id, poll_after_ms
    end

    opt Phản hồi 202
        par Worker của phiên
            B->>E: OCR_RUNNING
            loop Tối đa 3 lần, dừng khi thành công
                B->>C: URI, session_id, token dùng một lần
                C-->>B: extraction hoặc lỗi OCR
                opt Lỗi hoặc quá 60 giây
                    B->>E: Ghi attempt và ERR_OCR hoặc ERR_OCR_TIMEOUT
                end
            end
            alt OCR hết lượt
                B->>E: DLQ và FAILED
            else OCR thành công
                B->>E: Lưu extraction, chuyển MATCHING_RUNNING
                loop Tối đa 3 lần, dừng khi thành công
                    B->>D: extraction và hợp đồng của phiên
                    D-->>B: decision, discrepancies hoặc lỗi matching
                    opt Lỗi matching
                        B->>E: Ghi attempt và ERR_MATCHING
                    end
                end
                alt Matching hết lượt
                    B->>E: DLQ và FAILED
                else Matching thành công
                    B->>E: Lưu snapshot_hash, kết quả, ocr_ms, match_ms, total_ms
                    B->>E: COMPLETED
                end
            end
        and Polling của A
            loop Còn xử lý, chờ từ 1.2 đến 2 giây
                A->>B: GET /sessions/{id} (cookie phiên)
                B->>E: Đọc phiên
                B-->>A: Trạng thái, kết quả hoặc error_code
                break Hết 240 giây
                    A-->>User: Dừng polling, cho phép mở lại phiên
                end
            end
        end
    end
    alt FAILED
        A-->>User: Hiện lỗi và nút Thử lại
        User->>A: Thử lại
        A->>B: POST /sessions/{id}/retry (cookie phiên)
        B->>B: Kiểm tra quyền và hash tệp gốc
        B-->>A: 200 nếu có kết quả, 202 nếu cần polling
    else COMPLETED
        A-->>User: KPI và danh sách sai lệch
        User->>A: Chọn sai lệch
        A-->>User: Cuộn tới page_number và tô bbox
        opt Duyệt phiên
            User->>A: Approve / Review / Reject và lý do
            A->>B: POST /sessions/{id}/decision (cookie phiên, actor_id, snapshot_hash, decision, reason)
            B->>B: Xác thực reviewer, giới hạn 16 KiB, kiểm tra JSON và actor_id
            alt Không đủ quyền hoặc sai dữ liệu
                B-->>A: 401 / 403 / 411 / 413 / 415 / 422
            else Đủ quyền
                B->>E: Đọc snapshot hiện tại trong giao dịch ghi
                alt snapshot_hash đã cũ
                    B-->>A: 409 Conflict, yêu cầu tải lại
                else snapshot_hash khớp
                    B->>E: Ghi audit_id, actor_id, thời gian, hash gốc, quyết định, lý do
                    B->>E: Lưu snapshot phiên bản tiếp theo
                    B-->>A: 200 OK, audit_id, version, snapshot_hash mới
                end
            end
        end
        User->>A: Tải JSON hoặc Markdown
        A->>B: GET /sessions/{id}/report (cookie phiên, actor_id, snapshot_hash, format)
        B->>B: Đối chiếu actor_id với phiên đăng nhập
        B->>E: Đọc đúng phiên và snapshot
        B->>E: Ghi export_id, actor_id, snapshot_hash, thời gian UTC, format
        B-->>A: Báo cáo kèm thông tin kiểm toán
        A-->>User: Tải tệp
    end
```

Phiên trùng đã qua kiểm tra trang khi được tạo. Phiên FAILED không được dùng làm cache hit. Worker chỉ khởi chạy một lần cho mỗi phiên. Hết thời gian chờ ở trình duyệt không hủy worker.

DLQ dùng các bản ghi `stage_attempts` có `dead_letter=1`. Quyết định và lượt xuất báo cáo được lưu riêng trong `decision_audit` và `report_audit`. Xuất báo cáo không thay đổi phiên bản.

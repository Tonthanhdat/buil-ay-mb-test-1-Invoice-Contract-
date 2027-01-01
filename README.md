# AI Invoice & Contract Compliance

Đối soát hóa đơn PDF, PNG hoặc JPEG với hợp đồng JSON trước khi thanh toán. Demo dùng dữ liệu giả lập mang mã SOW-37451664. Xem [quy ước làm việc nhóm](CONTRIBUTING.md).

## Chạy thử

Từ thư mục gốc trên Linux với Python 3.12, Node.js 22.12+ hoặc 24, npm, make và curl.

```bash
make setup
make ocr
.venv/bin/python -m apps.api.access demo --role reviewer
make run
```

Trên Windows khi đã cài phụ thuộc, chạy trong PowerShell tại thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -m apps.api.access demo --role reviewer
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1
```

Chạy lệnh tạo tài khoản một lần, nhập và xác nhận mật khẩu từ 12 đến 256 ký tự. Khi nhập, terminal không hiển thị mật khẩu. Những lần sau chỉ chạy lệnh khởi động máy chủ. Tài khoản nằm trong SQLite của thư mục INVOICE_DATA đang dùng. Không có mật khẩu mặc định.

Đăng nhập bằng tên demo và mật khẩu đã chọn. Backend cấp cookie HttpOnly, SameSite Strict trong 8 giờ và thu hồi phiên khi đăng xuất. Giao diện không cần cấu hình INVOICE_TOKENS. Biến này chỉ dùng cho tích hợp API qua Bearer nếu cần.

Tạo tài khoản khác bằng cách thay demo và chọn vai trò viewer (xem và xuất), operator (thêm tải lên và thử lại), reviewer (thêm duyệt). Các tài khoản dùng chung kho phiên.

Mở [dashboard](http://127.0.0.1:8000), nhấn **Chạy mẫu** rồi chọn **PRICE_VARIANCE**. Trang 2 sẽ tô sáng dòng Lotto có đơn giá 36 USD so với 30 USD trong hợp đồng. Thử REVIEW rồi tải JSON để xem cả đề xuất REJECT và lịch sử duyệt. API tương tác ở [/docs](http://127.0.0.1:8000/docs).

- Với PDF có text layer, có thể bỏ qua make ocr. Lệnh này tải eng.traineddata của Tesseract vào data/tessdata. Nếu đặt TESSDATA_PREFIX, thư mục đó phải chứa eng.traineddata.
- Làm UI độc lập bằng `npm --prefix apps/web ci` rồi `npm --prefix apps/web run dev`. Mở [fixture chỉ đọc](http://localhost:5173/?mock). Bỏ ?mock để nối FastAPI cổng 8000 qua Vite proxy.
- Chạy riêng API bằng `.venv/bin/python -m uvicorn apps.api.main:app --reload`. Chỉ dùng một process vì hàng đợi ở bộ nhớ và PyMuPDF xử lý tuần tự.

## Dữ liệu và luồng

[Sơ đồ tuần tự Mermaid cho A và B](SEQUENCE.md)

Xem [hóa đơn](samples/invoice.pdf), [hợp đồng](contracts/v1/fixtures/sow_37451664_contract.json) và [kết quả](contracts/v1/fixtures/mock_session_completed.json).

1. POST /sessions nhận multipart với invoice và contract. Cache đã hoàn tất trả 200 kèm kết quả và snapshot_hash. Phiên mới hoặc đang chạy trả 202 kèm session_id, status và poll_after_ms. Khóa cache gồm invoice_sha256, contract_sha256 sau chuẩn hóa, pipeline_version. Tải lại cùng dữ liệu sẽ dùng lại cả lịch sử duyệt. Phiên FAILED được phép tạo lại.
2. GET /sessions/{sid} trả HTTP 200 khi tìm thấy phiên. UI đọc QUEUED → OCR_RUNNING → MATCHING_RUNNING → COMPLETED hoặc FAILED. FAILED có error_code. Hợp đồng sai bị từ chối ngay với 422 ERR_CONTRACT_INVALID. GET report của phiên lỗi trả 500.
3. Worker nội bộ nhận [Job](contracts/v1/session_request.schema.json) qua Python, đọc file_uri cục bộ. [Extraction](contracts/v1/extraction.schema.json) gồm header, line_items và evidence. Trang bắt đầu từ 1, bbox tính từ góc trái trên. URL ảnh là artifacts.pdf_pages_url cộng /{page_number}.
4. [Kết quả](contracts/v1/session_response.schema.json) dùng Critical → REJECT, chỉ có Warning và có thể kèm Info → REVIEW, còn lại PASS. Giá lệch trong ±2% là Info, đúng giá không sinh cảnh báo. Thuế so sánh sau làm tròn 4 chữ số. Số lượng so từng dòng. Mã và severity ở [error_codes.json](contracts/v1/error_codes.json).
5. POST /sessions/{sid}/decision nhận schema_version "1.0", actor_id từ GET /me, snapshot_hash hiện tại, decision (APPROVE, REVIEW, REJECT) và reason. Nếu gặp 409, tải lại kết quả trước khi duyệt. GET /sessions/{sid}/report?snapshot_hash=... tải JSON, thêm &format=md để tải Markdown. Mỗi lần xuất ghi report_audit với export_id, actor_id từ token, snapshot_hash, thời gian UTC và định dạng. Nếu cung cấp actor_id, giá trị phải khớp token.
6. OCR có giới hạn 60 giây mỗi lần. Mỗi bước OCR và matching có tối đa 3 lần chạy. Lỗi cuối lưu ở stage_attempts với dead_letter=1. POST /sessions/{sid}/retry dùng lại tệp của phiên FAILED. UI tăng khoảng chờ từ 1,2 đến 2 giây và dừng sau 4 phút.

SQLite ở data/app-v1.sqlite gồm sessions, extractions, discrepancies, reviews. Mỗi thư mục data/sessions/{sid}/ chứa input.pdf, contract.json, pages/ và result.json. Đổi nơi lưu bằng INVOICE_DATA. Không commit dữ liệu người dùng.

## Kiểm tra

- `make contracts` so sánh schema, OpenAPI và kiểm tra 3 fixture bằng Pydantic.
- `make test` chạy test API và rule. Test OCR ảnh được bỏ qua nếu chưa tải model.
- `make eval` tạo 30 PDF văn bản từ 10 tình huống và 3 mức khoảng cách cột. Field F1 so từng cặp tên và giá trị, Discrepancy F1 so mã theo ca, Accuracy so quyết định, p50/p95 đo trích xuất kèm render và đối soát. Errors nhóm theo trường hoặc mã sai lệch.
- `make check` chạy cả ba bước và build UI. CI dùng cùng lệnh.

## Phạm vi bản đầu

Parser đọc nhãn tiếng Anh Invoice, Currency, Net, Tax Rate. Mỗi dòng hàng cần có dạng `[SKU] Description qty unit_price line_total`, SKU tùy chọn. Dùng dấu chấm thập phân. Tesseract qua PyMuPDF chạy 200 DPI trên trang không có từ nào. Trang trộn ảnh và text, bảng xuống dòng, tiếng Việt và chứng từ lạ có thể bị bỏ sót. Hàng đợi chạy trong bộ nhớ, chưa có cơ chế tự phục hồi sau khi tắt tiến trình. Chỉ demo cục bộ bằng chứng từ thử nghiệm. Cần kiểm tra thủ công trước khi dùng kết quả cho thanh toán.


## Đơn giá đối soát

Trong bảng VAT, unit_price là Net price, line_total là Net worth và gross_total là Gross worth của cả dòng. Đơn giá sau thuế gross_unit_price được tính bằng gross_total chia cho qty. Kiểm tra phép nhân trước thuế vẫn dùng Net price và Net worth.

Mọi SOW đều đối chiếu Gross worth ÷ Qty với unit_price trong hợp đồng, kể cả khi tệp cũ có price_basis. Không dùng Net price thay thế. Nếu thiếu Gross worth hoặc số lượng không dương, dòng hàng bị từ chối. Bảng đơn giản cần ghi rõ Gross worth hoặc Gross total ở cột cuối. Báo cáo cũ giữ nguyên cơ sở giá tại thời điểm duyệt.

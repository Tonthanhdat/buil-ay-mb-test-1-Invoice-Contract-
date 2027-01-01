# OCR hóa đơn

Điểm nối với API là `services.ocr.extract.extract(pdf, pages, dpi=200)`. Hàm nhận đường dẫn PDF và thư mục ảnh trang, trả dict theo Extraction v1. Worker của API đã chuyển ảnh thành PDF trước khi gọi hàm này.

- Trang có text layer dùng PyMuPDF.
- Trang scan dùng nhánh Flat PP-OCRv6 của modular_pipeline_v2. Một tiến trình riêng tải model một lần cho các trang scan trong cùng tài liệu. paddle_runner.py gọi các hàm load_paddle, result_data và prediction_records của v2.
- adapter.py đổi tọa độ pixel về trang PDF. extract.py gom dòng, chuẩn hóa bbox và đọc các cột description, qty, unit_price, line_total. Phần TableMagic và xuất Excel vẫn nằm trong mã nghiên cứu, chưa chạy trong luồng hóa đơn.
- Chỉ đưa mã và tài liệu v2 vào đây. Dữ liệu VietFinTab, ảnh minh họa, PDF nghiên cứu, kết quả chạy, môi trường và weights nằm ngoài Git. Một số liên kết minh họa trong README nghiên cứu chỉ dùng được ở dự án gốc.

## Chạy từ thư mục gốc của nhóm

```bash
INVOICE_OCR_ENGINE=paddle .venv/bin/python -B -m services.ocr.check
```

Kiểm tra PDF text với fixture, tạo PDF scan hai trang từ mẫu rồi đối chiếu giá, số trang và bbox. Xem services/ocr/.local/check/result.json. Thư mục .local bị Git bỏ qua.

## Cấu hình

Máy hiện tại dùng liên kết .local/runtime tới môi trường Python của v2 gốc. Trên máy khác đặt INVOICE_OCR_PYTHON trỏ tới file Python của môi trường có PaddlePaddle và PaddleOCR 3.8.0 như hướng dẫn trong modular_pipeline_v2/README.md. Đặt INVOICE_OCR_MODELS trỏ tới thư mục chứa PP-OCRv6_medium_det và PP-OCRv6_medium_rec, mặc định ~/.paddlex/official_models. Cần tải sẵn hai model. Chọn CPU mặc định hoặc đặt INVOICE_OCR_DEVICE=gpu:0 nếu có CUDA.

INVOICE_OCR_ENGINE nhận auto (mặc định), paddle hoặc tesseract. Auto dùng Tesseract khi thiếu môi trường hoặc weights Paddle. Chế độ paddle báo lỗi nếu thiếu. Muốn kiểm tra trên UI, khởi động lại backend với biến môi trường đã chọn và dùng hóa đơn scan mới vì API có cache.

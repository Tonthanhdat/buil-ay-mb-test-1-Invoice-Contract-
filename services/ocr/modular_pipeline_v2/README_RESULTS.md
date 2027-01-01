# Kết quả benchmark và ảnh chạy thử trên GPU

## Kết quả OCR trên 1.000 ảnh VietFinTab

Hai nhánh xử lý cùng 48.490 dòng chuẩn của 13 mã doanh nghiệp. Hmean đo khả năng định vị dòng. CER và WER đo lỗi nội dung. TableMagic bật UVDoc nên tọa độ có thể lệch so với nhãn gốc. Các điểm dưới đây chưa đánh giá cấu trúc ô.

| Chỉ số                             |    Flat PP-OCRv6 | TableMagic mặc định |
| ------------------------------------ | ---------------: | ---------------------: |
| Dòng chuẩn                         |           48.490 |                 48.490 |
| Dòng dự đoán                     |           48.386 |                 40.800 |
| Cặp đạt IoU ≥ 0,5                |           47.798 |                  8.807 |
| Precision ↑                         |           98,78% |                 21,59% |
| Recall ↑                            |           98,57% |                 18,16% |
| Hmean ↑                             | **98,68%** |                 19,73% |
| CER trên dòng đã ghép ↓        |            7,46% |                 22,34% |
| WER trên dòng đã ghép ↓        |           37,65% |                 60,89% |
| CER đầu cuối ↓                   |  **8,92%** |                123,05% |
| Dòng khớp hoàn toàn ↑           |           61,84% |                 21,34% |
| Dòng chứa số khớp hoàn toàn ↑ | **87,90%** |                 29,45% |

[Giải thích các chỉ số](README_REPORT.md#5-phương-pháp-đánh-giá) · [Cách chạy benchmark](benchmark/README.md) · [Phân tích lỗi tiếng Việt](README_REPORT.md#63-hạn-chế-hiện-tại)

## Kết quả chạy mẫu trên GPU

[Ảnh FPT](#a-ảnh-bảng-vietfintab) · [PDF 5 trang](#b-pdf-toàn-trang) · [CSV tổng hợp](docs/demo/pdf-regions.csv)

### Minh họa từng bước trên hai đầu vào

Hai lần chạy độc lập trên `gpu:0`. Ảnh FPT là bảng tiếng Việt đã cắt sẵn. PDF là báo cáo tiếng Anh của FPT Online, gồm 5 trang. Hai tài liệu khác nhau, không dùng để so điểm trực tiếp. Bấm vào ảnh để xem chi tiết.

#### A. Ảnh bảng VietFinTab

**A1 · Đầu vào.** Ảnh `FPT_CN_2023_11.jpg` kích thước 1.348 × 1.264 pixel, có 129 dòng chuẩn. Không chạy layout trang. Flat và TableMagic nhận độc lập cùng ảnh gốc.

| Ảnh đầu vào | Các ô do TableMagic dự đoán |
|---|---|
| [![Bảng tài sản FPT hai năm 2023 và 2022](docs/demo/fpt-input.jpg)](docs/demo/fpt-input.jpg) | [![Hộp ô trên ảnh bảng sau tiền xử lý](docs/demo/fpt-cells.jpg)](docs/demo/fpt-cells.jpg) |

**A2 · Flat.** PP-OCRv6 tìm vùng chữ (trái) và đọc nội dung (phải). Quan sát hai cột năm và tên khoản mục. Cả 129 dòng đều ghép được với nhãn ở IoU ≥ 0,5, nhưng chỉ 90 dòng đúng toàn bộ.

[![PP-OCRv6 trên bảng FPT, vùng chữ và nội dung dự đoán](docs/demo/fpt-flat.jpg)](docs/demo/fpt-flat.jpg)

| Nhãn chuẩn | Flat trả về | Nhận xét |
|---|---|---|
| Tại ngày 31 tháng 12 năm | `Ti ngày 31 tháng 12 năm` | Mất chữ ạ |
| Thuyết | `Thuyt` | Mất chữ ế |
| 2023 | `2023` | Đúng cả bốn chữ số |

**A3 · TableMagic.** Từ trái sang phải là ảnh gốc, ảnh sau bước chỉnh hướng và ảnh qua UVDoc. So mép phải của cột 2022 giữa ba ảnh. Đây là ảnh minh họa do PaddleX xuất.

[![Ba trạng thái tiền xử lý bảng FPT](docs/demo/fpt-prep.jpg)](docs/demo/fpt-prep.jpg)

PP-OCRv5 server trả 96 dòng. TableMagic dự đoán 73 hộp ô (hình A1). Một ô có thể chứa nhiều dòng. Trong kết quả OCR dưới đây, tiêu đề năm bên phải xuất hiện dưới dạng `202` thay vì `2022`.

[![Vùng chữ và chuỗi PP-OCRv5 đọc trên bảng FPT](docs/demo/fpt-ocr.jpg)](docs/demo/fpt-ocr.jpg)

**A4 · Kết quả.** [Bảng HTML](docs/demo/fpt-table.html) · [Excel](docs/demo/fpt-table.xlsx) · [Điểm theo từng nhánh](docs/demo/fpt-metrics.json). Điểm sau chỉ dành cho ảnh này. Phép ghép TableMagic dùng tọa độ GT gốc dù đã bật UVDoc.

| Nhánh | Dòng dự đoán | Ghép được / 129 | Hmean | CER trên dòng đã ghép | Dòng đúng trong số đã ghép |
|---|---:|---:|---:|---:|---:|
| Flat | 129 | 129 | 100% | 5,92% | 90/129 |
| TableMagic | 96 | 29 | 25,78% | 25,15% | 10/29 |

Nguồn ảnh và nhãn thuộc [VietFinTabGroup, VietFinTab](https://huggingface.co/datasets/VietFinTabGroup/VietFinTab), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Các hình có khung, chữ và hiệu chỉnh hình học là đầu ra của pipeline.

#### B. PDF toàn trang

**B1 · Render.** [PDF gốc](235b2876_1792976300.pdf) được PyMuPDF render ở 200 DPI. Trang 1 có kích thước 1.654 × 2.339 pixel. So sánh ảnh đầu vào với các vùng do PP-DocLayoutV4 tìm được sau tiền xử lý.

| 01 · Trang gốc | 03 · Layout và nhãn vùng |
|---|---|
| [![Trang 1 báo cáo FPT Online](docs/demo/pdf-input.png)](docs/demo/pdf-input.png) | [![Layout trang 1 gồm tiêu đề, chữ, bảng và dấu](docs/demo/pdf-layout.png)](docs/demo/pdf-layout.png) |

**B2 · Tiền xử lý.** PP-LCNet trả góc 0° cho trang 1. Tắt UVDoc ở cấp trang. [Ảnh so sánh ba trạng thái](docs/demo/pdf-prep.png) chỉ để xem. Code dùng `output_img` của PaddleX làm đầu vào layout, tránh đưa cả ba bản sao của trang vào model. TableMagic vẫn có tiền xử lý riêng trên crop bảng.

**B3–B4 · Layout và cắt vùng.** Trang 1 có 6 vùng. Ba vùng header và một vùng text được đưa sang Flat, một vùng table sang TableMagic. Vùng seal được giữ trong danh sách với trạng thái `unprocessed`. Hộp bảng có tọa độ `[52, 375, 1548, 2177]` pixel và điểm tin cậy 0,9936.

| 04 · Crop bảng từ trang 1 | 05 · Vị trí ô TableMagic dự đoán |
|---|---|
| [![Bảng cắt theo tọa độ layout](docs/demo/pdf-table.png)](docs/demo/pdf-table.png) | [![Các hộp ô trên bảng trang 1](docs/demo/pdf-cells.png)](docs/demo/pdf-cells.png) |

**B5 · OCR bảng và ghép ô.** Nhánh bảng trả 232 dòng OCR và 313 hộp ô trên trang đầu. [Mở kết quả HTML](docs/demo/pdf-table.html) hoặc [Excel trang 1](docs/demo/pdf-1.xlsx).

[![Bảng trang 1 và các dòng chữ PP-OCRv5 đọc được](docs/demo/pdf-ocr.png)](docs/demo/pdf-ocr.png)

Hai hàng dưới đây được trích nguyên thứ tự ô từ HTML. Ở hàng đầu, hai số tiền lọt vào cột mô tả và mã, còn `CURRENT ASSETS` lọt vào cột ghi chú. Hàng kế tiếp đặt mô tả và hai số tiền đúng loại cột. Đây là lý do cần kiểm tra cấu trúc ngoài việc đọc đúng chữ.

| NBR | DESCRIPTION | Code | Note | AS30.09.2026 | AS31.12.2025 |
|---|---|---|---|---|---|
| A- | 774,535,956,233 | 924,591,168,384 | CURRENT ASSETS | 100 | |
| I. | Cash and cash equivalents | 110 | 5 | 72,702,647,854 | 67,780,884,414 |

**B6 · OCR vùng chữ.** PP-OCRv6 đọc được 8 dòng ngoài bảng trên trang 1. Ví dụ vùng header số 3 trả về `Statement of Financial Position`.

| Ảnh cắt từ tiêu đề | Vị trí và kết quả OCR |
|---|---|
| ![Crop dòng tiêu đề](docs/demo/pdf-header.png) | ![PP-OCRv6 đọc tiêu đề](docs/demo/pdf-header-ocr.png) |

**B7 · Ghép theo trang.** Pipeline ghi `07_merged/document.json` và `07_merged/regions.csv` riêng từng trang. [CSV tổng hợp 5 trang](docs/demo/pdf-regions.csv) được tạo thêm cho báo cáo, gồm ID vùng, nhãn, nhánh xử lý, độ tin cậy layout, tọa độ, số dòng và chữ OCR thô. Nhấp số trang để mở Excel của bảng tương ứng.

| Trang | Góc | Vùng | Bảng | Vùng chữ | Vùng giữ nguyên | Dòng ngoài bảng | Dòng trong bảng | Hộp ô |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [1](docs/demo/pdf-1.xlsx) | 0° | 6 | 1 | 4 | 1 | 8 | 232 | 313 |
| [2](docs/demo/pdf-2.xlsx) | 0° | 3 | 1 | 1 | 1 | 3 | 230 | 340 |
| [3](docs/demo/pdf-3.xlsx) | 0° | 9 | 1 | 5 | 3 | 5 | 77 | 108 |
| [4](docs/demo/pdf-4.xlsx) | 0° | 15 | 1 | 11 | 3 | 14 | 167 | 201 |
| [5](docs/demo/pdf-5.xlsx) | 0° | 12 | 1 | 8 | 3 | 13 | 171 | 230 |
| **Tổng** | — | 45 | 5 | 29 | 11 | 43 | 877 | 1192 |

PDF chưa có nhãn đối chiếu. Các con số trên mô tả đầu ra, chưa xác nhận độ chính xác. Cần kiểm tra cột, số tiền và kỳ báo cáo trước khi sử dụng Excel.

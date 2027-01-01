# Modular Pipeline v2

[**Trao đổi với thầy · Câu hỏi nghiên cứu và lệnh demo**](README_MEETING.md)

Đây là phiên bản đang phát triển. Các kết quả và hình minh họa ban đầu được kế thừa từ [v1](../modular_pipeline_v1/README_RESULTS.md). Giữ nguyên output cũ và dùng thư mục mới cho từng lần chạy. Một số manifest cũ lưu đường dẫn tuyệt đối trước khi đổi tên.

[**Kết quả benchmark và ảnh chạy thử**](README_RESULTS.md)

**[Báo cáo thực nghiệm Modular Pipeline](README_REPORT.md)** tổng hợp kiến trúc, 9 công trình đã khảo sát, benchmark 1.000 ảnh VietFinTab và phân tích lỗi theo doanh nghiệp.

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

<details>
<summary>Lệnh chạy lại hai ví dụ và vị trí đầu ra</summary>

Từ thư mục `experiments/modular_pipeline_v2` với venv GPU và dữ liệu FPT đã chuẩn bị, chạy hai lệnh sau. Thư mục có dấu thời gian giúp giữ lại kết quả trước.

```bash
source .venv/bin/activate
export LD_LIBRARY_PATH="/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
out="outputs/demo-$(date +%Y%m%d-%H%M%S)"
python run_pipeline.py data/VietFinTab_FPT/images/FPT/FPT_CN_2023_11.jpg \
  --mode table --device gpu:0 --output-dir "$out/fpt"
python run_pipeline.py 235b2876_1792976300.pdf \
  --mode page --dpi 200 --device gpu:0 --output-dir "$out/pdf"
```

Bản chạy dùng trong báo cáo nằm ở `outputs/demo/fpt/stages/` và `outputs/demo/pdf/stages/pages/page_0001/stages/` đến `page_0005/stages/`. Mỗi luồng có `run_manifest.json` ở thư mục gốc. Các tệp minh họa trong `docs/demo/` là bản lưu của lần chạy này, không tự cập nhật khi chạy lại.

</details>

## Cấu trúc code

`run_pipeline.py` chỉ giữ CLI, kiểm tra đường dẫn/output và điều phối chế độ chạy. Phần xử lý được chia theo trách nhiệm:

```text
run_pipeline.py          # tham số lệnh và điều phối table/page
pipeline/
  constants.py           # định dạng ảnh, nhãn layout và nhóm vùng chữ
  inputs.py              # nạp ảnh, render từng trang PDF
  models.py              # nạp PaddleOCR và cấu hình model
  common.py              # lưu JSON, đọc output Paddle, xử lý bbox/crop
  table.py               # luồng ảnh crop bảng: OCR phẳng và TableMagic
  page.py                # luồng tài liệu: preprocess, layout, crop, OCR/TSR, ghép CSV/JSON
```

Các module chỉ import PaddleOCR khi thực sự chạy inference; vì vậy `--help` và kiểm tra cú pháp hoạt động cả trước khi cài thư viện.

Hai script chẩn đoán cho mẫu VietFinTab:

- `check_outputs.py`: đọc output và annotation, đối chiếu OCR text/bbox, báo CER/exact match, số liệu và danh sách text; không chạy model, không sửa file. Khi kiểm tra TableMagic mặc định có unwarping, script không so IoU với ảnh gốc vì tọa độ có thể ở hệ ảnh đã biến đổi.
- `run_tablemagic_ablation.py`: chạy lại cùng cấu hình TableMagic nhưng tắt riêng unwarping để kiểm tra hiện tượng cắt mép. Kết quả lưu ở thư mục mới, không ghi đè output cũ.

## Mục tiêu và kiến trúc

Dự án này thử hướng OCR phân rã thành các bước có thể quan sát và thay thế độc lập. Luồng chuẩn:

```text
PDF/ảnh → kiểm tra & render trang → tiền xử lý → layout/table detection
       → crop vùng → text detection/recognition + table structure recognition
       → ghép thứ tự đọc/cấu trúc → xuất JSON/HTML/CSV → đánh giá
```

Mỗi bước cần lưu output trung gian (ảnh đã render, hộp tọa độ, confidence, text, cấu trúc bảng) để biết lỗi bắt đầu ở đâu. Điểm mạnh là dễ debug, đo tốc độ và thay một model riêng lẻ. Rủi ro chính là lỗi dây chuyền: vùng bị cắt sai hoặc bảng bị bỏ sót làm hỏng kết quả nhận dạng sau đó.

### Từ nghiên cứu đến thiết kế

Dự án ghép các mô-đun PaddleOCR thành hai luồng. [PP-StructureV3](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/PP-StructureV3.html) là tài liệu tham khảo cho cách chia trang thành vùng. [PP-TableMagic](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/table_recognition_v2.en.md) cung cấp pipeline xử lý bảng. Các paper bên dưới giải thích lựa chọn thiết kế. Dự án chưa tái lập toàn bộ quy trình huấn luyện của một paper.

- **Tách trang thành vùng.** [DocLayNet](https://arxiv.org/abs/2206.01062) gán nhãn từng vùng trên trang để phân biệt bảng, văn bản, tiêu đề và các thành phần khác. Dự án dùng PP-DocLayoutV4 lấy nhãn và hộp vùng, sau đó chuyển vùng bảng và vùng chữ đến hai bộ xử lý riêng. Cách này cho phép kiểm tra bảng bị cắt sai trước khi xem lỗi OCR.
- **Tách tìm chữ khỏi đọc chữ.** [DBNet](https://arxiv.org/abs/1911.08947) học cách phân vùng chữ bằng nhị phân hóa khả vi. [SVTR](https://arxiv.org/abs/2205.00159) khai thác đặc trưng thị giác để đọc chuỗi trong ảnh chữ. Dự án vận dụng cách tách hai nhiệm vụ này để đo riêng vị trí và nội dung, dùng trọng số [PP-OCRv6](https://arxiv.org/abs/2606.13108) cho cả hai bước. DBNet và SVTR là tài liệu phương pháp, chưa chạy độc lập trong benchmark.
- **Dựng bảng theo kiểu trình bày.** Trong [GTE](https://research.ibm.com/publications/global-table-extractor-gte-a-framework-for-joint-table-identification-and-cell-structure-recognition-using-visual-context), GTE-Cell dùng ngữ cảnh và kiểu bảng để chọn bộ phát hiện ô, rồi khai thác quan hệ không gian giữa các ô. Dự án chọn TableMagic vì có cơ chế tương tự cho bảng có và không có đường kẻ. Ví dụ, cùng một số tiền có thể xuất hiện ở hai năm khác nhau. Muốn xác định đúng năm cần giữ vị trí cột và tiêu đề.
- **Tách đánh giá bảng khỏi đánh giá chữ.** [PubTabNet](https://arxiv.org/abs/1911.10683) biểu diễn bảng bằng HTML và so cây bằng TEDS. [GriTS](https://arxiv.org/abs/2203.12555) so sánh lưới ô. Vì vậy dự án lưu cả kết quả cấu trúc và OCR thô để có thể đo riêng hai phần. Bộ chấm hiện tại chỉ dùng OCR theo dòng.

### Hai đường đi của dữ liệu

```mermaid
flowchart TD
    A[PDF hoặc ảnh trang] --> B[Render và chỉnh hướng trang]
    B --> C[PP-DocLayoutV4]
    C --> D{Nhãn vùng}
    D -->|Chữ| E[PP-OCRv6 medium]
    D -->|Bảng| F[TableMagic]
    D -->|Khác| G[Lưu vùng chưa xử lý]
    E --> H[JSON và CSV theo trang]
    F --> H
    G --> H
    I[Ảnh bảng VietFinTab đã crop] --> J[Flat: PP-OCRv6 det rồi rec]
    I --> K[TableMagic]
    K --> L[PP-OCRv5 server det rồi rec]
    K --> M[PP-LCNet chọn kiểu bảng]
    M --> N[SLANeXt và RT-DETR-L]
    L --> O[Ghép chữ với ô và xuất HTML, XLSX]
    N --> O
    J --> P[Hungarian và chấm OCR theo dòng]
    L -->|overall_ocr_res| P
    Q[Nhãn JSON gồm bbox và text] --> P
```

Sơ đồ thể hiện dữ liệu mà các bước sử dụng. Hai nhánh trên cùng ảnh không nhất thiết chạy đồng thời. Benchmark đi thẳng từ ảnh bảng tới hai nhánh, bỏ qua render, layout và crop trang.

### Các giai đoạn trong code

| Bước và mã nguồn | Xử lý và đầu ra | Vì sao chọn cách này |
|---|---|---|
| 1. [run_pipeline.py](run_pipeline.py), [inputs.py](pipeline/inputs.py) | Chọn `page` hoặc `table`. PyMuPDF render từng trang PDF ở DPI được chọn. Ảnh bảng vào thẳng chế độ `table` | Dùng cùng dạng đầu vào ảnh và có thể kiểm tra ảnh gốc của từng bước |
| 2. [page.py](pipeline/page.py) · tiền xử lý | `PP-LCNet_x1_0_doc_ori` dự đoán hướng trang. UVDoc chỉ bật ở cấp trang khi truyền `--unwarp` | Chỉnh trang xoay trước khi tìm vùng. Cho phép giữ nguyên hình học của trang phẳng |
| 3. [page.py](pipeline/page.py), [constants.py](pipeline/constants.py) · layout | `PP-DocLayoutV4` trả nhãn, điểm tin cậy và hộp vùng. Code cắt ảnh, chuyển `table` và `table rotated` sang nhánh bảng, nhãn chữ sang OCR, còn lại ghi `unprocessed` | Lưu được vị trí vùng trên trang đã tiền xử lý và kiểm tra được lỗi phân luồng |
| 4. [table.py](pipeline/table.py), [page.py](pipeline/page.py) · Flat | `PP-OCRv6_medium_det` tìm vùng dòng, `PP-OCRv6_medium_rec` đọc crop thành text và confidence. Tắt chỉnh hướng trang, hướng dòng và unwarping ở bước này | Dùng bản medium làm mốc ưu tiên chất lượng. Giữ tọa độ ảnh đầu vào khi chấm, chưa so với bản tiny/mobile |
| 5. [models.py](pipeline/models.py) · cấu trúc | `TableRecognitionPipelineV2` tắt layout vì đầu vào đã là bảng. `PP-LCNet_x1_0_table_cls` phân loại. Chọn `SLANeXt_wired` hoặc `SLANeXt_wireless` để suy ra cấu trúc, cùng `RT-DETR-L_wired_table_cell_det` hoặc `RT-DETR-L_wireless_table_cell_det` để định vị ô | Hai kiểu bảng cung cấp dấu hiệu biên ô khác nhau. Tách cấu trúc logic và vị trí ô giúp kiểm tra lỗi ghép |
| 6. [models.py](pipeline/models.py) · OCR trong bảng | `PP-OCRv5_server_det` và `PP-OCRv5_server_rec` đọc chữ cho TableMagic. Pipeline kết hợp chữ với cấu trúc và xuất JSON, HTML, XLSX | Giữ cấu hình tham chiếu của nhánh bảng. Thay đổi cả OCR lẫn tiền xử lý nên chưa thể quy chênh lệch điểm cho riêng model nào |
| 7. [page.py](pipeline/page.py), [common.py](pipeline/common.py) · tổng hợp | Lưu dự đoán gốc, ảnh vùng, `document.json` và `regions.csv` cùng đường dẫn kết quả | Truy ngược từ một vùng tới ảnh và dự đoán. Hộp vùng trên trang chưa thay thế được phép đổi tọa độ từng dòng sau UVDoc |
| 8. [run_benchmark.py](benchmark/run_benchmark.py), [evaluate_ocr.py](benchmark/evaluate_ocr.py) | Nạp model một lần cho mỗi nhánh, chạy cùng danh sách ID, lưu manifest và chấm từng ảnh | So hai cấu hình trên cùng dữ liệu, có thể chấm lại từ dự đoán đã lưu |

[check_outputs.py](check_outputs.py) hỗ trợ kiểm tra từng dự đoán. [run_ppstructure.py](run_ppstructure.py) là chương trình riêng để thử PP-StructureV3 hoặc TableMagic. Chưa có kết quả benchmark riêng cho PP-StructureV3.

### Đọc kết quả benchmark

Xem [bảng giải thích chỉ số](README_REPORT.md#5-phương-pháp-đánh-giá) trước khi đối chiếu [kết quả](README_REPORT.md#6-kết-quả-và-phân-tích). Hmean đo mức khớp vị trí. Trong 16.971 dòng Flat đã ghép nhưng đọc sai, 14.606 dòng chứa chữ cái ngoài từ điển của checkpoint. Xem [thống kê tiếng Việt và hạn chế](README_REPORT.md#63-hạn-chế-hiện-tại) cùng [thí nghiệm đề xuất](README_REPORT.md#8-thí-nghiệm-tiếp-theo).

Tài liệu liên quan gồm [PP-StructureV3 modules](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/PP-StructureV3.html), [General OCR / PP-OCRv6](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/OCR.en.md), [TableRecognitionPipelineV2 / PP-TableMagic](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/table_recognition_v2.en.md), [PaddleOCR-VL-1.8 architecture and benchmark](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.en.md).

### Công cụ tham khảo

- **PaddleOCR / PP-StructureV3**: pipeline layout parsing, OCR, nhận dạng bảng và công thức. Đây là lựa chọn khởi đầu phù hợp để có baseline modular thống nhất; ghi rõ phiên bản và cấu hình model vì các phiên bản thay đổi.
- **MinerU**: parser PDF/tài liệu có thể dùng pipeline backend hoặc VLM backend. Có thể đánh giá như một hệ thống parser hoàn chỉnh; nếu nghiên cứu lỗi từng công đoạn, cần xuất/lưu các kết quả trung gian mà backend cung cấp.
- Có thể thay riêng detector/recognizer/table recognizer, nhưng trong thí nghiệm đầu tiên chỉ nên cố định một cấu hình để so sánh công bằng.

## Thử nghiệm đầu tiên trong workspace: PaddleOCR

Với dữ liệu local hiện tại, chọn **PP-TableMagic / `TableRecognitionPipelineV2`** làm điểm chạy đầu tiên vì VietFinTab cung cấp ảnh bảng đã crop, không phải ảnh nguyên trang. Pipeline này trả cấu trúc bảng và OCR theo cell, đồng thời có thể lưu XLSX/HTML/JSON và ảnh visualization. `PP-StructureV3` vẫn là hướng chạy khi có PDF/ảnh nguyên trang; kết quả mặc định của nó không được xem là cùng cấu hình model đã chốt ở sơ đồ nếu chưa khóa cấu hình từng module.

### Cần chuẩn bị gì

- **Runtime**: PaddlePaddle và PaddleOCR bản tương thích; Python hiện có là 3.12, được tài liệu PaddleOCR hỗ trợ. Tạo virtualenv riêng để tránh ảnh hưởng môi trường khác.
- **Thiết bị** trên máy WSL là RTX 3050 Laptop 4 GiB. Chạy thử một mẫu trước khi tăng số lượng.
- **Input**: dùng ảnh bảng VietFinTab cho smoke test, ví dụ `data/VietFinTab_FPT/images/FPT/FPT_CN_2023_5.jpg`; JSON tương ứng có OCR text/bbox. Với đánh giá full-page layout cần PDF/ảnh trang gốc, hiện các bộ local không cung cấp cặp nguồn tương ứng cho VietFinTab.
- **Ground truth**: XML của VietFinTab mô tả boxes của bảng/hàng/cột/ô gộp (tùy mẫu); JSON `contents` có OCR token và bbox nhưng chỉ có 62 mẫu hiện local. XML/JSON hiện tại không tự động tạo thành ground truth đầy đủ cho tất cả module của PP-StructureV3.
- **Output**: lưu prediction nguyên bản JSON, HTML, XLSX và ảnh visualization, cùng model/version/config, thời gian chạy và log vào `outputs/`, tách biệt khỏi `data/`.

### Cài và chạy GPU

`run_pipeline.py`, `benchmark/run_benchmark.py` và `download_models.py` mặc định dùng `gpu:0`. Các lệnh dưới đây dành cho Linux x86_64, Python 3.12 và driver hỗ trợ CUDA 12.6. Chỉ cài một bản Paddle trong mỗi venv. Từ `experiments/modular_pipeline_v2`, với venv đã có PaddleOCR:

```bash
source .venv/bin/activate
export LD_LIBRARY_PATH="/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"  # WSL
python -m pip uninstall -y paddlepaddle
python -m pip install paddlepaddle-gpu==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
python -c "import paddle; print(paddle.set_device('gpu:0')); print(paddle.ones([1]).place)"
python benchmark/run_benchmark.py --dataset data/VietFinTab_benchmark \
  --output-dir "outputs/benchmark/gpu-$(date +%Y%m%d-%H%M%S)" --limit 5 --branches both
```

### Cài và chạy CPU

Tài liệu PaddleOCR hiện hướng dẫn cài PaddlePaddle CPU và nhóm dependency `doc-parser` cho PP-StructureV3. Các lệnh mẫu trong môi trường project:

```bash
cd experiments/modular_pipeline_v2
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install paddlepaddle==3.2.0 \
  -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.venv/bin/python -m pip install 'paddleocr[doc-parser]==3.8.0' pymupdf
```

Chạy mẫu có annotation OCR bằng pipeline lưu output từng bước:

```bash
.venv/bin/python run_pipeline.py \
  ../../data/VietFinTab_FPT/images/FPT/FPT_CN_2023_5.jpg \
  --mode table \
  --device cpu \
  --output-dir outputs/runs/FPT_CN_2023_5
```

Với PDF hoặc ảnh **nguyên trang**, dùng `--mode page`:

```bash
.venv/bin/python run_pipeline.py /path/to/bao-cao.pdf \
  --mode page --dpi 200 --device cpu \
  --output-dir outputs/runs/bao-cao
```

`--mode table` nhận một ảnh crop bảng và lưu riêng OCR văn bản phẳng bằng PP-OCRv6 medium cùng đầu ra TableMagic có cấu trúc ô. `--mode page` chạy render → preprocessing → PP-DocLayoutV4 → crop vùng → OCR vùng chữ/TableMagic vùng bảng → JSON/CSV ghép kết quả. Nhận dạng hướng trang được bật; thêm `--unwarp` để bật UVDoc chỉnh ảnh cong/méo (tốn thêm thời gian CPU). Script nạp các nhóm model lần lượt để hạn chế RAM và in tiến độ theo từng chặng. Model weights tải ở lần chạy đầu. Nếu dùng GPU, cài đúng wheel CUDA theo driver.

Script hiện tạo prediction và intermediate outputs đến bước ghép kết quả. Metric CER/TEDS/GriTS chưa tự chạy: cần đối chiếu ID ảnh và chuẩn hóa ground truth VietFinTab trước để không tính sai; mục “Cách đánh giá” bên dưới mô tả bước nghiên cứu tiếp theo.

### Input và output cụ thể

Input là một file ảnh (`.png`, `.jpg`, `.tif`, `.bmp`, `.webp`) hoặc PDF. PDF được render thành PNG ở DPI đã chọn (mặc định 200). Không truyền folder hoặc batch nhiều file trong một lệnh. Ảnh crop bảng dùng `--mode table`; PDF/ảnh trang đầy đủ dùng `--mode page`.

Ví dụ output cho `--mode table`:

```text
outputs/runs/FPT_CN_2023_5/
  run_manifest.json
  stages/
    01_input/                         # ảnh đầu vào được copy; data nguồn không đổi
    02_ocr_flat/                      # PP-OCRv6 text + boxes + confidence + OCR overlay
    03_table_structure/               # JSON + ảnh + HTML + XLSX TableMagic
```

Với PDF, từng `stages/pages/page_0001/` có `02_preprocess/` (ảnh và góc xoay), `03_layout/` (overlay + JSON boxes/nhãn/confidence), `04_regions/` (crop từng vùng), `05_tables/` (HTML/XLSX/JSON mỗi bảng), `06_text_ocr/` (text/boxes/confidence theo crop), và `07_merged/` (document.json + regions.csv). Ảnh render nằm trong `stages/01_input/rendered_pages/`; PDF nguồn được giữ nguyên tại chỗ.

Mở overlay trong `03_layout` để xem detector khoanh vùng ra sao; đối chiếu crop tại `04_regions`; xem OCR ở `06_text_ocr`; mở HTML/XLSX trong `05_tables` để xem bảng dựng lại. `run_manifest.json` ghi mode, nguồn, số trang/vùng, model, phiên bản thư viện và vị trí các bước. BBox trong CSV là `[xmin, ymin, xmax, ymax]` theo pixel của ảnh đã preprocessing; thứ tự region theo output reading order của PP-DocLayoutV4.

### Có cần API key không?

**Không cần API key, token Hugging Face hay HF CLI.** Script chạy inference local bằng PaddleOCR; cần Internet khi cài package và tải weights lần đầu, nhưng weights công khai được tải từ nguồn Paddle. Nếu máy offline, cần tải weights thủ công rồi cấu hình `model_dir` cho từng module; chưa cần làm việc này để thử pipeline. Paddle hosted/cloud API là phương thức triển khai khác và chỉ cần credentials nếu chọn dịch vụ đó. Không tạo key/API account cho lần thử local này.

### Tải model CPU

Từ thư mục `experiments/modular_pipeline_v2`, sau khi cài PaddlePaddle CPU và PaddleOCR như trên, chạy:

```bash
.venv/bin/python -m pip install -r benchmark/requirements.txt
.venv/bin/python download_models.py --device cpu
```

Script khởi tạo tuần tự OCR, TableMagic, layout và tiền xử lý (gồm UVDoc tùy chọn) để Paddle tải weights. Không chạy inference. Để chạy thử với mẫu từ script khôi phục, dùng ảnh `data/VietFinTab_FPT/images/FPT/FPT_CN_2023_11.jpg` và thư mục output mới.

Nếu đã activate `.venv`, có thể dùng `python -m pip ...` thay cho `.venv/bin/python -m pip ...`; cần bảo đảm `which python` trỏ vào `experiments/modular_pipeline_v2/.venv/bin/python`.

### Cách đánh giá trên dữ liệu đang có

1. **Smoke test (1–5 ảnh):** xác nhận import, tải model, chạy CPU và đọc được JSON/Markdown.
2. **Đánh giá recognition trên 62 mẫu JSON:** khớp prediction với `contents/*.json` theo bbox/token, tính CER và Numeric Exact Match. Trước đó cần đối chiếu tên ảnh–JSON và quy tắc text normalization.
3. **Đánh giá structure trên XML:** chuyển prediction sang cùng biểu diễn row/column/cell rồi so với annotation; trước hết kiểm tra định nghĩa nhãn XML và ô gộp. Không suy ra TEDS chỉ từ số lượng hàng/cột.
4. **Không dùng ảnh bảng crop để kết luận layout trang:** cần thêm ảnh/PDF trang đầy đủ có annotation vùng layout.
5. **Sau smoke test:** mở rộng toàn bộ ảnh phù hợp, chạy từng cấu hình đã khóa và báo cáo metric + runtime; giữ riêng test split theo báo cáo/năm.

Không clone repo PaddleOCR là điều kiện bắt buộc cho inference; chỉ cần clone khi cần sửa code, huấn luyện/export model hoặc theo dõi source development.

## Các bước xây dựng thí nghiệm

1. **Chốt nhiệm vụ và mẫu đầu vào.** Bắt đầu bằng ảnh bảng VietFinTab có XML; sau đó mới thử PDF/ảnh trang. Phân biệt PDF có text layer với scan để không quy lỗi cho OCR khi dữ liệu vốn đã có text.
2. **Lập manifest và split cố định.** Mỗi mẫu lưu ID, đường dẫn ảnh/PDF, công ty, năm, báo cáo, trang/bảng và nguồn nhãn. Chia theo báo cáo hoặc công ty/năm để tránh cùng báo cáo lọt vào train lẫn test.
3. **Xây bộ nạp và chuẩn hóa ảnh.** Render PDF ở DPI cố định, ghi kích thước và transform tọa độ; thử xoay/deskew/denoise như các cấu hình riêng. Không ghi đè ảnh nguồn.
4. **Chạy baseline nguyên trạng.** Chạy PP-StructureV3 hoặc MinerU với mặc định đã khóa phiên bản; lưu JSON/HTML cùng log thời gian, RAM/VRAM, thiết bị và cấu hình.
5. **Lưu kết quả từng module.** Lưu layout boxes, crop ảnh, OCR tokens/boxes, table structure và bảng đầu ra. Kiểm tra thủ công một số lỗi như cắt thiếu viền, đọc nhầm cột, mất dấu âm và nhầm dấu thập phân.
6. **Đánh giá theo thành phần.** Layout/detection: mAP hoặc Hmean theo protocol rõ ràng; OCR: CER/WER; bảng: TEDS, TEDS-Struct và/hoặc GriTS; số liệu: Numeric Exact Match theo quy tắc chuẩn hóa đã công bố. Báo cáo cả end-to-end và chẩn đoán module nếu có ground truth tương ứng.
7. **Làm ablation có kiểm soát.** Thay một thành phần mỗi lần (ví dụ detector hoặc recognizer), chạy cùng split và cùng preprocessing; không sửa threshold dựa trên test set.
8. **Phân tích lỗi và tài nguyên.** Chia lỗi thành bỏ sót vùng, crop, thứ tự đọc, ký tự/dấu tiếng Việt, số/dấu phân cách, cấu trúc/ô gộp. Báo cáo throughput, latency và peak VRAM cùng chất lượng.

## Dataset trong workspace và khả năng dùng

`data` trong project là symlink tới `../../data` ở thư mục workspace, không phải bản sao. Annotation VietFinTab_FPT XML phù hợp thử cấu trúc bảng; JSON OCR chỉ có ở một phần nhỏ. `ocr_annual_financials` hiện là text OCR, thiếu ảnh/PDF nguồn trong bản local đã kiểm tra nên không dùng để tính CER. Bộ vnpdf có 401 mẫu ảnh–text, cần kiểm tra nhãn trước khi dùng làm ground truth.

Trước khi tuyên bố kết quả, tạo một test set tài chính tiếng Việt có ảnh nguồn và annotation người kiểm tra: vùng bảng, cell grid/ô gộp, nội dung từng ô, nhất là số liệu. Các benchmark công khai tổng quát không thay thế đánh giá này.

## Baseline/SOTA tham khảo

- **PaddleOCR 3.x, PP-StructureV3**: modular baseline có tài liệu sử dụng và pipeline rõ ràng. [Tài liệu PP-StructureV3](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/PP-StructureV3.html).
- **MinerU**: parser tài liệu/PDF hỗ trợ pipeline và VLM backend; xem [repository](https://github.com/opendatalab/MinerU) và [technical report](https://arxiv.org/abs/2409.18839). MinerU 2.5 là mốc tham khảo mạnh, nhưng kết quả benchmark do nhóm phát hành công bố cần được xem là kết quả của họ, không mặc nhiên là kết quả trên báo cáo tiếng Việt.
- **PP-StructureV3 vs VLM parsing**: so sánh theo cùng tập test, độ phân giải và điều kiện phần cứng; dùng OmniDocBench để đối chiếu hệ thống tổng quát, nhưng cần test riêng trên tài liệu tài chính Việt Nam.

SOTA thay đổi nhanh. Tại thời điểm cập nhật README (08-12-2026), PaddleOCR thông báo bản 3.8.0 và PaddleOCR-VL-1.8; release notes nêu 97.44% trên OmniDocBench v1.6. Đây là benchmark tài liệu tổng quát và số liệu của nhà phát triển, không chứng minh tốt nhất cho bộ tài chính tiếng Việt. [Official releases](https://github.com/PaddlePaddle/PaddleOCR/releases).

## Cách chạy và quản lý kết quả

Thư mục hiện là scaffold nghiên cứu, chưa cài pipeline riêng và chưa chạy model. Khi triển khai, lưu cấu hình, phiên bản package/model, câu lệnh, logs và output mỗi run trong thư mục kết quả riêng; không ghi output đè lên `../data`.

Nên tạo cấu trúc như sau khi bắt đầu chạy:

```text
modular_pipeline_v2/
  configs/       # cấu hình phiên bản/model
  manifests/     # split và metadata
  outputs/       # kết quả theo run (không phải ground truth)
  reports/       # metric và phân tích lỗi
```

# Báo cáo thực nghiệm OCR bảng trong báo cáo tài chính Việt Nam

**Nhánh Modular Pipeline · Cập nhật ngày 23/12/2026**
[Hướng dẫn hệ thống](README.md) · [Tổng quan nghiên cứu](research/PAPER_REVIEW.md) · [Quy trình benchmark](benchmark/README.md) · [Cách tái lập](#7-tái-lập-kết-quả)

## 1. Câu hỏi nghiên cứu

Khi đọc bảng tài chính tiếng Việt, hệ thống có tìm đúng từng dòng, đọc đúng chữ và số, rồi gán nội dung vào đúng ô hay không? Thí nghiệm hiện tại kiểm tra hai câu hỏi đầu trên ảnh bảng đã cắt sẵn. Câu hỏi thứ ba cần nhãn cấu trúc và nội dung ô.

[Xem hai ví dụ thực tế](#minh-họa-từng-bước-trên-hai-đầu-vào) · [Bảng chỉ số](#5-phương-pháp-đánh-giá) · [Kết quả](#6-kết-quả-và-phân-tích) · [Hạn chế và lỗi tiếng Việt](#63-hạn-chế-hiện-tại) · [Thí nghiệm tiếp theo](#8-thí-nghiệm-tiếp-theo)

## 2. Bài toán và thiết kế hệ thống

Mục tiêu là chuyển PDF hoặc ảnh báo cáo tài chính thành văn bản và bảng có thể kiểm tra, truy ngược từng lỗi về bước xử lý tương ứng. Hệ thống lưu ảnh trung gian, tọa độ, dự đoán JSON và các bản xuất để người dùng đối chiếu.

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

## 3. Các công trình đã khảo sát

Chín công trình dưới đây được tổng hợp trong [bản đọc paper](research/PAPER_REVIEW.md). Cột cuối phân biệt ý tưởng đã áp dụng và phép đo còn thiếu. Các tập dữ liệu quốc tế chỉ dùng làm tài liệu tham khảo trong đợt này.

| Công trình                                                                                                                                                                        | Ý tưởng liên quan                                                                   | Liên hệ với thí nghiệm                                                              |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [GTE và FinTabNet](https://research.ibm.com/publications/global-table-extractor-gte-a-framework-for-joint-table-identification-and-cell-structure-recognition-using-visual-context) | Dùng ngữ cảnh toàn bảng để phát hiện bảng và ô trong tài liệu tài chính | Tách lỗi phân loại kiểu bảng, phát hiện ô và ghép ô khi kiểm tra TableMagic |
| [Image-based Table Recognition / PubTabNet](https://arxiv.org/abs/1911.10683)                                                                                                        | Biểu diễn bảng bằng HTML, so cây bằng TEDS                                        | Đã xuất HTML. Cần chuẩn hóa nhãn trước khi đo TEDS                             |
| [PubTables-1M](https://github.com/microsoft/table-transformer)                                                                                                                       | Chuẩn hóa cấu trúc hàng, cột và ô gộp                                          | Gợi ý chuyển XML VietFinTab thành lưới ô nhất quán                              |
| [GriTS](https://arxiv.org/abs/2203.12555)                                                                                                                                            | So lưới bảng theo cấu trúc, vị trí và nội dung                                 | Đề xuất đo GriTS-Top, Loc, Con tùy nhãn có sẵn                                   |
| [DocLayNet](https://arxiv.org/abs/2206.01062)                                                                                                                                        | Phân tích bố cục trên nhiều loại tài liệu                                      | Cơ sở thiết kế đánh giá riêng cho layout trang                                   |
| [ICDAR 2023 về layout tài liệu doanh nghiệp](https://arxiv.org/abs/2305.14962)                                                                                                   | Kiểm tra độ ổn định khi mẫu trình bày thay đổi                               | Đề xuất giữ riêng doanh nghiệp hoặc năm báo cáo để kiểm thử                |
| [DBNet](https://arxiv.org/abs/1911.08947)                                                                                                                                            | Phát hiện vùng chữ bằng nhị phân hóa khả vi                                    | Cơ sở phân biệt lỗi phát hiện vùng chữ và lỗi đọc chữ                      |
| [SVTR](https://arxiv.org/abs/2205.00159)                                                                                                                                             | Nhận dạng chuỗi ký tự từ đặc trưng thị giác                                  | Gợi ý đánh giá nhận dạng trên crop chuẩn để loại ảnh hưởng detector       |
| [PP-OCRv6](https://arxiv.org/abs/2606.13108)                                                                                                                                         | Họ mô hình OCR nhiều kích thước                                                  | Đã chạy cặp detector và recognizer bản medium làm baseline                        |

Các lựa chọn mô hình và hướng phát triển khác được ghi trong [tổng quan hệ thống và dữ liệu](research/SYSTEM_DATASETS_AND_DIRECTIONS.md). Đợt này dùng trọng số có sẵn, chưa có thí nghiệm huấn luyện lại.

## 4. Dữ liệu và quá trình thực nghiệm

Nguồn chính là [VietFinTab](https://huggingface.co/datasets/VietFinTabGroup/VietFinTab), giấy phép CC BY-NC 4.0. Bộ tải [download_vietfintab.py](benchmark/download_vietfintab.py) đọc metadata và lấy cặp ảnh–JSON có nhãn OCR. Mỗi dòng chuẩn có văn bản và hộp tọa độ. XML cấu trúc không tham gia chấm OCR.

- Tập benchmark có **1.000 ảnh, 48.490 dòng**. Đây là các mẫu có nhãn OCR thuộc split `train`. Chưa có tập kiểm thử độc lập được khóa trước khi thử nghiệm.
- Tập con FPT có 704 ảnh và 704 XML theo danh mục nguồn, trong đó 62 mẫu có JSON OCR. 62 mẫu này đã nằm trong 1.000 ảnh.
- vnpdf (401 cặp ảnh–văn bản theo tài liệu dự án) và OCR Annual Financials (18.231 tệp TXT theo danh mục) phục vụ khảo sát. Không dùng hai nguồn này để tính các điểm bên dưới. Xem [hướng dẫn khôi phục](../../README.md).

**Môi trường GPU** dùng WSL, Python 3.12.3, PaddlePaddle GPU 3.2.0, CUDA runtime 12.6, PaddleOCR và PaddleX 3.8.0 trên RTX 3050 Laptop 4 GiB. Đã kiểm tra tensor trên `gpu:0`, chuyển venv từ CPU sang GPU và cấu hình đường dẫn thư viện WSL. [download_models.py](download_models.py) hỗ trợ nạp lần lượt các nhóm trọng số vào cache.

| Thư mục trong `outputs/`       | Quy mô theo manifest | Mục đích                                                        |
| ---------------------------------- | --------------------: | ------------------------------------------------------------------ |
| `runs/FPT_CN_2023_11`            |                1 ảnh | Kiểm tra đầu ra từng bước, có kết quả của cả hai nhánh |
| `benchmark/vietfintab-smoke`     |            4 ảnh CPU | Kiểm tra luồng ban đầu                                         |
| `benchmark/gpu-check-01`         |            1 ảnh GPU | Xác nhận hai nhánh chạy trên GPU                              |
| `benchmark/vietfintab-smoke-gpu` |            5 ảnh GPU | Kiểm tra lưu và chấm kết quả                                 |
| `benchmark/vietfintab-full-gpu`  |        1.000 ảnh GPU | Nguồn duy nhất cho bảng kết quả chính                        |

Các lần chạy thử có mẫu trùng với lần chạy đầy đủ. Không cộng dồn số mẫu hoặc dùng thời gian chạy thử để suy ra tốc độ GPU.

## 5. Phương pháp đánh giá

[Runner](benchmark/run_benchmark.py) nạp mỗi mô hình một lần, lưu danh sách ảnh, đường dẫn nhãn và dự đoán từng nhánh. [Evaluator](benchmark/evaluate_ocr.py) đọc `rec_texts` và polygon OCR. Với TableMagic, evaluator lấy `overall_ocr_res`, chưa đối chiếu hàng, cột hoặc nội dung trong HTML/XLSX.

### Ghép dòng bằng Hungarian

Mỗi dòng nhãn chuẩn (GT) và dự đoán được biểu diễn bằng một hộp chữ nhật song song với trục ảnh. Hàm `maximize_assignment()` lập phương án ghép một–một có tổng IoU lớn nhất trên toàn ảnh. Sau khi ghép, evaluator giữ những cặp có IoU ≥ 0,5. Bước này chỉ dùng vị trí nên vẫn có thể ghép đúng một dòng đọc sai chữ.

Ví dụ minh họa, GT1 có IoU với P1 và P2 lần lượt là 0,90 và 0,85. GT2 có các giá trị 0,80 và 0,10. Nếu chọn ngay P1 cho GT1 thì tổng chỉ đạt 1,00. Hungarian ghép GT1 với P2 và GT2 với P1, đạt 1,65 và giữ được cả hai cặp sau khi lọc ngưỡng.

### Cách đọc các chỉ số

TP là số cặp đạt ngưỡng, FP là số dự đoán chưa ghép, FN là số dòng chuẩn chưa ghép. Trước khi so chữ, code chuẩn hóa Unicode NFC và khoảng trắng, giữ nguyên dấu và chữ hoa/thường.

| Chỉ số | Cách tính | Câu hỏi cần trả lời |
|---|---|---|
| GT / Pred / Matched | Đếm dòng chuẩn, dòng dự đoán và cặp đạt ngưỡng | Có bao nhiêu dòng để đối chiếu? |
| IoU ↑ | Diện tích giao chia diện tích hợp của hai hộp. Mean bbox IoU lấy trung bình trên các cặp được giữ | Hai hộp chồng lên nhau đến đâu? |
| Precision ↑ | TP / (TP + FP) | Trong các vùng dự đoán, bao nhiêu vùng khớp GT? |
| Recall ↑ | TP / (TP + FN) | Trong các vùng chuẩn, hệ thống tìm lại được bao nhiêu? |
| Hmean ↑ | 2 × Precision × Recall / (Precision + Recall) | Hệ thống cân bằng giữa tìm đủ và tránh dự đoán dư thế nào? |
| CER matched ↓ | Tổng số phép thêm, xóa, thay ký tự tối thiểu trên các dòng đã ghép chia tổng ký tự chuẩn tương ứng | Khi đã tìm đúng dòng, cần sửa bao nhiêu ký tự? |
| WER matched ↓ | Như CER nhưng dùng token tách bằng khoảng trắng | Có bao nhiêu lỗi ở mức token? Một từ tiếng Việt có thể gồm nhiều token |
| CER đầu cuối ↓ | Lỗi ký tự đã ghép cộng mọi ký tự GT bị thiếu và dự đoán dư, chia tổng ký tự GT | Tính cả dòng thiếu và dư thì sai bao nhiêu? Có thể vượt 100% |
| Line exact ↑ | Số dòng khớp toàn bộ nội dung chia số cặp đã ghép | Bao nhiêu dòng đọc đúng hoàn toàn? |
| Numeric-line exact ↑ | Line exact trên các cặp có ít nhất một chữ số trong GT | Bao nhiêu dòng chứa số đúng toàn bộ, kể cả phần chữ, năm và mã thuyết minh? |

**Micro** gộp TP, FP, FN toàn tập trước khi tính Precision, Recall và Hmean. **Macro** tính các chỉ số văn bản và mean bbox IoU trên từng ảnh rồi lấy trung bình, mỗi ảnh có trọng số bằng nhau. Khi mẫu số bằng 0, evaluator ghi 0. Điều này có thể kéo cả tỷ lệ lỗi lẫn tỷ lệ đúng xuống.

## 6. Kết quả và phân tích

Trên **1.000 ảnh bảng VietFinTab của 13 mã doanh nghiệp**, PP-OCRv6 medium ghép được 47.798 trong 48.490 dòng nhãn chuẩn ở ngưỡng IoU 0,5. Hmean đạt **98,68%**, nhưng trung bình mỗi ảnh chỉ **61,84%** dòng đã ghép khớp hoàn toàn về nội dung. Ưu tiên tiếp theo là phân tích lỗi nhận dạng, nhất là các dòng chứa số.

TableMagic đạt Hmean **19,73%** khi so hộp dự đoán với ảnh gốc. Cả 1.000 dự đoán đều bật chỉnh biến dạng ảnh (unwarping), trong khi bộ chấm chưa đưa hộp về hệ tọa độ gốc. Cần kiểm tra lại phép ghép trước khi xếp hạng hai nhánh. **Chưa có điểm chất lượng cấu trúc bảng hoặc độ chính xác giá trị từng ô.**

### 6.1. Kết quả trên cùng 1.000 ảnh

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

**Flat.** Có 692 dòng chuẩn và 588 dòng dự đoán không ghép được. CER tăng 1,46 điểm phần trăm khi tính cả dòng thiếu và dư. Khoảng cách giữa Hmean và tỷ lệ khớp toàn dòng cho thấy cần kiểm tra nội dung các dòng đã định vị đúng. Hmean đo trên hộp OCR cuối cùng, chưa cô lập detector bằng một thí nghiệm riêng.

**Số liệu tài chính.** Trong 29.807 dòng chuẩn chứa số, Flat ghép được 29.378 dòng và đọc đúng toàn bộ 26.226 dòng. Như vậy có 3.152 dòng đã ghép nhưng sai nội dung và 429 dòng chưa ghép. Chỉ 293/1.000 ảnh khớp hết các dòng chứa số đã ghép. Một dòng sai có thể sai ở phần chữ hoặc dấu câu. Muốn đo độ chính xác số tiền cần nhãn giá trị gắn với đúng ô, kỳ báo cáo và đơn vị.

**TableMagic.** Kết quả cho thấy 1.000/1.000 ảnh bật unwarping, còn Flat tắt trên toàn tập. Phép ghép có thể phạt hai lần một dòng đọc đúng nhưng bị dịch vị trí. Đồng thời hai nhánh dùng model OCR khác nhau. Chưa thể tách riêng tác động của UVDoc từ thí nghiệm này.

Để kiểm tra thêm, trong từng ảnh, đếm số lần mỗi chuỗi chuẩn hóa xuất hiện ở cả nhãn và dự đoán, lấy số nhỏ hơn rồi cộng trên toàn tập. Khi bỏ qua vị trí, Flat khớp 30.922 dòng và TableMagic khớp 18.011 dòng trên 48.490 dòng chuẩn. Chênh lệch vẫn còn. Phép kiểm tra này có thể ghép nhầm các chuỗi lặp ở ô khác và chỉ dùng để chẩn đoán.

### 6.2. Flat theo mã doanh nghiệp

Tính lại trung bình các chỉ số theo ảnh trong từng nhóm từ `metrics_per_sample.csv`, dùng mã doanh nghiệp trong `manifest.json`.

| Mã | Ảnh | CER đầu cuối ↓ | Dòng chứa số khớp hoàn toàn ↑ |
| --- | ---: | -----------------: | -----------------------------------: |
| EVF |   85 |             10,78% |                               93,47% |
| FPT |   62 |              8,51% |                               77,76% |
| HAG |   34 |             10,08% |                               88,95% |
| HPG |   51 |              9,71% |                               84,55% |
| MB  |   94 |              8,18% |                               88,01% |
| PVD |  122 |              7,61% |                               90,03% |
| PVS |   99 |              6,76% |                               82,10% |
| SSI |   93 |              9,12% |                               90,76% |
| TPB |   66 |              9,10% |                               95,32% |
| VIN |   77 |             11,22% |                               89,15% |
| VJC |   54 |              6,28% |                               79,84% |
| VNM |   86 |             10,52% |                               89,39% |
| VTB |   77 |              9,30% |                               88,59% |

VJC có CER đầu cuối thấp nhất (6,28%) nhưng chỉ đạt 79,84% ở dòng chứa số. TPB đạt 95,32% ở dòng chứa số dù CER đầu cuối cao hơn (9,10%). Vì vậy, chọn model chỉ theo CER có thể bỏ qua lỗi quan trọng với người đọc báo cáo tài chính. Khác biệt về số mẫu, kiểu bảng và nội dung cần được kiểm tra trước khi suy luận nguyên nhân.

### 6.3. Hạn chế hiện tại

#### Text Detection và Text Recognition khác nhau ở đâu?

**Text Detection** tìm vị trí dòng chữ. **Text Recognition** đọc ảnh dòng đó thành chuỗi ký tự. Một dòng có hộp gần trùng với GT vẫn có thể mất dấu hoặc mất cả nguyên âm. Ba cặp dưới đây được ghép lại từ ảnh `EVF_CN_2023_21` bằng chính evaluator của dự án.

| Nhãn chuẩn | Flat đọc được | IoU | Kết quả |
|---|---|---:|---|
| Tài sản cố | `Tài sn có` | 0,929 | Đúng vị trí, mất `ả` và đọc sai `ố` |
| Quyền sử | `Quyn s` | 0,741 | Đúng vị trí, mất `ề` và `ử` |
| Phần mềm | `Phn mm` | 0,750 | Đúng vị trí, mất `ầ` và `ề` |

Ở ví dụ đầu, Hmean ghi nhận một cặp đúng vị trí, Line exact ghi nhận dòng sai, còn WER tính hai token sai trong ba token. Điều này giải thích vì sao Hmean cao có thể đi cùng WER cao.

#### Giới hạn từ điển ký tự tiếng Việt

PaddleOCR 3.8.0 cho phép chọn `vi` với PP-OCRv6. Runner chỉ định trực tiếp tên model. Để kiểm tra khả năng đọc thực tế, đối chiếu trường `PostProcess.character_dict` trong `~/.paddlex/official_models/<tên model>/inference.yml` với nhãn chuẩn đã chuẩn hóa NFC. Một dòng được đánh dấu nếu có ít nhất một chữ cái (`isalpha()`) không xuất hiện trong tập ký tự của từ điển. Thống kê bao gồm mọi chữ cái, không chỉ tiếng Việt.

| Checkpoint đang dùng | Mục từ điển | Dòng GT có chữ cái ngoài từ điển | Tỷ lệ trên 48.490 dòng |
|---|---:|---:|---:|
| `PP-OCRv6_medium_rec` | 18.708 | 14.706 | 30,33% |
| `PP-OCRv5_server_rec` | 18.383 | 14.895 | 30,72% |

Đếm số lần từng ký tự xuất hiện trong toàn bộ GT và toàn bộ văn bản dự đoán của 1.000 ảnh, kể cả dòng chưa ghép. Đây là tần suất, không phải số lần nhận dạng đúng tại cùng vị trí.

| Ký tự | GT | Flat | TableMagic |
|---|---:|---:|---:|
| ả | 4.155 | 0 | 0 |
| ạ | 2.721 | 0 | 0 |
| ố | 2.650 | 0 | 0 |
| ệ | 2.410 | 0 | 0 |
| ế | 2.341 | 0 | 0 |
| ầ | 1.967 | 0 | 0 |
| ổ | 1.655 | 0 | 0 |
| ợ | 1.602 | 0 | 0 |
| ư | 3.106 | 1.725 | 0 |
| đ | 4.111 | 3.980 | 0 |

**Tác động đến kết quả Flat.** Ghép lại bằng Hungarian ở IoU 0,5, sau đó chia các cặp theo từ điển của recognizer. Bảng này gộp theo dòng (micro), khác cách lấy trung bình theo ảnh của Line exact trong mục 6.1.

| Nhóm dòng GT đã ghép | Tổng | Đọc đúng toàn dòng | Sai | Tỷ lệ đúng |
|---|---:|---:|---:|---:|
| Có chữ cái ngoài từ điển | 14.606 | 0 | 14.606 | 0% |
| Các chữ cái đều có trong từ điển | 33.192 | 30.827 | 2.365 | 92,87% |

**14.606 trong 16.971 dòng sai (86,06%)** chứa chữ cái ngoài từ điển. Trong 14.706 dòng GT thuộc nhóm này có 100 dòng chưa ghép, nên không xuất hiện trong bảng. Đây là cơ sở để ưu tiên thử recognizer khác. Một dòng có thể đồng thời sai dấu, chữ số và khoảng trắng, vì vậy chưa thể dự báo thay recognizer sẽ sửa được 86,06% số dòng sai. Kết luận giới hạn ở hai checkpoint đã kiểm tra.

#### Những giới hạn khác khi diễn giải benchmark

- **Hệ tọa độ và mẫu số.** TableMagic có 84 ảnh không ghép được dòng nào, 380 ảnh không có dòng chứa số đã ghép. Việc gán điểm 0 khi không có mẫu hợp lệ làm sai lệch so sánh macro. Công tắc `--unwarp` của luồng trang không điều khiển bộ tiền xử lý riêng của TableMagic.
- **Giá trị tài chính.** Dòng chứa số có thể sai phần chữ dù số tiền đúng. Dấu ngoặc bị mất cũng có thể làm đổi dấu giá trị. Cần chấm đúng ô, đơn vị và kỳ báo cáo.
- **Phạm vi dữ liệu.** Các ảnh đã được crop từ split train. Chưa đánh giá lỗi tìm bảng trên trang, bảng nhiều trang, doanh nghiệp chưa thấy hay khả năng dựng ô gộp. Mọi kết luận về hiệu quả trên PDF đầy đủ còn cần kiểm chứng.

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

## 7. Tái lập kết quả

Chạy từ `experiments/modular_pipeline_v2/` sau khi [cài môi trường GPU](README.md#cài-và-chạy-gpu). Nếu đã có 1.000 cặp ảnh–JSON thì bỏ qua lệnh tải. Dùng thư mục mới cho mỗi lần chạy.

```bash
source .venv/bin/activate
export LD_LIBRARY_PATH="/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
python benchmark/download_vietfintab.py --output-dir data/VietFinTab_benchmark

run="outputs/benchmark/vietfintab-gpu-$(date +%Y%m%d-%H%M%S)"
python benchmark/run_benchmark.py \
  --dataset data/VietFinTab_benchmark --output-dir "$run" \
  --device gpu:0 --branches both
python benchmark/evaluate_ocr.py --run-dir "$run" --iou 0.5
```

Thêm `--limit 1` vào lệnh chạy benchmark để kiểm tra nhanh. Với lần chạy đầy đủ, kiểm tra cả hai nhánh đều có 1.000 mẫu vì evaluator bỏ qua nhãn hoặc prediction bị thiếu.

Dữ liệu gốc và output nằm ngoài Git. Trên máy thực nghiệm, xem `outputs/benchmark/vietfintab-full-gpu/` để truy vết.

| Tệp hoặc thư mục       | Nội dung                                                                             |
| -------------------------- | ------------------------------------------------------------------------------------- |
| `manifest.json`          | ID ảnh, doanh nghiệp, đường dẫn ảnh và nhãn, thiết bị, thư mục kết quả |
| `flat/`, `tablemagic/` | Dự đoán theo từng ID, gồm `result_01/prediction.json`                          |
| `metrics.json`           | Ngưỡng IoU, phương pháp ghép, tổng hợp và điểm từng ảnh                  |
| `metrics_per_sample.csv` | Hai dòng mỗi ảnh tương ứng hai nhánh, dùng để lọc lỗi                     |

Manifest lưu đường dẫn tuyệt đối trên máy chạy. Khi chuyển máy cần kiểm tra lại đường dẫn nhãn. Lần chạy cũ chưa ghi đầy đủ revision dữ liệu và checksum trọng số. Để so sánh lần sau, giữ cùng danh sách ID, phiên bản dữ liệu, trọng số và cấu hình chấm.

## 8. Thí nghiệm tiếp theo

Các mục dưới đây là đề xuất. Các paper được dẫn đã có trong [bản khảo sát](research/PAPER_REVIEW.md). Các model mới là ứng viên cần thử, chưa có điểm trên tập này.

| Ưu tiên và cơ sở | Thiết kế kiểm chứng | Kết quả cần báo cáo |
|---|---|---|
| 1. Cô lập recognition theo cách đặt bài toán của [SVTR](https://arxiv.org/abs/2205.00159) và [PP-OCRv6](https://arxiv.org/abs/2606.13108) | Cắt cùng ảnh dòng từ hộp GT. Kiểm tra từ điển rồi so PP-OCRv6 medium, `latin_PP-OCRv5_mobile_rec` và [VietOCR](https://github.com/pbcquoc/vietocr). Lặp lại với cùng crop từ detector Flat | CER, WER và Line exact theo nhóm có dấu, không dấu và thuần số. Giữ nhóm chữ ngoài từ điển v6 cố định khi so model |
| 2. Kiểm tra tọa độ theo cấu hình tiền xử lý của [TableMagic](https://github.com/PaddlePaddle/PaddleOCR/blob/main/docs/version3.x/pipeline_usage/table_recognition_v2.en.md) | Dùng [run_tablemagic_ablation.py](run_tablemagic_ablation.py) kiểm tra một ảnh, sau đó mở rộng runner cho cùng 1.000 ảnh. Tắt riêng UVDoc, giữ chỉnh hướng. Kiểm tra ảnh xoay bằng lớp phủ bbox | Số cặp ghép, ảnh không ghép được, Hmean, CER đầu cuối và điểm trên ảnh có mẫu hợp lệ |
| 3. Đo cấu trúc theo [PubTables-1M](https://github.com/microsoft/table-transformer), [PubTabNet](https://arxiv.org/abs/1911.10683) và [GriTS](https://arxiv.org/abs/2203.12555) | Chuẩn hóa XML và HTML thành cùng lưới, kiểm tra thủ công ô trống và ô gộp | TEDS-Struct và GriTS-Top. Chỉ bổ sung GriTS-Loc hoặc Con khi có nhãn vị trí hoặc nội dung phù hợp |
| 4. Ghép chữ vào ô theo quan hệ không gian trong [GTE](https://research.ibm.com/publications/global-table-extractor-gte-a-framework-for-joint-table-identification-and-cell-structure-recognition-using-visual-context) | Giữ cấu trúc TableMagic, thay phần chữ bằng recognizer được chọn ở bước 1. So với cấu hình gốc trên cùng bộ ô tiền tệ được kiểm chứng | Tỷ lệ ô đúng giá trị, dấu âm, đơn vị và cột năm. Tách lỗi đọc số khỏi lỗi gán sai ô |
| 5. Kiểm tra khả năng áp dụng cho báo cáo mới theo [DocLayNet](https://arxiv.org/abs/2206.01062) và [ICDAR Corporate Layout](https://arxiv.org/abs/2305.14962) | Trước khi tinh chỉnh, dành riêng doanh nghiệp hoặc năm cho kiểm thử. Bổ sung PDF có nhãn trang và dùng chung tập với nhánh VLM | Độ chính xác layout, tỷ lệ bỏ sót bảng, chất lượng ô, thời gian mỗi trang và VRAM đỉnh |

**Quyết định ưu tiên.** Giữ detector Flat làm mốc. Thử recognizer trên cùng crop chuẩn trước khi cân nhắc huấn luyện lại. Với TableMagic, xác minh tọa độ trước khi dùng điểm OCR để chọn cấu hình.

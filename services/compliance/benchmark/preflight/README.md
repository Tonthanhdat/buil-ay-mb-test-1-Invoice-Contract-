# Chuẩn bị benchmark bổ sung · v1

Đã khóa trước khi chạy baseline. [Manifest](manifest.json) lưu SHA-256 của đầu vào, nhãn, phân tập, nguồn và engine. [Kết quả gốc](baseline.json) lưu chỉ số chi tiết. Đây là bộ đánh giá bổ sung trong thư mục riêng. Giữ nguyên benchmark chính thức, engine, matcher, ngưỡng, severity, Data Contract và dữ liệu nguồn. Không huấn luyện hoặc chạy scorer cải tiến.

## Phạm vi dữ liệu

| Nguồn | Tính chất | Sử dụng |
|---|---|---|
| WDC | Tin chào bán sản phẩm trên web, nhãn benchmark | Đánh giá cặp và chọn ứng viên trên validation tách cụm |
| Compliance | Tạo tổng hợp trực tiếp theo v1, seed 73517 | 480 ca độc lập với tập phát triển, dùng kiểm tra logic |
| Robustness | Tạo tổng hợp và gây nhiễu có kiểm soát, seed 63191 | 240 nhóm × 10 phiên bản |
| Three-Way | Bộ mô phỏng đã đánh giá trước đây | Chỉ kiểm tra hash, SKU và tên trùng |
| gs, holdout WDC cũ, Abt-Buy | Các mốc và holdout của quy trình trước | Xác minh tính toàn vẹn, không chấm lại |

Không có PO, hóa đơn hoặc OCR thật chưa dùng trong workspace. Compliance độc lập về nguồn, danh mục và nhãn so với train/validation. Đây là holdout tổng hợp do nhóm phát triển tạo và đã đo baseline, không phải xác nhận mù từ bên thứ ba. Không dùng kết quả theo từng ca holdout để chọn tham số.

## Tách thực thể WDC

Dùng hợp 55.594 cặp train và valid sạch của giai đoạn 3. Gộp bắc cầu các cluster có cùng tiêu đề sau NFKC, casefold và chuẩn hóa khoảng trắng, thu được 645 nhóm từ 646 cluster. Đại diện là cluster ID nhỏ nhất nhóm. SHA-256 của `wdc-independent-clusters-v1/<đại diện>` modulo 4 bằng 0 chọn nhóm validation. Xét đồng thời cả hai đầu cặp. Không dùng label hay điểm mô hình để phân chia.

| Tập | Cặp | Dương | Âm | Cluster | Listing |
|---|---:|---:|---:|---:|---:|
| Train | 33.782 | 12.187 | 21.595 | 482 | 4.259 |
| Validation | 6.539 | 4.079 | 2.460 | 164 | 1.440 |
| Nối hai phía | 15.273 | 0 | 15.273 | 646 | 5.356 |

0 giao theo cluster, listing, cặp và tiêu đề giữa hai phần mới. Các cặp nối hai phía được thống kê và băm riêng, không dùng để học hay tính chỉ số validation. Dùng được 72,53% pool. Tỷ lệ dương validation tăng lên 62,38%, do nhiều cặp âm nối hai nhóm. Không so điểm tuyệt đối với split cũ để kết luận cải thiện. Các cụm đã có thể xuất hiện trong những thí nghiệm trước. Phải huấn luyện lại từ đầu khi chuyển sang quy trình này. Không dùng trọng số, grid hoặc chỉ mục train cũ.

**Đầu vào cho lần phát triển sau** là `preflight.freeze.training_only()` trả cặp, tiêu đề và nhãn chỉ thuộc train mới. Không dùng lệnh experiment cũ cho split này. Kiểm thử theo cụm không làm cho gs cũ trở thành tập xác nhận chưa từng thấy.

### Baseline WDC

| Phép đo | Kết quả |
|---|---:|
| TP / FP / FN / TN | 1.311 / 102 / 2.768 / 2.358 |
| Precision / Recall / F1 | 92,78% / 32,14% / 47,74% |
| Accuracy / FMR | 56,11% / 4,15% |
| P50 / P95 cặp | 18,4 / 29,0 µs |
| Top-1 duy nhất / MRR | 76,45% / 0,9394 |
| Precision / recall tự ghép | 93,96% / 48,96% |
| P50 / P95 xếp hạng | 165,1 / 348,7 µs |

Cùng cách đo như benchmark trước. 1.415/1.440 truy vấn có ít nhất hai ứng viên. 25 truy vấn còn lại vẫn tính trong đánh giá cặp. Có 684 lượt tự ghép đúng, 44 chọn sai, 556 REVIEW và 131 từ chối. Chỉ 18 truy vấn thiếu đáp án, 0 ghép nhầm trong nhóm này chưa đủ để kết luận an toàn. Không coi hai chiều của một cặp là quan sát độc lập.

## Holdout compliance tổng hợp

20 kịch bản × 24 ca. Mỗi ca có hợp đồng riêng, nhiều dòng thứ tự xáo trộn. Kiểm tra đủ 13 mã nghiệp vụ v1, biên dung sai ±2%, vượt biên một cent, sai phép nhân, sai lượng, dòng ngoài hợp đồng, thiếu trường, cảnh báo, đồng hạng và nhiều sai lệch đồng thời. Tất cả Contract, Extraction và Issue đi qua model v1. Expected được khai báo độc lập trong đặc tả tình huống. Chỉ doc và contract được truyền vào reconcile.

So đa tập (code, severity, line) trên từng case, tính cả Info. Dòng sai hoặc severity sai tính FP và FN. Khác giao thức Three-Way cũ vốn tách riêng severity. Kết quả 480 TP, 0 FP, 0 FN. Đúng quyết định 480/480 gồm 96 PASS, 192 REVIEW, 192 REJECT. P50/P95 26,3/91,7 µs. Phạm vi hẹp, sạch và theo quy tắc định trước. Điểm tuyệt đối thể hiện tính nhất quán với bộ ca v1.

## Robustness tổng hợp

Mỗi biến thể có 192 dòng thuộc hợp đồng và 48 dòng ngoài hợp đồng. Giữ nguyên sản phẩm nguồn, giá, lượng và nhãn trước nhiễu. Gây nhiễu ở dòng trích xuất. Với SKU sai, mục tiêu là phát hiện lỗi nhận diện sản phẩm nguồn. Không diễn giải sai SKU như thay đổi điều khoản hợp đồng. Mỗi nhóm có 4–10 ứng viên, với biến thể cùng model khác thông số. Không lấy trung bình 2.400 dòng như các mẫu độc lập.

| Tình huống | Tự ghép đúng /192 | Tự ghép sai /240 | REVIEW | Đúng quyết định | P50/P95 µs |
|---|---:|---:|---:|---:|---:|
| Sạch | 192 | 0 | 0 | 100% | 8,9 / 10,9 |
| Thiếu SKU, tên nguyên vẹn | 192 | 0 | 0 | 100% | 96,1 / 135,3 |
| SKU sai không tồn tại | 0 | 0 | 0 | 20% | 9,8 / 12,5 |
| SKU sai trùng mặt hàng khác | 0 | 240 | 0 | 61,25% | 10,0 / 12,1 |
| OCR sai một ký tự model, thiếu SKU | 0 | 0 | 0 | 20% | 87,3 / 122,4 |
| Viết tắt, thiếu SKU | 96 | 0 | 96 | 60% | 82,6 / 126,2 |
| Thiếu thuộc tính phân biệt, thiếu SKU | 0 | 0 | 192 | 20% | 86,2 / 124,5 |
| OCR sai, giữ SKU | 192 | 0 | 0 | 100% | 9,1 / 10,8 |
| Viết tắt, giữ SKU | 192 | 0 | 0 | 100% | 9,1 / 11,0 |
| Thiếu thuộc tính, giữ SKU | 192 | 0 | 0 | 100% | 9,0 / 11,8 |

- SKU sai trùng mã khác gây 192 lựa chọn sai và 48 ghép ngoài hợp đồng. Trong 240 ca, 173 vẫn PASS. Giá giống nhau có thể che lỗi chọn sản phẩm. Đúng quyết định không bảo đảm đúng danh tính.
- Khi mất thuộc tính phân biệt và SKU, chuyển REVIEW cho 192 ca mơ hồ là hành vi thận trọng. Accuracy so với quyết định trước gây nhiễu không phản ánh đầy đủ giá trị của REVIEW.
- Nhiễu OCR là thay một chữ số đầu trong model bằng I, Z hoặc B. Viết tắt và bỏ thuộc tính theo tám mẫu tiếng Việt và Anh. Không phải phân bố lỗi OCR đo từ chứng từ thật. Kết quả với SKU đúng không dự báo chất lượng khi cả mã và mô tả đều hỏng.

## Tái lập

Từ gốc repo với môi trường dự án, ba ZIP WDC, ba file Three-Way và CSV Abt-Buy đã ghim theo [quy trình trước](../PHASE3.md). Lệnh freeze xác minh manifest hiện có và tạo chỉ mục trong `local/preflight/` nếu chưa có. Không tự thay manifest hay ghi đè chỉ mục đã thay đổi.

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest services.compliance.benchmark.preflight.test_preflight tests.test_rules
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.preflight.freeze
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.preflight.evaluate
```

Hàm đánh giá dừng khi lệch hash manifest, dữ liệu, nhãn, schema, engine hoặc chỉ mục. Mốc đầu nằm trong thư mục này, lần chạy tiếp theo ghi vào `local/preflight/baseline.json`. Độ trễ đo CPU bằng perf_counter_ns, loại I/O, adapter, Pydantic và đối chiếu nhãn. P50/P95 theo hạng gần nhất. Đã chạy lại và đối chiếu tất cả chỉ số ngoài thời gian. Không commit dữ liệu, chỉ mục hay trọng số.

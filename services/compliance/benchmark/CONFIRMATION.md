# Xác nhận bộ so khớp sau khi tách cụm

**Chưa đưa vào production.** FMR trên WDC holdout là 21/933 = 2,25%. Mục tiêu dưới 1% cho phép tối đa 9 lỗi với mẫu số này. Trong mô phỏng mất thuộc tính và SKU, 57 lượt chọn sai vẫn PASS. Không thay engine, API, severity hoặc luật v1. Bộ mới chỉ chạy offline.

## Phương pháp và cấu hình đã khóa

- Dùng [manifest tách cụm](preflight/manifest.json), 33.782 cặp train và 6.539 cặp validation. Không dùng trọng số cũ. Tách ID, cặp, tiêu đề chuẩn hóa và cluster giữa train và validation. Dữ liệu này đã được dùng trong quy trình trước, do đó validation chỉ dùng để chọn cấu hình.
- Hồi quy logistic 24 đặc trưng, CPU, 10 epoch, seed 42. Tách mã có tiền tố và số khỏi đơn vị, tiêu chuẩn kết nối và thông số. Kiểm tra hậu tố model, biến thể, dung lượng, chiều dài, màu, size. Không đưa ID hay nhãn vào scorer. Nếu SKU chỉ đến một mặt hàng nhưng tên trùng mặt hàng khác hoặc có xung đột model rõ, giới hạn điểm ở mức REVIEW. Không tự đổi sang SKU khác.
- So 264 tổ hợp trên validation. 30 cấu hình đạt các điều kiện lọc về FMR, recall, precision tự ghép, review và lỗi khi không có đáp án. Ưu tiên FMR ≤0,8% khi có thể rồi tối đa hóa recall. Điểm thô được ánh xạ theo đoạn sang thang v1. Ngưỡng thô 0,60 khi có mã đủ đặc hiệu chung, 0,88 trong các trường hợp còn lại. Cận REVIEW 0,35. Khoảng cách tối thiểu bằng 0, đồng điểm cao nhất vẫn phải duyệt. Các ngưỡng v1 của engine giữ nguyên. Điểm thô chưa được chứng minh là xác suất đúng.
- [Khóa cấu hình](selection_lock.json) gồm hash mã, trọng số và môi trường. [Khóa đầu vào xác nhận](confirmation_input.json) ghi thêm hash bộ nạp và danh sách holdout WDC. SHA-256 cấu hình sau chuẩn hóa JSON là `f48f83ddab02bd5fbedfccddf22b9013877f6bedd3c4436958de1eef76d46939`.
- Không chạy semantic trên Kaggle. Mục tiêu đầu tiên là hạn chế ghép nhầm giữa các biến thể. Tên có nghĩa tương tự chưa đủ để suy ra thuộc tính bị mất. Chưa có phép đo nào chứng minh hiệu quả của embedding trong bài toán này.

## So sánh baseline → cấu hình đã khóa

Các bảng dùng % trừ khi ghi đơn vị khác. FMR = FP/(FP+TN). Chỉ tự ghép cặp có điểm >82. Khi xếp hạng, cần thêm điều kiện tối đa duy nhất.

| Tập | Số cặp | FP / âm | FMR | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| WDC validation | 6.539 | 102 → 19 / 2.460 | 4,15 → 0,77 | 92,78 → 98,95 | 32,14 → 43,93 | 47,74 → 60,85 |
| WDC holdout | 2.942 | 40 → 21 / 933 | 4,29 → 2,25 | 94,07 → 97,85 | 31,61 → 47,59 | 47,32 → 64,03 |
| Abt-Buy | 1.157.776 | 201 → 63 / 1.156.700 | 0,01738 → 0,00545 | 67,00 → 90,28 | 37,92 → 54,37 | 48,43 → 67,87 |

| Tập | Truy vấn | Top-1 | Precision tự ghép | Recall tự ghép | REVIEW |
|---|---:|---:|---:|---:|---:|
| WDC validation | 1.415 | 76,45 → 95,06 | 93,96 → 99,15 | 48,96 → 66,71 | 39,29 → 31,02 |
| WDC holdout | 839 | 76,51 → 94,83 | 94,61 → 98,42 | 49,69 → 68,88 | 36,23 → 27,06 |
| Abt-Buy | 1.076 | 54,55 → 81,23 | 85,23 → 96,48 | 35,41 → 53,53 | 32,34 → 38,38 |

WDC có tên sản phẩm web và nhãn benchmark. Truy vấn dùng toàn bộ láng giềng đã gắn nhãn, xét hai chiều. Top-1 và recall tự ghép chỉ tính khi có đáp án. Giữ mọi cặp trong phép đo nhị phân. Có 31 truy vấn một ứng viên không vào phép đo nhiều ứng viên trên holdout. 26 truy vấn không có đáp án, số tự ghép nhầm giảm 2 → 1. Holdout không chung cụm với train/validation, nhưng có chung 154 cụm với gs cũ đã xem.

Abt-Buy dùng toàn bộ 1.076 × 1.076 kết hợp, mỗi truy vấn đúng một đáp án. Số tự ghép đúng 381 → 576, chọn nhầm 66 → 21, REVIEW 348 → 413 và từ chối 281 → 66. FMR theo cặp rất thấp do có nhiều cặp âm, trong khi tỷ lệ sai trong lượt tự ghép vẫn là 21/597 = 3,52%. Không gộp FMR hai nguồn.

### Đánh đổi trên validation

[Chi tiết lựa chọn](selection_results.json). Huấn luyện lại mô hình 30 đặc trưng trước đó trên cùng train với cấu hình cũ cho FMR 2,48%, F1 cặp 74,09%, REVIEW 83,53%. Bản mới chấp nhận giảm F1 so với cấu hình đó để ưu tiên an toàn và tải duyệt. Bỏ ngưỡng riêng cho mã đặc hiệu trong bản mới cho FMR 0,73%, recall 37,83% và REVIEW 34,42%. Thêm ngưỡng riêng tăng 249 TP và 1 FP. Chỉ có 18 truy vấn thiếu đáp án trên validation, chưa đủ bảo đảm an toàn.

### Thời gian xếp hạng CPU

P95 mỗi truy vấn, µs. Validation lấy trung vị ba lượt đổi thứ tự. Hai holdout đo một lần sau khóa. Không gồm OCR, đọc file, dựng Item hoặc tính nhãn. WDC dùng chọn hạng nhất, Abt-Buy xếp toàn bộ danh mục.

| Tập | Baseline | Mới, dựng danh mục mỗi lần | Mới, dùng lại danh mục |
|---|---:|---:|---:|
| Validation | 374,8 | 826,6 | 252,9 |
| WDC holdout | 260,7 | 633,6 | 192,1 |
| Abt-Buy | 24.558,9 | Không đo | 12.878,9 |

Dựng danh mục Abt-Buy một lần tốn 35,8 ms. Trên WDC, chỉ tiết kiệm khi tái sử dụng danh mục đã xử lý. Giữ Catalog theo phiên bản hợp đồng. Chưa đo toàn hệ thống hoặc tải đồng thời.

## Hồi quy trên dữ liệu mô phỏng

[Chi tiết hai holdout và kiểm tra nghiệp vụ](confirmation_results.json). Các phép kiểm tra sau không phải dữ liệu hóa đơn thực.

- Holdout compliance tổng hợp theo v1 vẫn đúng 480/480 quyết định và bộ issue. Bộ Three-Way mô phỏng OCR hoàn hảo có SKU giữ nguyên kết quả của 2.500 ca.
- Three-Way ẩn SKU hóa đơn, 215 ca test tương thích. F1 sai lệch 31,76 → 34,47%, precision 20,50 → 23,13%, recall 70,48 → 67,62%. Decision Accuracy 27,91 → 37,67%. Hóa đơn sạch không được PASS tăng 61 → 63 trên 110. Không có ca sai lệch nào được PASS. Kết quả vẫn yếu dù matching tên sản phẩm WDC tốt hơn.
- Khi mô phỏng SKU sai trùng mã có thật, số PASS sai giảm 173 → 0 trên 240 ca. Tất cả chuyển REVIEW. Khi thiếu SKU và viết tắt, số tự ghép đúng tăng 96 → 192 trên 192 dòng có đáp án.
- Khi thiếu SKU và thuộc tính phân biệt, baseline duyệt thủ công cả 192 dòng có đáp án. Bản mới tự ghép 120 dòng, chỉ 63 đúng, 57 sai vẫn PASS. Với lỗi OCR model và thiếu SKU, cả hai bản đều không tự ghép đúng dòng nào. Không xem giảm REVIEW bằng lựa chọn thiếu căn cứ là thành công.

## Tái lập và giới hạn sử dụng

Dùng môi trường đã khóa và các chỉ mục của [preflight](preflight/README.md). Mô hình trong `local/selection/model.json` được Git bỏ qua. Lệnh selection trong workspace có khóa sẽ tái tạo trọng số từ train và từ chối thay cấu hình khác. Lệnh xác nhận có kiểm tra snapshot đã tồn tại. Không dùng lại kết quả để chọn tham số hoặc công bố cùng dữ liệu như một lần kiểm chứng mù mới.

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest services.compliance.benchmark.test_selective services.compliance.benchmark.test_candidate services.compliance.benchmark.preflight.test_preflight services.compliance.benchmark.test_benchmark services.compliance.benchmark.test_phase3 tests.test_rules
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.selection --freeze
```

Điểm vào xác nhận là `python -m services.compliance.benchmark.confirm_locked`. Lần gọi trực tiếp module confirmation đã dừng trước khi chấm hai holdout vì bộ nạp development không chứa khóa holdout. Bộ nạp bổ sung lấy đúng tập dự trữ lịch sử và so hash với manifest. Giữ nguyên mã chấm đã khóa. Chỉ một lần chấm hai holdout hoàn tất.

**Đề xuất vòng sau** — Tạo dữ liệu xác nhận mới. Trước khi thử semantic, kiểm tra điều kiện đủ thông tin để tự ghép khi nhiều biến thể cùng model và dùng đối chứng âm khó theo nhóm sản phẩm. Chỉ thử semantic cho mô tả viết tắt hoặc khác ngôn ngữ khi vẫn có bằng chứng về biến thể. Không triển khai tự duyệt theo cấu hình này.

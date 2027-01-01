# Matching & Rules · kết quả tối ưu và điều kiện triển khai

**Quyết định hiện tại là giữ nguyên engine v1.** Phiên bản thử nghiệm chỉ chạy offline. Chưa có luồng API sử dụng điểm mới. Không thay key, severity, ngưỡng 62/82 của engine hoặc quy tắc nghiệp vụ. Dừng chạy benchmark là đủ để quay về baseline.

## Phạm vi và dữ liệu

Không cần xây lại khảo sát và baseline giai đoạn 1–2. Bổ sung hồi quy fixture v1, trường hợp thiếu SKU, đồng hạng và biến thể. Dùng [phân tập đã khóa](PHASE3.md) và so sánh lại baseline trên cùng validation. Dữ liệu WDC gồm 42.417 cặp train và 13.177 cặp validation, 2.070 truy vấn nhiều ứng viên. Không tối ưu trên gs hoặc các tập Three-Way. Holdout nội bộ và Abt-Buy chưa chấm. Validation có cụm chung với train và đã được dùng nhiều vòng nên chưa thể suy rộng kết quả.

[Matcher](../matcher.py) dùng chuẩn hóa Unicode, dấu nối và đơn vị, nhóm model, số, thuộc tính, độ phủ token và điểm fuzzy. Hồi quy logistic CPU dùng seed 42, 10 lượt cập nhật trên cặp train. Đầu vào mô hình là các số đo so sánh hai mô tả, không có ID, cluster, nhãn hay bảng tra sản phẩm. Nhãn train chỉ là mục tiêu huấn luyện. Khi đủ hai SKU vẫn so chuỗi chính xác. Bằng mô tả chuẩn hóa cho điểm 100 nếu có nội dung chữ/số. Giữ kiểm tra thương hiệu v1, giới hạn điểm với màu, kích thước, dung lượng hoặc biến thể mâu thuẫn. Mã cùng tiền tố nhưng khác phần số có thể bị chặn. Regex vẫn có thể đọc nhầm model và thông số.

Quét 8 mức chấp nhận từ 0,80 đến 0,94 và 7 mức khoảng cách hạng 1–2 từ 0 đến 12, bước lần lượt 0,02 và 2. Ánh xạ tuyến tính trong không gian logit từ 0,35 và mức chấp nhận sang 62 và 82. Đây là điểm tương đối chưa được chứng minh là xác suất đúng. Chọn recall tự ghép cao nhất với precision tự ghép ít nhất 90%, F1 và Top-1 tăng, số ghép nhầm khi không có đáp án giảm, không tăng FP cặp, chọn sai hoặc từ chối nhầm. Chọn 0,80 và khoảng cách 8. Các mốc này phục vụ chọn ứng viên trên validation, chưa phải tiêu chuẩn ngân hàng.

## Kết quả validation

| Chỉ số | Baseline | Ứng viên |
|---|---:|---:|
| Precision cặp | 52,01% | 70,21% |
| Recall cặp | 26,27% | 53,00% |
| F1 cặp | 34,91% | 60,40% |
| FMR cặp | 2,17% | 2,02% |
| Top-1 duy nhất | 51,70% | 75,59% |
| MRR | 0,664 | 0,842 |
| Precision tự ghép | 60,52% | 93,21% |
| Recall tự ghép | 23,01% | 40,40% |
| Tự ghép đúng | 446 | 783 |
| Chọn sai khi có đáp án | 274 | 41 |
| Tự ghép khi thiếu đáp án | 17/132 | 16/132 |
| Từ chối khi có đáp án | 388 | 136 |
| REVIEW | 882 | 1.041 |
| P50/P95 gồm chuẩn bị danh mục | 228,5/496,1 µs | 682,1/1.566,9 µs |
| P50/P95 khi đã có danh mục | 228,5/496,1 µs | 234,5/564,5 µs |

[Thống kê đầy đủ](experiment.json). Latency là trung vị các percentile qua ba lượt đổi thứ tự, CPU Python 3.13.3. Không tính OCR, I/O, validate Item. Baseline không có bước chuẩn bị danh mục. Với ứng viên, chỉ tái sử dụng Catalog trong cùng phiên bản hợp đồng. Tốc độ chậm hơn baseline, nhất là khi dựng danh mục mới. Tái huấn luyện đã cho cùng tham số. Đã đối chiếu kết quả Catalog trên 2.070 truy vấn và fixture v1.

### Ablation trên validation

Huấn luyện lại khi bỏ từng nhóm, giữ cấu hình điểm. Bỏ nhóm đặc trưng bằng trọng số 0 vẫn có chi phí trích xuất. Những phép đo này dùng để so chất lượng. Tác động của mỗi nhóm phụ thuộc các nhóm còn lại.

| Thay đổi | F1 cặp | Top-1 | Precision tự ghép | Recall tự ghép |
|---|---:|---:|---:|---:|
| Đầy đủ | 60,40% | 75,59% | 93,21% | 40,40% |
| Bỏ normalization | 59,90% | 74,61% | 92,71% | 38,70% |
| Bỏ nhóm model | 56,77% | 73,37% | 90,41% | 36,48% |
| Bỏ nhóm thuộc tính | 59,61% | 74,56% | 92,62% | 39,53% |
| Bỏ đặc trưng chữ/số chi tiết | 58,85% | 74,15% | 92,33% | 38,49% |
| Bỏ fuzzy | 59,94% | 74,46% | 92,87% | 39,68% |
| Bỏ kiểm tra khoảng cách | 60,40% | 75,59% | 83,19% | 51,08% |

Nhóm model đóng góp lớn nhất vào F1 trong các phép loại bỏ. Khoảng cách giúp giảm lỗi tự ghép từ 200 xuống 57, đổi lại có thêm ca cần duyệt. Chưa thử semantic hoặc GPU.

## Kiểm tra nghiệp vụ

- So sánh toàn bộ đầu ra reconcile trên 2.500 ca mô phỏng có SKU, 0 thay đổi. Chỉ 1.075 ca tương thích cho đánh giá độ đúng. Kết quả tương đương vì nhánh SKU vẫn được ưu tiên. Không có chứng từ gốc hoặc OCR thực.
- [Phép thử thiếu SKU](stress.json) đặt SKU hóa đơn thành null trên toàn bộ dữ liệu, giữ nguyên PO, mô tả, giá và nhãn. Chạy riêng sau khi chọn cấu hình. Trên 215 ca test tương thích, F1 sai lệch từ 31,76% lên 38,24%, 74 TP và 31 FN ở cả hai phía, FP từ 287 xuống 208. Quyết định ba mức từ 27,91% lên 36,28%. Có 63/110 hóa đơn sạch không được PASS, baseline là 61/110. Không có ca sai lệch nào được PASS, nhưng mã và dòng vẫn có thể sai. Đây là giả lập có chủ đích, không ước lượng tần suất thiếu SKU thực tế.
- Trong quá trình thử nghiệm, một bản trước chuyển dòng trùng mô tả sang REVIEW và bỏ qua kiểm tra giá. Đã sửa và thêm hồi quy. Không dùng kết quả test thiếu SKU để chỉnh tham số.

## Điều kiện còn thiếu

Chưa đạt mục tiêu thử nghiệm precision cặp 80% và FMR ≤1%. Có 57/840 lựa chọn sai và 159 lượt REVIEW tăng thêm. Cần đo riêng nhóm không có đáp án, giảm chặn nhầm hóa đơn sạch và kiểm tra tải người duyệt. Cần dữ liệu hóa đơn thực đã ẩn danh, có cả SKU sai, thiếu và mô tả gần nhau. Chốt cấu hình trước khi đánh giá độc lập trên hai holdout. Chỉ cân nhắc tích hợp sau khi thống nhất ngưỡng nghiệp vụ, đo độ trễ toàn pipeline, kiểm tra phiên bản cache và đường quay về engine cũ. Phép đo offline chưa xác nhận khả năng chạy production.

## Tái lập

Chạy từ thư mục gốc với Python 3.12+ và requirements.lock. Không cần tải trọng số. Các tệp mới sinh trong local/ được Git bỏ qua. Chỉ hai snapshot tổng hợp nằm cạnh báo cáo này.

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest services.compliance.benchmark.test_candidate services.compliance.benchmark.test_benchmark services.compliance.benchmark.test_phase3 tests.test_rules
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.experiment
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.stress
```

`local/candidate.json` chứa tham số, `local/grid.json` chứa 56 cấu hình, `local/validation_errors.json` chứa ID và điểm để phân tích cục bộ. Dùng `Catalog.best` để đo cả khoảng cách hai ứng viên. `Matcher.score` chỉ đo từng cặp. Việc thay scorer tạm thời trong benchmark chỉ chạy trong tiến trình offline, không dùng trong máy chủ đồng thời.

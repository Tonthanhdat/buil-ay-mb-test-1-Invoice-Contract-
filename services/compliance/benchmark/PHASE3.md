# Giai đoạn 3 · Thiết kế và kiểm soát đánh giá

**Mục tiêu** — Khóa tập phát triển sạch, đo khả năng chọn giữa nhiều ứng viên và lập kế hoạch thực nghiệm. Không thay đổi engine hoặc hợp đồng v1.

## Quy trình đã chọn trước khi đo validation

- [x] `splits.py` kiểm tra 27 file theo SHA-256 của baseline. Gộp cặp ID không thứ tự, ưu tiên gs rồi valid rồi train. Kiểm tra riêng giao nhau theo cặp tiêu đề sau NFKC, casefold và thu gọn khoảng trắng. Không xóa bản ghi nguồn.
- [x] Giữ nguyên gs làm mốc đã xem. Dành khoảng 20% cụm bằng SHA-256 của chuỗi `wdc-phase3-v1:<cluster_id>` modulo 5 bằng 0. Không dùng nhãn, độ khó hoặc điểm dự đoán để chọn. Holdout chỉ có hai đầu cùng thuộc nhóm dự trữ, không có ID hay tiêu đề thuộc gs. Không dùng cụm, ID hoặc tiêu đề holdout để phát triển. Cách ly cặp nối hai miền, ghi số lượng. Không chấm holdout giai đoạn này.
- [x] `ranking.py` nhóm theo từng ID truy vấn từ cả hai phía của validation, lấy mọi láng giềng đã gắn nhãn. Không tự gán nhãn âm cho cạnh thiếu. Chấm riêng nhóm có ít nhất hai ứng viên, gồm cả trường hợp không có đáp án. Tất cả cặp vẫn được đánh giá nhị phân.
- [x] Kiểm thử đảo chiều cặp, giao nhau giữa các split, phân nhóm không nhìn nhãn, đồng điểm, nhiều đáp án, không có đáp án, ngưỡng và tính nhất quán với reconcile. Chạy lại test rules. Lưu thống kê tổng hợp và dấu vân tay, giữ chỉ mục cặp trong local/.
- [x] Đề xuất phương pháp, chi phí và tiêu chí thực nghiệm. Chưa điều chỉnh scorer, ngưỡng, severity hoặc bất kỳ luật nghiệp vụ nào.

**Phạm vi** — Dùng Python và thư viện đã có. Dữ liệu chỉ dùng trong máy. Kết quả validation dùng để thiết kế, không dùng thay xác nhận cuối.

## Kết quả kiểm soát dữ liệu

[Thống kê và SHA-256](phase3_results.json) cố định theo phiên bản dữ liệu. Chạy lại phải khớp tập, hash nguồn, engine, models và error_codes trước khi ghi chỉ mục phát triển. Đây là kiểm soát quy trình để tránh chấm nhầm. Người có tệp gốc vẫn có thể tự mở dữ liệu.

| Hạng mục WDC | Số cặp duy nhất |
|---|---:|
| Hợp train và valid ban đầu | 82.363 |
| Trùng gs, loại khỏi phát triển | 2.083 |
| Còn lại sau loại trùng gs | 80.280 |
| Train sử dụng | 42.417 |
| Validation sử dụng | 13.177 |
| Holdout nội bộ chưa chấm | 2.942 |
| Cách ly do chạm cụm dự trữ nhưng không đủ điều kiện holdout | 21.744 |
| Test cũ giữ nguyên | 37.776 |

Giao train–valid ban đầu 971 cặp, trong đó 43 thuộc gs. Ưu tiên valid cho 928 cặp còn lại trước khi chia cụm. Tổng 118.056 cặp được hạch toán đầy đủ. Không chọn theo độ khó, nhãn hay điểm dự đoán. Cách ly nhiều cặp có thể làm đổi tỷ lệ lớp, đặc biệt các cặp âm nối hai cụm. Tỷ lệ dương validation là 1.085/13.177. Không so trực tiếp F1 validation với F1 test cũ để kết luận tăng chất lượng.

- Tất cả giao theo cặp ID và cặp tiêu đề chuẩn hóa đều bằng 0. Train và valid vẫn chung 1.057 listing và 646 cụm. Valid kiểm tra cặp mới trong miền đã biết. Không học đặc trưng ID, bảng tra nhãn theo tiêu đề hoặc cluster_id.
- Holdout WDC không chung cụm, ID hay tiêu đề với train/valid. Holdout này vẫn chung 154 cụm với gs, dù không chung ID hay tiêu đề. Tất cả 800 cụm của tập phát triển ban đầu có trong gs. Gs đã được phân tích lỗi nên chỉ dùng đối chiếu lịch sử. Xem các chiều đánh giá của [WDC Products](https://webdatacommons.org/largescaleproductcorpus/wdc-products/).
- Holdout ngoài dùng [bản Abt-Buy của pyJedAI](https://github.com/AI-team-UoA/pyJedAI/tree/eb446095f921af3207bbefd570cc65e818194419/data/ccer/D2). Đây là [bản 1.076 × 1.076](https://pyjedai.readthedocs.io/en/latest/tutorials/CleanCleanER.html) có 1.076 ánh xạ một-một, khác số lượng của bản Leipzig gốc. Đã kiểm tra hash, ID, tham chiếu, tính đầy đủ tên và 0 tiêu đề trùng WDC sau chuẩn hóa. Không thể khẳng định mọi model vật lý đều khác. Chưa gửi bất kỳ dòng holdout nào vào scorer.
- Chốt tham số trước khi mở hai holdout. Trên Abt-Buy dùng tên Abt làm truy vấn, tên Buy làm ứng viên, đủ 1.157.776 cặp. Không blocking, không đưa ID, vị trí hoặc mapping vào điểm, không áp đặt ghép một-một bằng hậu xử lý. Chỉ dùng mapping để chấm. Bộ này không có truy vấn thiếu đáp án. Đánh giá riêng hai nguồn, không gộp điểm. Sau khi xem kết quả thì không dùng lại hai tập để tối ưu.
- Cả hai holdout chỉ đánh giá product matching. Three-Way đã chạy cả train và test, chưa có holdout compliance độc lập. Giữ mô phỏng 43% làm hồi quy. Cần thêm chứng từ PO/invoice có nhãn chưa từng xem để kiểm chứng kết luận nghiệp vụ.

## Kết quả baseline trên validation

Pairwise 13.177 cặp, TP/FP/FN/TN = 285/263/800/11.829. Precision 52,01%, recall 26,27%, F1 34,91%, accuracy 91,93%, FMR 2,17%. P50/P95 một cặp 18,9/30,0 µs.

Mỗi listing làm truy vấn một lần. Nhóm ứng viên chỉ dùng cạnh validation, không nhìn label. Mỗi cặp đóng góp hai chiều, tổng 26.354 lượt, 2.070 truy vấn đều có ít nhất hai ứng viên, tối đa 45. Đây là mô phỏng danh sách ứng viên có nhãn, không tái tạo phân bố hợp đồng thực. Không xem các chiều đối xứng là hai quan sát thống kê độc lập.

| Số ứng viên | Truy vấn | Có đáp án | Top-1 duy nhất | MRR | Precision tự ghép | P50/P95 µs |
|---|---:|---:|---:|---:|---:|---:|
| 2–5 | 21 | 13 | 61,54% | 0,772 | 60,00% | 96,7/158,0 |
| 6–10 | 784 | 711 | 58,93% | 0,718 | 69,26% | 176,4/374,1 |
| 11+ | 1.265 | 1.214 | 47,36% | 0,632 | 55,79% | 287,1/680,1 |
| Tổng | 2.070 | 1.938 | 51,70% | 0,664 | 60,52% | 239,3/596,1 |

Top-1 và MRR tính trên truy vấn có ít nhất một đáp án. Top-1 yêu cầu hạng nhất duy nhất đúng, bất kể ngưỡng. MRR lấy trung bình nghịch đảo thứ hạng đáp án đúng đầu tiên, xếp ứng viên sai đồng điểm lên trước. Tự ghép yêu cầu điểm >82 và không đồng hạng. Dưới 62 coi là ngoài hợp đồng. Còn lại chuyển review. Đo score và sort toàn danh sách, loại dựng Item và tính metric. Lặp lại cho cùng chỉ số ngoài thời gian, P50/P95 228,2/537,9 µs.

- 737 truy vấn tự ghép, gồm 446 đúng, 274 chọn sai khi có đáp án và 17 ghép nhầm khi không có đáp án. Recall tự ghép 446/1.938 = 23,01%. Ghép nhầm khi không có đáp án 17/132 = 12,88%. Đây là xác suất theo truy vấn, khác FMR từng cặp.
- 882 review (42,61%), 451 ngoài hợp đồng. Nhóm 11+ có 206/274 lỗi chọn sai khi có đáp án. Cần kiểm tra khả năng phân biệt biến thể gần giống. Nhóm 2–5 chỉ có 13 truy vấn có đáp án nên ước lượng còn yếu.

## Thiết kế thuật toán và chi phí dự kiến

Đặt L là độ dài mô tả, M là số ứng viên. Các chi phí dưới đây là ước lượng thiết kế. Chưa thử nghiệm cải tiến.

| Thành phần | Giả thuyết và phép thử riêng | Chi phí |
|---|---|---|
| Exact | Giữ nguyên nhánh SKU v1. So mã model đã chuẩn hóa khi thiếu SKU. Không đồng nhất mã model với SKU. | So chuỗi O(L) |
| Normalization | NFKC, casefold, chuẩn hóa khoảng trắng, chỉ gộp dấu nối bên trong mã phù hợp. Giữ hậu tố, dấu thập phân và đơn vị. Giảm xung đột model giả. | O(L) mỗi mô tả, có thể chuẩn bị trước cho M ứng viên |
| Attribute-aware | Tách dung lượng, số lượng trong gói, model và phiên bản theo ngữ cảnh. Phân biệt M.2 với size M. Chỉ trừ điểm khi hai phía cùng xác định thuộc tính và mâu thuẫn. | Quét từng chuỗi, thêm so sánh tập thuộc tính |
| Fuzzy | Kiểm tra bổ sung độ phủ token hai chiều hoặc trigram ký tự bên cạnh token_set_ratio để giảm điểm 100 khi một bên thiếu biến thể. | Thêm O(L) tạo tập và so sánh trung bình mỗi cặp |
| Hybrid | Kết hợp tín hiệu model, thuộc tính và độ phủ. Chọn trọng số trên valid, giữ đường SKU. Kiểm tra từng thành phần khi bỏ khỏi tổ hợp. | M lần tính điểm, sort O(M log M) như v1. Có thể thử tìm hai điểm cao nhất O(M) nếu giữ đúng tie |
| Confidence | Đo khoảng cách hạng 1–2, độ tin cậy theo nhóm điểm và rủi ro khi tăng tỷ lệ tự ghép. Chỉ thử hiệu chỉnh điểm trong benchmark. Giữ nguyên ngưỡng và luồng quyết định v1. | O(1) khi đã có hai điểm đầu |
| Semantic | Chỉ xem xét nếu còn nhiều FN đa ngôn ngữ hoặc đồng nghĩa. [Ditto](https://arxiv.org/abs/2004.00584) là hướng đối chứng cho phân loại theo cặp. Không suy diễn kết quả bài báo sang dữ liệu này. | Cross-encoder cần tới M lượt suy luận mỗi truy vấn. Nếu thử, giới hạn top-k, báo cáo recall@k trước và P95 CPU sau |

### Thứ tự thực nghiệm giai đoạn 4

1. Cố định cùng adapter, tập truy vấn, môi trường và đầu vào. So baseline với từng thay đổi đơn lẻ rồi bỏ từng thành phần khỏi tổ hợp tốt nhất. Chạy các cấu hình trên CPU, lặp xen kẽ để so P50/P95, tách chi phí chuẩn bị danh mục. Chưa cần GPU.
2. Chọn cấu hình trên validation theo F1, Top-1, precision/recall tự ghép, FMR, tỷ lệ ghép sai khi không có đáp án, tỷ lệ review và P95. Ưu tiên giảm 274 lỗi chọn nhầm và 17 ghép vô căn cứ. Nếu tăng recall bằng cách tăng lỗi tự ghép, báo cáo đánh đổi, không mặc định chấp nhận.
3. Đóng băng mã và cấu hình. Đánh giá cùng baseline trên hai holdout một lần. Báo cáo riêng từng tập, cả nhóm không có đáp án nếu có. Không sửa theo kết quả holdout.
4. Không chuyển Critical thành Warning, không ánh xạ HOLD thành REJECT, không chỉnh quy tắc giá, lượng, thuế hoặc mã lỗi. Báo cáo đồng thời quyết định ba mức và PASS/chặn. Sai khác chính sách không phải lỗi cần tối ưu bằng scorer.

## Tái lập

Từ gốc repository, dùng môi trường trong báo cáo baseline. Lần đầu máy mới thêm `--fetch-abt-buy` để lấy đúng ba CSV đã ghim hash. Chạy offline khi có sẵn file.

```powershell
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark.phase3
.venv/Scripts/python.exe -X utf8 -m unittest services.compliance.benchmark.test_phase3 services.compliance.benchmark.test_benchmark tests.test_rules
```

`local/train_pairs.csv` và `local/valid_pairs.csv` là hai chỉ mục ID đã sắp xếp, không header. Dùng cặp ID nhỏ trước khi nối với dữ liệu. `local/phase3_results.json` chứa lần chạy mới. `local/abt_buy/` chỉ ở máy cục bộ. Không xuất ID holdout vào chỉ mục phát triển.

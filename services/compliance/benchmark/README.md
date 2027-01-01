# Baseline Matching & Rules · giai đoạn 1–2

Nhánh `feat/compliance-matching`, HEAD `0c548684ddf3a5d671bfdb7d98bfe45793812586`. Không chỉnh engine, ngưỡng, schema, mã lỗi hay API. [baseline.json](baseline.json) lưu thống kê, môi trường và SHA-256 của dữ liệu, engine và models. Không huấn luyện hoặc chọn tham số trên test.

## Tái lập tại thư mục gốc

Dùng môi trường từ `requirements.lock`. Lần đo này dùng Windows 11, CPU Intel, Python 3.13.3, RapidFuzz 3.14.7 và Pydantic 2.14.4.

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest -v services.compliance.benchmark.test_benchmark tests.test_rules
.venv/Scripts/python.exe -X utf8 -m services.compliance.benchmark --simulate-three-way
```

Bỏ cờ để chỉ chạy WDC. Có thể đặt `--datasets PATH` nếu thư mục gốc chứa `wdc_products/` và `three_way_matching/` ở vị trí khác. Chạy lại ghi vào `local/baseline.json` hoặc `local/wdc.json`, giữ nguyên bản mốc. Hai file `local/*_errors.jsonl` ghi từng lỗi theo ID, không kèm văn bản nguồn. Thư mục local được Git bỏ qua. `datasets/` ở gốc vẫn untracked, không stage.

Đo một tiến trình, một lượt theo thứ tự cố định sau 100 lần làm nóng mỗi hàm. Dùng `perf_counter_ns`, percentile theo hạng `ceil(p × N)`, đơn vị µs. Chỉ đo `score` cho một cặp hoặc `reconcile` cho một hóa đơn gồm cả tạo email. Loại I/O, OCR, adapter, kiểm tra schema và tính metric khỏi đồng hồ. Bảng dùng lần chạy đầu thành công. Lần kiểm chứng lặp lại cho cùng toàn bộ chỉ số ngoài thời gian và cùng từng dòng lỗi. P50/P95 lần hai là 19,4/32,4 µs cho WDC duy nhất và 23,1/32,1 µs cho Three-Way test. Latency thay đổi theo tải CPU.

## Hợp đồng và hành vi v1

Đã đối chiếu CONTRIBUTING, models, schema contract/extraction/session request/response, OpenAPI, error_codes và ba fixture JSON. Fixture hợp đồng và OCR đều có 2 dòng, fixture Completed là REJECT. Module chỉ trả một phần kết quả phiên, ứng dụng API bổ sung session, hash, artifacts, latency, extraction và reviews.

- `score(row, item)` trả 0–100. Nếu cả hai có SKU, so sánh chuỗi chính xác, bỏ qua mô tả. Nếu thiếu SKU, chuyển chữ thường và trích tập brand, model, size, màu bằng regex. Brand chỉ có Puma, Lotto, Nike, Adidas. Hai tập brand hoặc model đều có giá trị và rời nhau sẽ chặn ở 0. Xung đột size/màu khiến engine bỏ các token này rồi giới hạn điểm ở 82. Còn lại dùng `token_set_ratio`.
- `reconcile(doc, contract, review_min=0.62, accept_min=0.82)` nhận dict Extraction và model Contract v1.0. Contract cần contract_id, currency, net_terms, allowed_variance_pct, default_tax_rate và ít nhất một Item gồm sku tùy chọn, description, qty dương, unit_price không âm. Extraction có header chứa value/evidence, line_items gồm sku nullable, description, qty, unit_price, line_total và evidence, cùng page_count và uncertain. Các số trên dòng OCR là chuỗi. Evidence gồm page_number, bbox chuẩn hóa, raw_text, source.
- Kiểm tra currency, net_terms, tax_rate, thiếu header/dòng, uncertain và phép nhân từng dòng làm tròn HALF_UP đến cent. Mỗi dòng xếp hạng toàn bộ M mặt hàng, tốn M lần score và tối đa O(M log M) cho sort. Không ràng buộc một-một, cộng dồn hay tìm dòng PO bị bỏ sót. Dưới 62 sinh OUT_OF_CONTRACT. Từ 62 đến 82 hoặc đồng hạng cao nhất từ 62 trở lên sinh LINE_MATCH_REVIEW. Chỉ khi chấp nhận mới kiểm tra số lượng và giá. Giá khác trong biên kể cả đúng biên sinh Info.
- Trả `schema_version, decision, discrepancies, draft_email`. Issue có `code, severity, expected, actual, evidence, line`, dòng bắt đầu từ 1 hoặc null cho cấp chứng từ. Critical dẫn tới REJECT, nếu không có Critical thì Warning dẫn tới REVIEW, còn lại PASS. Quyết định của người duyệt dùng APPROVE, khác PASS của engine.

## WDC Products

3 ZIP × 9 JSONL nén gzip, tổng 155.957 lượt, 39.773 dương, 118.056 cặp ID không thứ tự duy nhất. Mỗi ZIP có train/valid small, medium, large và ba gold set (gs). Kiểm tra tất cả bản ghi, không có cặp lặp trong cùng file, xung đột label hay label khác phép so sánh cluster. Đó là kiểm tra nhất quán nội bộ, chưa xác nhận thủ công danh tính sản phẩm.

Đo đủ 40.500/40.500 lượt gs (25,97% toàn bộ lượt trong 27 file). 115.457 lượt train/valid chỉ kiểm kê. Mỗi gs có 500 dương, 4.000 âm. Không lấy ID làm SKU. Dùng title hai phía làm description, dự phòng description nếu thiếu title (0 lần). Item có qty=1, unit_price=0 chỉ để đúng schema. Không đưa label, cluster, ID, cờ khó, giá hoặc brand riêng vào score. Đánh giá chấp nhận tự động nên chỉ điểm >82 là dương. REVIEW được tính là chưa chấp nhận, giữ cả 6.696 lượt review trong mẫu số.

Precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = 2TP/(2TP+FP+FN), accuracy = (TP+TN)/N, FMR = FP/(FP+TN). Mẫu số 0 ghi null. Các cột chất lượng là %. Tên rút gọn lấy từ cc và un của tên file.

| cc / un | Precision | Recall | F1 | Accuracy | FMR | P50 / P95 µs |
|---|---:|---:|---:|---:|---:|---:|
| 20 / 000 | 52,67 | 25,60 | 34,45 | 89,18 | 2,88 | 21,0 / 35,8 |
| 20 / 050 | 64,35 | 27,80 | 38,83 | 90,27 | 1,93 | 20,8 / 32,7 |
| 20 / 100 | 57,99 | 33,40 | 42,39 | 89,91 | 3,02 | 20,5 / 33,0 |
| 50 / 000 | 44,76 | 22,20 | 29,68 | 88,31 | 3,43 | 20,7 / 35,3 |
| 50 / 050 | 47,41 | 33,00 | 38,92 | 88,49 | 4,58 | 22,3 / 36,6 |
| 50 / 100 | 43,75 | 28,00 | 34,15 | 88,00 | 4,50 | 21,4 / 33,4 |
| 80 / 000 | 28,37 | 16,00 | 20,46 | 86,18 | 5,05 | 22,0 / 37,5 |
| 80 / 050 | 37,61 | 26,40 | 31,02 | 86,96 | 5,47 | 21,4 / 33,4 |
| 80 / 100 | 37,23 | 27,40 | 31,57 | 86,80 | 5,78 | 21,2 / 34,3 |
| Gộp 40.500 lượt | 45,01 | 26,64 | 33,47 | 88,23 | 4,07 | 21,3 / 34,8 |
| **37.776 cặp duy nhất** | **45,73** | **26,72** | **33,73** | **89,26** | **3,62** | **21,3 / 34,7** |

Bảng chính dùng lần đầu mỗi cặp theo thứ tự tên ZIP và member. Có 1.033 TP, 1.226 FP, 2.833 FN, 32.684 TN. Dự đoán toàn âm cũng đạt 89,77% accuracy do mất cân bằng. Đọc F1, recall và FMR cùng nhau. Gộp mọi lượt cho 1.199 TP, 1.465 FP, 3.301 FN, 34.535 TN.

### Phân tích lỗi

`local/wdc_errors.jsonl` có 4.766 lượt sai. Lọc `first=true` để lấy 4.059 lỗi duy nhất. Dùng setting và row (từ 1) để tra lại ZIP. Nhóm lỗi mô tả nhánh xử lý đầu tiên phù hợp, chưa chứng minh quan hệ nhân quả.

- **1.226 FP** gồm 1.191 cặp tương tự cao và 35 cặp có tập token bao hàm nhau. Ví dụ 12401832/22745274 khác 2 TB và 4 TB vẫn đạt 82,86. Cặp 34638630/22391788 có thêm RM 2U vẫn đạt 100. Theo lượt, toàn bộ 1.465 FP nằm trong 27.000 âm khó (FMR 5,43%), 0/9.000 âm khác. Ba cặp có cờ khó thay đổi giữa các file nên chỉ phân tích cờ theo lượt.
- **2.833 FN** gồm 1.372 ca vùng review không có xung đột regex, 1.002 ca tương tự thấp, 444 xung đột model, 6 size và 9 màu. Cặp 60952723/15712105 ghi PFI102Y và PFI-102Y bị chặn ở 0. Cặp 77279258/66575351 cùng mã AM-5AC21-60 nhưng ngôn ngữ khác, đạt 78,26. Cặp 67406272/51143371 có thể kích hoạt size qua chữ S trong GB/s và M trong M.2.
- Cần kiểm tra chất lượng nhãn trước khi diễn giải trần recall. Cặp 96573605/3237585 có nhãn dương dù một phía ghi Red 500 GB, phía kia Blue 1 TB. Giữ nguyên nhãn và mẫu.
- 2.083 cặp gs cũng có trong hợp train/valid toàn bộ ZIP. Trong từng ZIP 20/50/80, giao train–gs là 140/167/190 và valid–gs là 31/35/37. Giao train–valid đều bằng 0 trong từng ZIP. Baseline không học từ dữ liệu. Giai đoạn sau cần khóa gs, loại giao khỏi phần phát triển trước khi học, giữ nguyên mọi ca test.

## Three-Way Matching · mô phỏng riêng

Bản 1.1.0, seed 42. 2.500 case ID duy nhất, 2.000 train, 500 test, 13 scenario và 14 loại nếu tính cả none. Đối chiếu hai JSONL với ground_truth.json theo ID, split, nhãn, danh sách file, nội dung chứng từ, dòng và SKU được gắn nhãn. **0/7.500 chứng từ gốc có mặt**. Không có phép đo OCR hoặc đối soát ba bên đầu cuối.

Theo ngoại lệ đã được cho phép, mô phỏng OCR hoàn hảo bằng trường chứng từ trong `ground_truth_json`. PO cung cấp số PO, điều khoản, thuế suất và các dòng. Invoice cung cấp điều khoản, thuế suất, SKU, mô tả, số lượng, đơn giá và thành tiền gốc từng dòng. Không tính lại thành tiền đầu vào. Gán USD hai phía vì thiếu currency, evidence giả một trang, ngưỡng giá strict 0%. Không chấm khả năng nhận diện tiền tệ, vị trí OCR hoặc dung sai tổng hóa đơn. Không truyền scenario, nhãn, verdict, chi tiết sai lệch, alt_description, GRN, hóa đơn trùng hay metadata vào engine.

Chạy engine cho mọi ca, chỉ chấm 1.075/2.500 ca (43%) có ngữ nghĩa tương thích. Đơn vị sai lệch là bộ (case_id, code, line), micro P/R/F1, sai dòng tính cả FP và FN. Severity được phản ánh riêng qua decision. Chuyển strict APPROVED thành PASS, HOLD_* thành REVIEW vì cần tạm giữ để xem xét. Đây là quy ước đánh giá. Chỉ số phụ gộp REVIEW và REJECT thành chặn thanh toán. Không suy diễn HOLD thành REJECT để tăng accuracy.

| Phạm vi | N | TP / FP / FN | P / R / F1 (%) | Decision đúng | P50 / P95 µs |
|---|---:|---:|---:|---:|---:|
| Train | 860/2.000 | 420 / 0 / 0 | 100 / 100 / 100 | 440/860 (51,16%) | 20,8 / 29,4 |
| **Test** | **215/500** | **105 / 0 / 0** | **100 / 100 / 100** | **110/215 (51,16%)** | **22,3 / 31,3** |
| Test sạch | 110 | 0 / 0 / 0 | — | 110/110 | 19,8 / 28,3 |
| unit_price_hike → PRICE_VARIANCE | 50 | 50 / 0 / 0 | 100 / 100 / 100 | 0/50 | 23,0 / 31,8 |
| unapproved_over_shipment → QUANTITY_MISMATCH | 30 | 30 / 0 / 0 | 100 / 100 / 100 | 0/30 | 22,2 / 30,9 |
| unordered_line_item_on_invoice → OUT_OF_CONTRACT | 25 | 25 / 0 / 0 | 100 / 100 / 100 | 0/25 | 26,6 / 33,6 |

7.855 dòng PO và 7.980 dòng invoice đều có SKU, không lặp SKU trong từng chứng từ. Engine luôn đi nhánh SKU. Kết quả này không đo được fuzzy matching hoặc ảnh hưởng của OCR sai. Cả 105 lỗi quyết định test và 420 lỗi train đều là REVIEW → REJECT do ba mã trên mang Critical. Ví dụ CASE_0037 dòng 3 tăng từ 690 lên 799,09. Mã và dòng đúng, quyết định khác. PASS so với chặn đúng 215/215 test. Không có ca kỳ vọng REJECT trong phạm vi chấm. `local/three_way_errors.jsonl` lưu cả 525 lỗi.

### 1.425 ca ngoài phạm vi (57%)

| Loại | Train | Test | Thiếu trong v1 hoặc khác ngữ nghĩa |
|---|---:|---:|---|
| short_shipment_overbilled | 200 | 50 | Số lượng thực nhận theo GRN |
| damaged_goods_billed | 120 | 30 | Số lượng được kho chấp nhận |
| partial_delivery_properly_billed | 120 | 30 | GRN và chính sách cho phép giao từng phần |
| missing_warehouse_receipt | 100 | 25 | Kiểm tra hiện diện GRN |
| duplicate_invoice_submission | 100 | 25 | Lịch sử hóa đơn |
| wrong_po_reference | 38 | 6 | Quy tắc so số tham chiếu PO |
| vendor_entity_mismatch | 42 | 14 | Định danh nhà cung cấp |
| unapproved_freight_charge | 140 | 35 | Cước vận chuyển |
| minor_freight_within_tolerance | 160 | 40 | Dung sai cước và tổng tiền |
| invoice_arithmetic_error | 120 | 30 | Tổng toàn hóa đơn, engine chỉ kiểm phép nhân từng dòng |

## Đề xuất trước giai đoạn 3

1. Giữ đường SKU chính xác. Thử chuẩn hóa dấu phân cách mã model, đơn vị và khoảng trắng trước fuzzy. Chi phí tuyến tính theo chiều dài văn bản. Kiểm tra nguy cơ gộp nhầm model.
2. Trích thuộc tính dung lượng, biến thể và mã model theo ngữ cảnh. Thử kết hợp với điểm token và ngưỡng review trên validation. Chi phí thêm vài lượt quét chuỗi. Đo FMR trên âm khó và tải review cùng recall. Chưa có cơ sở để hạ ngưỡng toàn cục.
3. Chỉ thử semantic cho ca còn mơ hồ sau bước trên. Cần đo thêm chi phí encoder, bộ nhớ và P95 CPU. Ưu tiên thí nghiệm tách từng thành phần và giữ cùng adapter, tập test, phần cứng.
4. Thống nhất ý nghĩa HOLD với nhóm nghiệp vụ trước khi đổi quyết định. Ba mã Critical hiện bị ràng buộc bởi error_codes v1. Không tự hạ severity. Cần thêm đầu vào độc lập cho OCR, SKU thiếu/sai và luật ba bên trước khi suy rộng.

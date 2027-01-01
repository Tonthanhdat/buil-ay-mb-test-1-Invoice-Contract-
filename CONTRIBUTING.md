# Quy ước nhóm

| Thành viên | Nhánh | Phạm vi | Kiểm tra trước PR |
|---|---|---|---|
| 1 • OCR và bbox | feat/ocr-… | services/ocr/ | So với mock_ocr_output.json, kiểm tra source, trang, bbox và số thập phân |
| 2 • Matching và rules | feat/compliance-… | services/compliance/ | Chạy tests/test_rules.py, đề xuất mã mới trong error_codes.json |
| 3 • Orchestrator | feat/api-… | apps/api/, db/ | Giữ session_id, HTTP status, kiểm thử API và cập nhật OpenAPI khi đổi endpoint |
| 4 • UI và eval | feat/ui-… hoặc eval/… | apps/web/, eval/ | Chạy ?mock trước khi nối API, kiểm tra cuộn trang và make eval |
| Cả nhóm | contract/v1-… | contracts/models.py, contracts/v1/, scripts/contracts.py | Đủ xác nhận của cả 4 người trước khi merge vào main |

## Quy trình

1. Từ main đã đồng bộ, tạo nhánh riêng, ví dụ `git switch -c feat/ocr-normalize-bbox`. Giữ PR tập trung vào phần phụ trách.
2. Nếu thay đổi định dạng đầu ra, mở PR contract trước. Người 1 phối hợp người 2 và 3, không tự sửa JSON chung. Người 2 chốt mã nghiệp vụ. Dùng contracts/v1/fixtures/ làm nguồn duy nhất cho UI và test.
3. Sửa model tại contracts/models.py, cập nhật error_codes.json nếu cần, rồi chạy `.venv/bin/python -m scripts.contracts --generate` để tạo lại schema, OpenAPI, fixture OCR, kết quả mẫu và hai ảnh. Đọc diff trước khi commit. Bảo đảm cập nhật fixture khi sửa hình dạng output. Nếu sửa logic, phối hợp người 3 tăng VERSION trong apps/api/main.py để tránh cache cũ.
4. Chạy `make check`. Dùng mẫu PR trong .github/pull_request_template.md. Với contract, ghi nhận đủ bốn xác nhận, bao gồm xác nhận của tác giả nếu thuộc nhóm. Quy tắc review thực hiện thủ công cho đến khi nhóm cấu hình repository.
5. Commit theo `type(scope): mô tả ngắn`.

```text
feat(ocr): normalize bbox to 0..1
fix(compliance): block brand mismatch for SOW-37451664
chore(contract): bump session payload v1.1
```

## Việc có thể triển khai song song

- Người 1 bổ sung fixture scan, trang trộn text và ảnh, bảng nhiều dòng.
- Người 2 bổ sung đối soát tổng số lượng khi một mặt hàng tách nhiều dòng và kiểm thử thêm mã model.
- Người 3 bổ sung timeout, khôi phục job và thông tin người duyệt.
- Người 4 bổ sung tập đánh giá từ hóa đơn đã ẩn danh, tách số liệu PDF text và scan.

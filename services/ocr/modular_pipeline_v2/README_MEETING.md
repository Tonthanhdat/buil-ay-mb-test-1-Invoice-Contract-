# Trao đổi với thầy về hướng phát triển OCR báo cáo tài chính Việt Nam

[Mở ảnh chạy thử và kết quả](README_RESULTS.md) · [Báo cáo và paper đã đọc](README_REPORT.md) · [Lệnh demo](#4-lệnh-demo) · [Lệnh cài đặt và tải dữ liệu](#6-cài-đặt-và-tải-dữ-liệu)

## 1. Cách trình bày trong một phút

> Thưa thầy, em đã chạy hai nhánh trên cùng 1.000 ảnh bảng tài chính. Nhánh Flat tìm vị trí dòng khá tốt nhưng còn mất dấu tiếng Việt. Nhánh TableMagic dựng được Excel nhưng có trường hợp đưa số tiền vào sai cột. Em muốn thử giữ bộ phát hiện chữ, thay bộ đọc tiếng Việt, rồi ghép kết quả vào các ô bảng. Em định đánh giá bằng tỷ lệ số tiền đúng cả giá trị, khoản mục và kỳ báo cáo. Theo thầy, hướng này có phù hợp với phạm vi đề tài không ạ? Em nên tập trung vào OCR và cấu trúc bảng hay cần làm tiếp đến bộ dữ liệu hỏi đáp tài chính?

**Ba việc cần chốt sau buổi gặp** là đầu ra chính của đề tài, thí nghiệm ưu tiên và tiêu chí đánh giá. Các số liệu dưới đây thuộc V1, được giữ làm mốc so sánh cho V2.

## 2. Bằng chứng để trình bày

| Cùng 1.000 ảnh VietFinTab, 13 mã doanh nghiệp | Flat PP-OCRv6 | TableMagic |
|---|---:|---:|
| Hmean ở IoU ≥ 0,5, đo vị trí dòng ↑ | 98,68% | 19,73% |
| CER trên dòng đã ghép, đo lỗi ký tự ↓ | 7,46% | 22,34% |
| CER tính cả dòng thiếu và dư ↓ | 8,92% | 123,05% |
| Dòng chứa số khớp hoàn toàn ↑ | 87,90% | 29,45% |

- **Mở [ảnh FPT](README_RESULTS.md#a-ảnh-bảng-vietfintab).** Flat ghép đúng vị trí 129/129 dòng, đọc đúng trọn vẹn 90 dòng. Ví dụ `Thuyết` thành `Thuyt`. Trên toàn tập, 14.606/16.971 dòng Flat đọc sai có chữ cái ngoài từ điển. Con số 86,06% mô tả nhóm lỗi, chưa dự báo mức cải thiện khi thay model.
- **Mở [PDF](235b2876_1792976300.pdf) và [Excel trang 1](docs/demo/pdf-1.xlsx).** Ở hàng CURRENT ASSETS, hai số tiền lọt vào cột mô tả và mã. PDF tiếng Anh này dùng để minh họa quy trình, chưa có nhãn chấm. [CSV 5 trang](docs/demo/pdf-regions.csv) có 45 vùng, gồm 5 bảng.
- **Giới hạn khi so sánh.** TableMagic bật UVDoc nên tọa độ có thể lệch ảnh gốc. Bộ chấm đang đo OCR theo dòng. Chưa có điểm cấu trúc bảng, độ chính xác từng ô tiền tệ hay tập kiểm thử độc lập.

## 3. Câu hỏi xin ý kiến thầy

### Nếu chỉ có 5 phút, ưu tiên ba câu này

1. **Phạm vi.** “Thầy muốn đầu ra cuối là bảng Excel/JSON đúng từng ô, hay bộ dữ liệu instruction cho hỏi đáp tài chính? Nếu làm cả hai, phần nào cần đóng góp nghiên cứu chính ạ?”
2. **Phương pháp.** “Em giữ detector PP-OCRv6, so sánh các bộ đọc trên cùng ảnh dòng, rồi ghép chữ vào ô TableMagic. Theo thầy, thiết kế này đủ để đánh giá đóng góp chưa, hay em cần đề xuất thêm thuật toán ghép ô hoặc fine-tune model?”
3. **Đánh giá.** “Em dự định giữ riêng một số doanh nghiệp hoặc năm báo cáo để kiểm thử và gán nhãn thủ công các ô tiền tệ. Thầy thấy nên chọn bao nhiêu báo cáo, bao nhiêu ô và lấy chỉ số nào làm tiêu chí chính ạ?”

### Khi thầy muốn trao đổi sâu hơn

| Thứ tự đề xuất | Câu hỏi có thể hỏi trực tiếp | Thí nghiệm hoặc quyết định cần chốt |
|---|---|---|
| 1. Nhận dạng tiếng Việt | “Em có nên so VietOCR, latin_PP-OCRv5_mobile_rec và PP-OCRv6 trên cùng crop chuẩn trước khi quyết định huấn luyện lại không ạ?” | Kiểm tra từ điển, đo CER riêng cho dòng tiếng Việt và dòng số. Lặp lại với crop detector để tách lỗi cắt vùng. Tham khảo [SVTR](https://arxiv.org/abs/2205.00159) |
| 2. Tiền xử lý | “Với bảng scan phẳng, em có nên tắt riêng UVDoc để kiểm tra nguyên nhân Hmean thấp, rồi mới so hai bộ OCR không ạ?” | Giữ cố định ảnh, model và chỉnh hướng. So lớp phủ bbox, số cặp ghép và CER |
| 3. Ghép chữ vào ô | “Với bảng ít đường kẻ hoặc ô gộp, em nên bắt đầu bằng độ giao giữa hộp chữ và ô, rồi bổ sung ràng buộc hàng/cột như thế nào ạ?” | So TableMagic gốc với cấu trúc giữ nguyên và OCR thay thế. Tham khảo [GTE](research/PAPER_REVIEW.md) |
| 4. Chỉ số | “Thầy có đồng ý dùng GriTS-Top hoặc TEDS-Struct cho cấu trúc, rồi chấm riêng số tiền đúng cả dấu âm, đơn vị và cột năm không ạ?” | Xác nhận nhãn XML đủ cho phép đo nào, bổ sung nhãn ô còn thiếu. Tham khảo [GriTS](https://arxiv.org/abs/2203.12555) |
| 5. Đối chứng VLM | “Có cần so với một VLM trên cùng tập kiểm thử không ạ? Nếu cần, nhóm có GPU cho mô hình lớn hơn giới hạn 4 GB của máy em không?” | Thống nhất model, ngân sách, thời gian mỗi trang và VRAM |
| 6. Ứng dụng | “Nếu nối với project_to_format_data, em có thể xuất JSON giữ trang, ô, năm và Markdown thay cho TXT phẳng không ạ? Câu trả lời có cần dẫn về ô nguồn không?” | Chốt schema, giữ dấu âm, ngoặc và %. Xác nhận quyền gửi tài liệu tới API trước khi dùng Gemini |

**Đề xuất của em nếu thời gian hạn chế.** Khóa tập kiểm thử mới trước khi tinh chỉnh. Ưu tiên tiếng Việt và ghép đúng ô. Dùng JSON/Excel có thể đối chiếu với ảnh làm đầu ra. Chỉ mở rộng sang sinh hỏi đáp khi số liệu đã được kiểm chứng. Các phương án thay recognizer, ghép ô mới và chấm GriTS vẫn đang ở bước đề xuất.

## 4. Lệnh demo

Nếu thầy muốn xem ngay, mở [kết quả lưu sẵn](README_RESULTS.md). Các lệnh dưới đây dành cho Bash trên WSL, chạy trong cùng terminal. Máy mới cần làm mục 6 trước. Bắt đầu tại thư mục gốc OCR.

```bash
cd experiments/modular_pipeline_v2
source .venv/bin/activate
export LD_LIBRARY_PATH="/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
nvidia-smi
python -c "import paddle; print(paddle.__version__, paddle.set_device('gpu:0'), paddle.ones([1]).place)"
id=FPT_CN_2023_11
img="data/VietFinTab_FPT/images/FPT/$id.jpg"
gt="data/VietFinTab_FPT/contents/FPT/$id.json"
pdf=235b2876_1792976300.pdf
ds=data/VietFinTab_benchmark
out="outputs/meeting-$(date +%Y%m%d-%H%M%S)"
echo "$out"
```

### Ảnh bảng và PDF

```bash
python run_pipeline.py "$img" --mode table --device gpu:0 --output-dir "$out/fpt"
python run_pipeline.py "$pdf" --mode page --dpi 200 --device gpu:0 --output-dir "$out/pdf"
cat "$out/fpt/run_manifest.json"
cat "$out/pdf/stages/pages/page_0001/stages/07_merged/regions.csv"
find "$out" -name '*.xlsx'
```

### Kiểm tra từng nhánh trên ảnh FPT

```bash
flat="$out/fpt/stages/02_ocr_flat/result_01"
table="$out/fpt/stages/03_table_structure/result_01"
python check_outputs.py --gt "$gt" --flat "$flat/${id}_res.json" \
  --table "$table/${id}_res.json" --html "$table/${id}_table_1.html" --min-iou 0.5
```

### Thử tắt UVDoc trên một ảnh

```bash
python run_tablemagic_ablation.py "$img" --device gpu:0 --output-dir "$out/no-unwarp"
ab="$out/no-unwarp/stages/03_table_structure_no_unwarp/result_01"
python check_outputs.py --gt "$gt" --flat "$flat/${id}_res.json" \
  --table "$ab/${id}_res.json" --html "$ab/${id}_table_1.html"
```

Chỉ thêm `--table-coordinates-source` vào lệnh kiểm tra cuối sau khi xác nhận crop không bị xoay và hộp cùng hệ tọa độ GT. Script này xử lý từng ảnh. Runner toàn tập chưa có tùy chọn tắt UVDoc cho TableMagic.

### Chạy riêng các pipeline Paddle để đối chiếu

```bash
python run_ppstructure.py "$img" --task table --device gpu:0 --output-dir "$out/table-only"
python run_ppstructure.py "$pdf" --task page --device gpu:0 --output-dir "$out/ppstructure"
python run_pipeline.py "$pdf" --mode page --unwarp --device gpu:0 --output-dir "$out/page-unwarp"
```

Lệnh cuối bật UVDoc cấp trang. PP-StructureV3 có thể tải thêm model và cần kiểm tra VRAM.

## 5. Benchmark và chấm điểm

Từ V2, dùng các biến ở mục 4. Mỗi lần chạy lại, đặt tên thư mục mới để giữ kết quả trước.

```bash
# Kiểm tra nhanh
python benchmark/run_benchmark.py --dataset "$ds" --device gpu:0 --branches both \
  --limit 5 --output-dir "$out/smoke"
python benchmark/evaluate_ocr.py --run-dir "$out/smoke" --iou 0.5

# Chạy toàn bộ mẫu có nhãn
python benchmark/run_benchmark.py --dataset "$ds" --device gpu:0 --branches both \
  --output-dir "$out/full"
python benchmark/evaluate_ocr.py --run-dir "$out/full" --iou 0.5
head -5 "$out/full/metrics_per_sample.csv"

# Chạy riêng cùng một nhóm mẫu
for branch in flat table; do
  python benchmark/run_benchmark.py --dataset "$ds" --device gpu:0 --branches "$branch" \
    --start 0 --limit 5 --output-dir "$out/$branch"
  python benchmark/evaluate_ocr.py --run-dir "$out/$branch" --iou 0.5
done
```

`--start` tính từ 0. Kiểm tra số mẫu thực chấm trong `metrics.json`. Kết quả cũ ở `outputs/benchmark/vietfintab-full-gpu/`. Lệnh chấm lại sẽ cập nhật hai file metrics trong thư mục được chọn.

## 6. Cài đặt và tải dữ liệu

### Máy mới dùng Linux x86_64, Python 3.12 và driver hỗ trợ CUDA 12.6

Từ thư mục gốc OCR. Bỏ qua khối này nếu đang dùng venv GPU đã cài của V2.

```bash
cd experiments/modular_pipeline_v2
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install paddlepaddle-gpu==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
python -m pip install -r benchmark/requirements.txt pymupdf
python -m pip check
export LD_LIBRARY_PATH="/usr/lib/wsl/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
python download_models.py --device gpu:0
```

### Tải dữ liệu từ thư mục V2

Các lệnh là lựa chọn theo nhu cầu. Mẫu FPT và tập OCR đủ cho demo và benchmark. Các nhánh cùng dùng thư mục data ở gốc.

```bash
python ../../scripts/restore_data.py --sample
python benchmark/download_vietfintab.py --output-dir data/VietFinTab_benchmark

# Tùy chọn mở rộng
python ../../scripts/restore_data.py
python ../../scripts/restore_data.py --annual
python benchmark/download_vietfintab.py --all-images --output-dir data/VietFinTab_benchmark
```

### Xuất bản xem dữ liệu và tra cứu tham số

```bash
python -m pip install pyarrow openpyxl pillow
view="outputs/views-$(date +%Y%m%d-%H%M%S)"
python ../../scripts/export_financial_ocr_view.py --out "$view/vnpdf"
python ../../scripts/export_vietfintab_excel.py --out "$view/fpt"
python run_pipeline.py --help
python benchmark/run_benchmark.py --help
python benchmark/evaluate_ocr.py --help
```

Các bản xuất phục vụ xem dữ liệu. Notebook sinh instruction là dự án riêng và chưa có lệnh tích hợp trực tiếp trong V2.

## 7. Ghi lại ý kiến thầy

| Nội dung cần thống nhất | Ý kiến thầy |
|---|---|
| Phạm vi và đóng góp chính | |
| Model và phương pháp đối chứng | |
| Tập kiểm thử và số mẫu cần gán nhãn | |
| Chỉ số chính và mục tiêu | |
| Có tích hợp project_to_format_data hay không | |
| Kết quả cần mang đến buổi sau và thời hạn | |

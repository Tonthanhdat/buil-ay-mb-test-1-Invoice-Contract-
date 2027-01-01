"""Execute v2 Flat OCR in its own interpreter, exchanging files only."""

import json
import os
import sys
from pathlib import Path

V2 = Path(__file__).resolve().parent / "modular_pipeline_v2"
sys.path.insert(0, str(V2))
sys.path.insert(0, str(V2 / "benchmark"))

from evaluate_ocr import prediction_records
from pipeline.common import result_data
from pipeline.models import load_paddle


def main(folder):
    _, _, PaddleOCR, _ = load_paddle()
    models = Path(os.environ["INVOICE_OCR_MODELS"])
    model = PaddleOCR(
        device=os.getenv("INVOICE_OCR_DEVICE", "cpu"),
        text_detection_model_dir=str(models / "PP-OCRv6_medium_det"),
        text_recognition_model_dir=str(models / "PP-OCRv6_medium_rec"),
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        text_detection_model_name="PP-OCRv6_medium_det",
        text_recognition_model_name="PP-OCRv6_medium_rec",
        enable_mkldnn=False,
        cpu_threads=4,
    )
    for image in sorted(folder.glob("*.png")):
        records = []
        for result in model.predict(input=str(image)):
            records.extend(prediction_records(result_data(result)))
        image.with_suffix(".json").write_text(json.dumps(records, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))

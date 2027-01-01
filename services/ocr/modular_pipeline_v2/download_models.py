"""Initialize the modular models sequentially to populate Paddle's cache."""
import argparse
import gc

from pipeline.models import load_paddle, table_pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="gpu:0")
    device = parser.parse_args().device
    preprocess, layout, ocr, tables = load_paddle()
    for name, build in [
        ("PP-OCRv6", lambda: ocr(
            device=device, use_doc_orientation_classify=False,
            use_doc_unwarping=False, use_textline_orientation=False,
            text_detection_model_name="PP-OCRv6_medium_det",
            text_recognition_model_name="PP-OCRv6_medium_rec")),
        ("TableMagic", lambda: table_pipeline(tables, device)),
        ("PP-DocLayoutV4", lambda: layout(model_name="PP-DocLayoutV4", device=device)),
        ("Orientation + UVDoc", lambda: preprocess(
            device=device, use_doc_orientation_classify=True, use_doc_unwarping=True)),
    ]:
        print(name, flush=True)
        model = build()
        del model
        gc.collect()


if __name__ == "__main__":
    main()

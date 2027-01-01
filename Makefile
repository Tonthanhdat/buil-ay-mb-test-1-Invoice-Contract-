PY = .venv/bin/python
.PHONY: setup ocr build run test eval check contracts
setup:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.lock
	npm --prefix apps/web ci

ocr:
	mkdir -p data/tessdata
	curl -fL https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata -o data/tessdata/eng.traineddata

build:
	npm --prefix apps/web run build

run: build
	$(PY) -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000

test:
	$(PY) -m unittest discover -v

eval:
	$(PY) -m eval.run_eval

contracts:
	$(PY) -m scripts.contracts

check: contracts test eval build

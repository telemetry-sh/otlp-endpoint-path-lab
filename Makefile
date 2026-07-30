PYTHON ?= python3
PKL ?= pkl

.PHONY: check model-test python-test js-test run

check: model-test python-test js-test

model-test:
	@$(PKL) eval -f json -p requestCount=12000 -p spansPerRequest=8 -p rolloutPercent=40 -p batchSize=512 -p traceOverrideEnabled=true -p overrideIncludesPath=false -p prefixEnabled=true model/endpoints.pkl | $(PYTHON) -c 'import json,sys; result=json.load(sys.stdin); assert result["summary"]["rejectedSpans"] == 38400; assert result["summary"]["traceCoverageBps"] == 6000; assert result["signals"]["traces"]["statusCode"] == 404; print("Pkl model assertions passed")'

python-test:
	@PKL_BIN=$(PKL) PYTHONPATH=. $(PYTHON) -m unittest discover -s tests -v
	@$(PYTHON) -m compileall -q service tests

js-test:
	@node --check public/app.js
	@echo "Browser JavaScript syntax passed"

run:
	@PKL_BIN=$(PKL) PYTHONPATH=. $(PYTHON) -m service.server

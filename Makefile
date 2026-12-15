QCC ?= qcc
TARGET ?= gcc_ntox86_64
WARN = -Wall -Wextra -Werror
QFLAGS = -V$(TARGET) -std=gnu11 -O2 $(WARN) -Iinclude
PYTHON ?= python3
COUNT ?= 100
CONTROL_US ?= 10000
DEADLINE_US ?= 5000
.PHONY: qnx test demo clean

qnx: build/inversion build/inversiond

build:
	mkdir -p $@

build/inversion: src/main.c src/workload.c src/analysis.c include/inversion.h | build
	$(QCC) $(QFLAGS) $(filter %.c,$^) -o $@

build/inversiond: src/inversiond.c | build
	$(QCC) $(QFLAGS) $< -o $@

build/test_analysis: tests/test_analysis.c src/analysis.c include/inversion.h | build
	$(CC) -std=c11 -O2 $(WARN) -Iinclude $(filter %.c,$^) -o $@

test: build/test_analysis
	./build/test_analysis
	$(PYTHON) -m unittest discover -s tests

demo: qnx
	$(PYTHON) scripts/demo.py --count $(COUNT) --control-us $(CONTROL_US) --deadline-us $(DEADLINE_US)

clean:
	rm -rf build

.PHONY: replay live
replay:
	$(PYTHON) host/render.py build/replay --replay
	@echo "Verified report: build/replay/index.html"

live: qnx
	$(PYTHON) host/render.py build/live --live
	$(PYTHON) host/server.py

SWEEP_COUNT ?= 25
LEVELS ?= 0,1000,2000,3000,4000,4500,4750,5000,6000,8000,10000
REGRESSION_FLAGS ?=

.PHONY: sweep regression regression-replay
sweep: qnx
	$(PYTHON) scripts/sweep.py --count $(SWEEP_COUNT) --deadline-us $(DEADLINE_US) --levels "$(LEVELS)"
	$(PYTHON) host/render.py build/sweep --sweep
	@echo "Verified sweep: build/sweep/index.html"

regression: demo
	$(PYTHON) host/regression.py build/results --deadline-us $(DEADLINE_US) $(REGRESSION_FLAGS)

regression-replay:
	$(PYTHON) host/regression.py docs/evidence $(REGRESSION_FLAGS)

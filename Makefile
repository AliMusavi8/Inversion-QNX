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

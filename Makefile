CC ?= cc
CFLAGS ?= -O2
WARN = -std=c17 -Wall -Wextra -Wpedantic -Werror
CURL_CFLAGS = $(shell pkg-config --cflags libcurl)
CURL_LIBS = $(shell pkg-config --libs libcurl)
PROGRAMS = github-branch heartbeat-check heartbeat-summary mock-mail mail-filter mail-fetch mail-send

.PHONY: all test sanitize clean install
PREFIX ?= $(HOME)/.local
CONFIG_HOME ?= $(HOME)/.config
all: $(PROGRAMS)
	@if [ -f weather/Makefile ]; then $(MAKE) -C weather all; fi
	@if [ -f deliveries/Makefile ]; then $(MAKE) -C deliveries all; fi
	@if [ -f briefing/Makefile ]; then $(MAKE) -C briefing all; fi
github-branch: github-branch.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(CURL_CFLAGS) $< $(LDFLAGS) $(CURL_LIBS) -o $@
mail-send: mail-send.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(CURL_CFLAGS) $< $(LDFLAGS) $(CURL_LIBS) -o $@
mail-fetch: mail-fetch.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(CURL_CFLAGS) $< $(LDFLAGS) $(CURL_LIBS) -o $@
mock-mail: mock-mail.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(CURL_CFLAGS) $< $(LDFLAGS) $(CURL_LIBS) -o $@
heartbeat-check: heartbeat-check.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $< $(LDFLAGS) -o $@
heartbeat-summary: heartbeat-summary.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $< $(LDFLAGS) -o $@
mail-filter: mail-filter.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $< $(LDFLAGS) -o $@
test: all
	sh test.sh
	sh test-summary.sh
	sh test-github-branch.sh
	python3 test-mock.py
	python3 test-filter.py
	@if [ -f weather/Makefile ]; then $(MAKE) -C weather test; fi
	@if [ -f deliveries/Makefile ]; then $(MAKE) -C deliveries test; fi
	@if [ -f briefing/Makefile ]; then $(MAKE) -C briefing test; fi
	@if [ -f heartbeat/test-publish.py ]; then python3 heartbeat/test-publish.py; fi
	python3 pdf/test-preview.py
	sh install/test-install.sh
install: test
	sh install/install.sh "$(PREFIX)" "$(CONFIG_HOME)"
sanitize:
	$(MAKE) clean
	$(MAKE) test CFLAGS="-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer"
	$(MAKE) clean
clean:
	rm -f $(PROGRAMS) test-output.tmp summary-output.tmp
	@if [ -f weather/Makefile ]; then $(MAKE) -C weather clean; fi
	@if [ -f deliveries/Makefile ]; then $(MAKE) -C deliveries clean; fi
	@if [ -f briefing/Makefile ]; then $(MAKE) -C briefing clean; fi

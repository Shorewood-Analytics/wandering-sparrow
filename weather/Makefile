CC ?= cc
CFLAGS ?= -O2
CSTD ?= c17
WARN = -std=$(CSTD) -Wall -Wextra -Wpedantic -Werror
.PHONY: all test sanitize clean
all: airnow-select airnow-site
airnow-select: airnow-select.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $$(pkg-config --cflags libcurl) $< $(LDFLAGS) $$(pkg-config --libs libcurl) -o $@
airnow-site: airnow-site.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $$(pkg-config --cflags libcurl) $< $(LDFLAGS) $$(pkg-config --libs libcurl) -lm -o $@
test: all
	sh -n weather.sh
	python3 test-weather.py
sanitize:
	$(MAKE) clean
	$(MAKE) test CFLAGS="-O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer"
	$(MAKE) clean
clean:
	rm -f airnow-select airnow-site

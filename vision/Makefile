CC ?= cc
CFLAGS ?= -O2
CSTD ?= c17
WARN = -std=$(CSTD) -Wall -Wextra -Wpedantic -Werror
.PHONY: all test clean
all: frame-diff
frame-diff: frame-diff.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $< $(LDFLAGS) -o $@
test: all
	python3 test-diff.py
clean:
	rm -f frame-diff

CC ?= cc
AR ?= ar
CXX ?= c++
CFLAGS ?= -O2
CSTD ?= c17
WARN = -std=$(CSTD) -Wall -Wextra -Wpedantic -Werror
.PHONY: all test abi tsan clean
all: libwsp_pool.a
wsp_pool.o: wsp_pool.c wsp_pool.h
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) -pthread -c $< -o $@
libwsp_pool.a: wsp_pool.o
	$(AR) rcs $@ $<
test-pool: test-pool.c libwsp_pool.a
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) -pthread $< libwsp_pool.a $(LDFLAGS) -o $@
test: test-pool
	./test-pool
test-abi: test-abi.cpp libwsp_pool.a
	$(CXX) -std=c++17 -Wall -Wextra -Werror -pthread $< libwsp_pool.a $(LDFLAGS) -o $@
abi: test-abi
	./test-abi
tsan:
	$(MAKE) clean
	$(MAKE) test CFLAGS="-O1 -g -fsanitize=thread -fno-omit-frame-pointer"
	$(MAKE) clean
clean:
	rm -f wsp_pool.o libwsp_pool.a test-pool test-abi

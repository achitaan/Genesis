ifneq ($(wildcard ../v07/.deps/include/z3++.h),)
CPPFLAGS += -I../v07/.deps/include
LIBS ?= -l:libz3.so.4
endif
CXXFLAGS ?= -std=c++20 -O2 -Wall -Wextra
LIBS ?= -lz3
LLVM ?= -l:libLLVM.so.19.1
all: genesis runtime.o
genesis: main.cpp infer.hpp parse.hpp verify.hpp join.hpp llvm.hpp object.hpp runtime.hpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) main.cpp -o $@ $(LIBS) $(LLVM)
runtime.o: Makefile runtime.cpp runtime.hpp decimal.hpp services.hpp http.hpp
	$(CXX) $(CXXFLAGS) -O3 -fno-semantic-interposition -ffunction-sections -fdata-sections -fPIC -c runtime.cpp -o $@
test: all
	python3 test.py
.PHONY: all test apps browser
apps: all
	python3 -B apps.py
browser: all
	python3 -B apps.py --browser

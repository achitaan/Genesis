ifneq ($(wildcard .deps/include/z3++.h),)
CPPFLAGS += -I.deps/include
LIBS ?= -l:libz3.so.4
endif
CXX ?= g++
CXXFLAGS ?= -O2 -std=c++20 -Wall -Wextra
LIBS ?= -lz3
genesis: main.cpp parse.hpp verify.hpp runtime.hpp
	@{ echo 'constexpr const char* runtime_text=R"GENESIS('; cat runtime.hpp; echo ')GENESIS";'; } > embedded.inc
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) main.cpp -o $@ $(LIBS)
test: genesis
	python3 test.py

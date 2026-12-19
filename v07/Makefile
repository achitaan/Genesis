CXX ?= g++
CXXFLAGS ?= -O2 -std=c++20 -Wall -Wextra
LIBS ?= -lz3
genesis: main.cpp parse.hpp verify.hpp runtime.hpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) main.cpp -o $@ $(LIBS)
test: genesis
	python3 test.py

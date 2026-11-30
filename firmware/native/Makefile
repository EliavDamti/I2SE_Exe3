# Host build of the dispatcher: `make` -> build/esp_emulator
CXX ?= g++
CXXFLAGS ?= -std=c++11 -O2 -Wall -Wextra -I../lib/dispatcher

build/esp_emulator: emulator.cpp ../lib/dispatcher/dispatcher.h ../lib/dispatcher/protocol.h
	@mkdir -p build
	$(CXX) $(CXXFLAGS) -o $@ emulator.cpp

clean:
	rm -rf build

.PHONY: clean

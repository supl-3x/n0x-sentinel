CC ?= cc
CPPFLAGS += -D_XOPEN_SOURCE=700 -D_POSIX_C_SOURCE=200809L -Iinclude
CFLAGS ?= -O2
CFLAGS += -std=c11 -Wall -Wextra -Werror -pedantic
LDLIBS += -lcrypto
SRC := $(wildcard src/*.c)
OBJ := $(SRC:.c=.o)
.PHONY: all clean test
all: sentinel
sentinel: $(OBJ)
	$(CC) $(LDFLAGS) -o $@ $^ $(LDLIBS)
$(OBJ): include/sentinel.h
clean:
	rm -f $(OBJ) sentinel
test: sentinel
	sh tests/test.sh

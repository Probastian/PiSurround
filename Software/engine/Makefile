CFLAGS ?= -O3 -ffast-math -fno-finite-math-only
CFLAGS += -std=gnu11 -Wall -Wextra -Wno-misleading-indentation $(shell pkg-config --cflags alsa libavcodec libavutil)
LIBAV = $(shell pkg-config --libs libavcodec libavutil) -lm
CORE = iec61937.c asrc.c dsp.c
HDR = iec61937.h asrc.h dsp.h
PREFIX ?= /usr/local
all: pisurroundd pisurround-offline
pisurroundd: main.c $(CORE) $(HDR)
	$(CC) $(CFLAGS) -o $@ main.c $(CORE) $(LIBAV) $(shell pkg-config --libs alsa) -lpthread
pisurround-offline: offline.c $(CORE) $(HDR)
	$(CC) $(CFLAGS) -o $@ offline.c $(CORE) $(LIBAV)
install: pisurroundd
	install -D -m755 pisurroundd $(DESTDIR)$(PREFIX)/bin/pisurroundd
clean:
	rm -f pisurroundd pisurround-offline
.PHONY: all install clean

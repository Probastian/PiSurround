CFLAGS ?= -O3 -ffast-math -fno-finite-math-only
CFLAGS += -std=gnu11 -Wall -Wextra -Wno-misleading-indentation $(shell pkg-config --cflags alsa libavcodec libavutil)
LIBAV = $(shell pkg-config --libs libavcodec libavutil) -lm
CORE = iec61937.c asrc.c dsp.c
HDR = iec61937.h asrc.h dsp.h sweep.h chime.h stream.h
PREFIX ?= /usr/local
all: pisurroundd pisurround-offline pisurround-analyze
pisurroundd: main.c chime.c stream.c $(CORE) $(HDR)
	$(CC) $(CFLAGS) -o $@ main.c chime.c stream.c $(CORE) $(LIBAV) $(shell pkg-config --libs alsa) -lpthread
pisurround-offline: offline.c $(CORE) $(HDR)
	$(CC) $(CFLAGS) -o $@ offline.c $(CORE) $(LIBAV)
pisurround-analyze: analyze.c sweep.h iec61937.h
	$(CC) $(CFLAGS) -o $@ analyze.c -lm
install: pisurroundd pisurround-analyze
	install -D -m755 pisurroundd $(DESTDIR)$(PREFIX)/bin/pisurroundd
	install -D -m755 pisurround-analyze $(DESTDIR)$(PREFIX)/bin/pisurround-analyze
clean:
	rm -f pisurroundd pisurround-offline pisurround-analyze
.PHONY: all install clean

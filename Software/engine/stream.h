// Sound that a program on this machine writes into a Unix socket: S16_LE, 48000 Hz, stereo. The buffer holds 200 ms, then the writer has to wait.
#pragma once
#include <stdatomic.h>
#define STREAM_RING 16384     // frames, power of two
#define STREAM_FULL 9600
#define STREAM_START 4800     // so much before it starts to play, so that a writer that works in real time may stumble
typedef struct {
    float buf[STREAM_RING][2]; _Atomic unsigned wr, rd, cut; _Atomic int live;    // cut: where the current client begins, live: it is still connected
    int run, waited;
    char path[108]; void (*heard)(const float *f, int n);                          // heard: gets everything that arrives, stereo
} stream;
int listen_on(const char *path);                       // Unix socket, only for the owner and the group. -1 = failed
void *stream_thread(void *s);                          // never ends
int stream_fill(stream *s);
int stream_pull(stream *s, float *out, int n);         // realtime side, never waits. Stereo. 0 = silence

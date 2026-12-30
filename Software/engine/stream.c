#define _GNU_SOURCE
#include "stream.h"
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>
int listen_on(const char *path) {
    struct sockaddr_un sa = { .sun_family = AF_UNIX }; if (strlen(path) >= sizeof sa.sun_path) { fprintf(stderr, "Socket: path too long\n"); return -1; }
    int ls = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0); strcpy(sa.sun_path, path); unlink(path);
    if (ls < 0 || bind(ls, (void *)&sa, sizeof sa) || chmod(path, 0660) || listen(ls, 8)) { perror("Socket"); if (ls >= 0) close(ls); return -1; }
    return ls;
}
int stream_fill(stream *s) { return (int)(atomic_load(&s->wr) - atomic_load(&s->rd)); }
void *stream_thread(void *arg) {
    stream *s = arg; int ls = listen_on(s->path), fd = -1, ending = 0, was = 0; size_t have = 0; if (ls < 0) return NULL;
    static _Thread_local unsigned char in[8192]; static _Thread_local float f[sizeof in / 4][2];
    for (;;) {
        // The writer has finished: play the rest, and only then hang up, so that it knows when everything has been heard. Without an output nothing moves, so not forever
        int left = stream_fill(s); if (ending && (left != was)) { was = left; ending = 1; }
        if (ending && (!left || ++ending > 200)) { close(fd); fd = -1; ending = 0; }
        int room = STREAM_FULL - left, wait = fd >= 0 && (ending || room < 256);       // full: look again soon, by then some of it has been played
        struct pollfd p[2] = {{ ls, POLLIN, 0 }, { wait ? -1 : fd, POLLIN, 0 }};
        if (poll(p, 2, wait ? 5 : -1) < 0 && errno != EINTR) { usleep(100000); continue; }
        if (p[0].revents) {
            int c = accept4(ls, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
            if (c >= 0) { if (fd >= 0) close(fd); fd = c; have = 0; ending = 0; atomic_store(&s->cut, atomic_load(&s->wr)); atomic_store(&s->live, 1); } else usleep(10000);
            continue;
        }
        if (!p[1].revents) continue;
        size_t max = (size_t)room * 4; if (max > sizeof in) max = sizeof in;
        ssize_t r = read(fd, in + have, max - have);
        if (r < 0 && (errno == EAGAIN || errno == EINTR)) continue;
        if (r <= 0) { ending = 1; was = -1; have = 0; atomic_store(&s->live, 0); continue; }        // half a frame at the end is dropped
        have += r; int n = have / 4; unsigned w = atomic_load(&s->wr);
        for (int i = 0; i < n; i++) for (int c = 0; c < 2; c++)
            f[i][c] = s->buf[(w + i) & (STREAM_RING-1)][c] = (int16_t)(in[4*i + 2*c] | in[4*i + 2*c + 1] << 8) / 32768.f;
        atomic_store(&s->wr, w + n); have -= 4 * n; memmove(in, in + 4 * n, have);
        if (s->heard && n) s->heard(f[0], n);
    }
}
int stream_pull(stream *s, float *out, int n) {
    int live = atomic_load(&s->live); unsigned r = atomic_load(&s->rd), c = atomic_load(&s->cut), w = atomic_load(&s->wr);
    int old = (int)(c - r) > 0, fill = (int)((old ? c : w) - r), k = fill < n ? fill : n, first = !s->run, last = old || fill <= n;
    memset(out, 0, sizeof(float) * 2 * n);
    if (old && !s->run) { atomic_store(&s->rd, c); s->waited = 0; return 0; }
    if (!s->run) {
        if (!fill) { s->waited = 0; return 0; }
        if (live && fill < STREAM_START && (s->waited += n) < STREAM_START) return 0;
    }
    for (int i = 0; i < k; i++) {                   // starts and ends softly, wherever the writer cuts it off
        float g = (first ? (float)i / k : 1) * (last ? 1 - (float)(i + 1) / k : 1); const float *b = s->buf[(r + i) & (STREAM_RING-1)];
        out[2*i] = b[0] * g; out[2*i+1] = b[1] * g;
    }
    s->run = !last; s->waited = 0; atomic_store(&s->rd, old ? c : r + k); return 1;
}

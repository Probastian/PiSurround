#include "chime.h"
#include <math.h>
#include <string.h>
#define FS 48000.f
// Rising = here, falling = gone, a double knock with a step up = pairing. {Hz, start, length in s}, the root is low, the overtones are for small speakers
static const struct { const char *name; struct { float f, at, len; } note[3]; } C[] = {
    {"on",         {{98, 0, .45f}, {147, .15f, .45f}, {196, .30f, .48f}}},
    {"off",        {{196, 0, .40f}, {147, .14f, .40f}, {98, .28f, .44f}}},
    {"pair",       {{165, 0, .20f}, {165, .15f, .20f}, {247, .30f, .34f}}},
    {"connect",    {{147, 0, .28f}, {220, .12f, .32f}}},
    {"disconnect", {{220, 0, .28f}, {147, .12f, .32f}}},
};
#define COUNT ((int)(sizeof C / sizeof *C))
int chime_find(const char *name) { for (int i = 0; i < COUNT; i++) if (!strcmp(name, C[i].name)) return i; return -1; }
void chime_start(chime *c, int id, int wait) {
    if (c->now && c->pos > 0) { c->next = id + 1; return; }
    c->now = id + 1; c->next = 0; c->pos = -wait; c->gain = 1;
}
static float note(float t, float f, float len) {
    if (t <= 0 || t >= len) return 0;
    const float w = 2 * (float)M_PI * f * t, up = .03f, down = len * .5f;
    float e = expf(-2.2f * t / len); if (t < up) e *= .5f - .5f * cosf((float)M_PI * t / up);
    if (len - t < down) e *= .5f - .5f * cosf((float)M_PI * (len - t) / down);
    return e * (sinf(w) + .4f * sinf(2 * w) + .15f * sinf(3 * w));
}
int chime_next(chime *c, float *out, int n) {
    if (!c->now) return 0;
    for (int i = 0; i < n; i++) {
        float x = 0, end = 0, t = c->pos / FS;
        if (c->now && ++c->pos > 0) {
            for (int k = 0; k < 3; k++) { const float at = C[c->now-1].note[k].at, len = C[c->now-1].note[k].len; x += note(t - at, C[c->now-1].note[k].f, len); end = fmaxf(end, at + len); }
            if (c->next) c->gain -= 1.f / 960;
            x *= c->gain * .5f; if (t >= end || c->gain <= 0) { x = 0; c->now = c->next; c->next = 0; c->pos = 0; c->gain = 1; }
        }
        out[i] = fmaxf(-1, fminf(1, x));
    }
    return 1;
}

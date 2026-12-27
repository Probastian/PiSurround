// The measuring signal, shared by the engine (plays it) and pisurround-analyze (looks for it in the recording).
// Silence, then one logarithmic sweep per speaker. The first speaker plays again at the end, half as loud: that shows
// how fast the phone's clock runs, whether somebody moved, and whether the phone changes its own recording level.
#pragma once
#include <math.h>
#include "iec61937.h"
#define MS_N 7
#define MS_LEAD 2.0          // s: music fades out, the room gets quiet
#define MS_T 2.0             // s per sweep
#define MS_SLOT 2.8          // s from sweep to sweep
#define MS_LEN (MS_LEAD + MS_N * MS_SLOT)
#define MS_REPEAT .5         // amplitude of the repeated sweep
#define MS_MAX_DB -12.f      // hard upper limit, whatever anybody asks for
static const int MS_CH[MS_N] = {FL, FR, FC, RL, RR, LFE, FL};
// Small speakers get no deep bass: the sweep starts a little below the crossover, and the crossover filter is active as well
static inline void ms_range(int ch, double xover, double *f1, double *f2) {
    if (ch == LFE) { *f1 = 25; *f2 = xover > 0 ? fmin(400, xover * 2.5) : 250; }
    else { *f1 = fmax(80, xover * .6); *f2 = 16000; }
}
static inline double ms_sweep(double t, double f1, double f2) {
    if (t <= 0 || t >= MS_T) return 0;
    double L = MS_T / log(f2 / f1), a = t < .03 ? .5 - .5 * cos(M_PI * t / .03) : t > MS_T - .005 ? .5 - .5 * cos(M_PI * (MS_T - t) / .005) : 1;
    return a * sin(2 * M_PI * f1 * L * (exp(t / L) - 1));
}

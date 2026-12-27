// Ring buffer plus clock matching. TV, phone and sound card each run on their own crystal;
// without matching, the buffer would sooner or later run empty or overflow.
#pragma once
#include <stdatomic.h>
#include "iec61937.h"
#define RING 32768            // frames, power of two
#define TAPS 32
#define PHASES 256
typedef struct {
    float buf[RING][NCH]; unsigned char multi[RING];
    _Atomic unsigned wr, rd; _Atomic int flush;
    double frac, ratio, integ, avg; int running; int settle;
    int target, burst, waited;   // desired mean fill level; block size of the source
    _Atomic int want_target, want_burst;
    _Atomic unsigned long underruns, drops;
    _Atomic float level;      // input level, used to pick the source
} asrc;
void asrc_init(asrc *a, int target);
// margin in frames; burst = block size the source delivers (Dolby: 1536)
void asrc_mode(asrc *a, int margin, int burst);
void asrc_push(asrc *a, const float *f, int n, int multich);
int  asrc_fill(asrc *a);
int  asrc_pull(asrc *a, float *out, unsigned char *multi, int n);  // 1 = sound, 0 = silence

// Ringpuffer plus Taktanpassung. TV, Handy und Soundkarte haben je einen eigenen Quarz;
// ohne Anpassung läuft der Puffer irgendwann leer oder voll.
#pragma once
#include <stdatomic.h>
#include "iec61937.h"
#define RING 32768            // Frames, Zweierpotenz
#define TAPS 32
#define PHASES 256
typedef struct {
    float buf[RING][NCH]; unsigned char multi[RING];
    _Atomic unsigned wr, rd; _Atomic int flush;
    double frac, ratio, integ, avg; int running; int settle;
    int target, burst, waited;   // gewünschter mittlerer Füllstand; Blockgrösse der Quelle
    _Atomic int want_target, want_burst;
    _Atomic unsigned long underruns, drops;
    _Atomic float level;      // Eingangspegel für die Quellenwahl
} asrc;
void asrc_init(asrc *a, int target);
// Reserve in Frames; burst = Blockgrösse, in der die Quelle liefert (Dolby: 1536)
void asrc_mode(asrc *a, int margin, int burst);
void asrc_push(asrc *a, const float *f, int n, int multich);
int  asrc_fill(asrc *a);
int  asrc_pull(asrc *a, float *out, unsigned char *multi, int n);  // 1 = Ton, 0 = Stille

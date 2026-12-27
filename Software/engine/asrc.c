#include "asrc.h"
#include <math.h>
#include <string.h>
static float H[PHASES + 1][TAPS]; static int ready;
static double bessel(double x){ double s=1,t=1; for(int k=1;k<30;k++){ t*=(x/2/k)*(x/2/k); s+=t; } return s; }
static void table(void) {
    for (int p = 0; p <= PHASES; p++) {
        double sum = 0, h[TAPS], fr = (double)p / PHASES;
        for (int k = 0; k < TAPS; k++) {
            double t = k - (TAPS/2 - 1) - fr, u = t / (TAPS/2);
            double w = fabs(u) < 1 ? bessel(8*sqrt(1-u*u))/bessel(8) : 0, fc = .96;
            h[k] = (fabs(t) < 1e-9 ? fc : sin(M_PI*fc*t)/(M_PI*t)) * w; sum += h[k];
        }
        for (int k = 0; k < TAPS; k++) H[p][k] = (float)(h[k]/sum);
    }
    ready = 1;
}
void asrc_init(asrc *a, int target) { if (!ready) table(); memset(a, 0, sizeof *a); a->ratio = 1; a->target = a->want_target = target; }
void asrc_mode(asrc *a, int margin, int burst) {
    atomic_store(&a->want_burst, burst); atomic_store(&a->want_target, margin + burst/2); atomic_store(&a->flush, 1);
}
int asrc_fill(asrc *a) { return (int)(atomic_load(&a->wr) - atomic_load(&a->rd)); }
void asrc_push(asrc *a, const float *f, int n, int multich) {
    unsigned w = atomic_load_explicit(&a->wr, memory_order_relaxed); float pk = 0;
    if (asrc_fill(a) + n > RING - TAPS) { a->drops++; atomic_store(&a->flush, 1); return; }
    for (int i = 0; i < n; i++, f += NCH) {
        memcpy(a->buf[(w+i) & (RING-1)], f, sizeof(float)*NCH); a->multi[(w+i) & (RING-1)] = multich;
        for (int c = 0; c < NCH; c++) if (fabsf(f[c]) > pk) pk = fabsf(f[c]);
    }
    float l = atomic_load(&a->level); atomic_store(&a->level, fmaxf(pk, l * expf(-n / 4800.f)));
    atomic_store_explicit(&a->wr, w + n, memory_order_release);
}
int asrc_pull(asrc *a, float *out, unsigned char *multi, int n) {
    if (atomic_exchange(&a->flush, 0)) {
        atomic_store(&a->rd, atomic_load(&a->wr)); a->running = 0; a->waited = 0;
        a->target = atomic_load(&a->want_target); a->burst = atomic_load(&a->want_burst);
    }
    int fill = asrc_fill(a);
    // Füllstand wird vor dem Entnehmen gemessen, also gehört der aktuelle Block dazu
    const int goal = a->target + (a->burst ? 0 : n + TAPS);
    if (!a->running) {
        if (a->burst) {
            // Block da? Dann noch die Reserve abwarten, danach reicht er genau bis zum nächsten
            int margin = a->target - a->burst/2;
            if (fill < a->burst) { a->waited = 0; goto silence; }
            if ((a->waited += n) <= margin) goto silence;
        } else {
            if (fill < goal) goto silence;
            int cut = fill - goal;   // mit genau dem Zielstand beginnen
            atomic_fetch_add(&a->rd, cut); fill -= cut;
        }
        a->waited = 0;
        a->running = 1; a->frac = 0; a->avg = goal; a->ratio = 1; a->integ = 0; a->settle = 0;
    }
    a->avg += (fill - a->avg) * ((double)n / (a->settle < 96000 ? 24000. : 96000.));
    if (a->settle < 96000) a->settle += n;
    double err = (a->avg - goal) / 48000.;
    a->integ += err * n / 48000. * .01; if (a->integ > .002) a->integ = .002; if (a->integ < -.002) a->integ = -.002;
    a->ratio = 1 + a->integ + .2 * err;
    if (a->ratio > 1.004) a->ratio = 1.004; if (a->ratio < .996) a->ratio = .996;
    if (fill > goal * 2 + 6000) { a->drops++; atomic_fetch_add(&a->rd, fill - goal); }
    unsigned r = atomic_load(&a->rd);
    if (fill < (int)(n * a->ratio + 2) + TAPS) { a->underruns++; a->running = 0; goto silence; }
    for (int i = 0; i < n; i++, out += NCH) {
        double ph = a->frac * PHASES; int k = (int)ph; float m = (float)(ph - k);
        float s[NCH] = {0};
        for (int t = 0; t < TAPS; t++) {
            float h = H[k][t] + m * (H[k+1][t] - H[k][t]); const float *b = a->buf[(r+t) & (RING-1)];
            for (int c = 0; c < NCH; c++) s[c] += h * b[c];
        }
        memcpy(out, s, sizeof s); multi[i] = a->multi[(r + TAPS/2 - 1) & (RING-1)];
        a->frac += a->ratio; int adv = (int)a->frac; a->frac -= adv; r += adv;
    }
    atomic_store_explicit(&a->rd, r, memory_order_release);
    return 1;
silence:
    memset(out, 0, sizeof(float) * NCH * n); memset(multi, 0, n); return 0;
}

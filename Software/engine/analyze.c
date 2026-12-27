// Finds the measuring signal (sweep.h) in a recording and measures what arrived. Runs as a process of its own, reads from
// stdin, keeps nothing. In: 16 bit mono. Out: one JSON object with raw values, control/calibration.py decides what they mean.
//   pisurround-analyze RATE CROSSOVER < recording
#include <complex.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sweep.h"
typedef float complex cf;
static void *mem(size_t n) { void *p = calloc(1, n); if (!p) exit(3); return p; }
static int fail(const char *e) { printf("{\"error\":\"%s\"}\n", e); return 0; }

static void fft(cf *x, int n, int inverse) {
    static cf *w; static int wn;
    if (wn != n) { free(w); w = mem(sizeof *w * n / 2); wn = n; for (int i = 0; i < n / 2; i++) w[i] = cexp(-2 * M_PI * I * i / n); }
    for (int i = 1, j = 0; i < n; i++) { int b = n >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { cf t = x[i]; x[i] = x[j]; x[j] = t; } }
    for (int len = 2; len <= n; len <<= 1) for (int half = len / 2, st = n / len, i = 0; i < n; i += len) for (int k = 0; k < half; k++) {
        float wr = crealf(w[k*st]), wi = inverse ? -cimagf(w[k*st]) : cimagf(w[k*st]), br = crealf(x[i+k+half]), bi = cimagf(x[i+k+half]);
        cf t = (br*wr - bi*wi) + I * (br*wi + bi*wr); x[i+k+half] = x[i+k] - t; x[i+k] += t;
    }
    if (inverse) for (int i = 0; i < n; i++) x[i] /= n;
}
// 1 between lo and hi, smooth edges of a third of an octave inside
static double band(double f, double lo, double hi) {
    if (f <= lo || f >= hi) return 0;
    double e = 1. / 3, a = fmin(1, log2(f / lo) / e), b = fmin(1, log2(hi / f) / e);
    return (.5 - .5 * cos(M_PI * a)) * (.5 - .5 * cos(M_PI * b));
}

static float *rec; static int len; static double fs, xover;
#define PRE .1                          // s before the first arrival in every section
#define N (1 << 18)
#define ENV 14400                       // samples of the impulse response that are kept for timing, .3 s
typedef struct { cf *h; double noise, peak, at; } timing;      // analytic impulse response 700 Hz - 7 kHz, time in s

static cf *X[2]; static double Xeps = 1;
static void reference(double eps) {     // eps: how much faster the phone counts samples than the sound card
    if (eps == Xeps) return;
    for (int s = 0; s < 2; s++) {
        double f1, f2; ms_range(s ? LFE : FL, xover, &f1, &f2); if (!X[s]) X[s] = mem(sizeof(cf) * N);
        for (int i = 0; i < N; i++) X[s][i] = ms_sweep(i / fs / (1 + eps), f1, f2);
        fft(X[s], N, 0);
    }
    Xeps = eps;
}
static double start_of(int k, double t0, double eps) { return floor((t0 + k * MS_SLOT * (1 + eps) - PRE) * fs); }
static void transfer(int k, double t0, double eps, cf *H) {
    reference(eps); int s = MS_CH[k] == LFE, a = (int)start_of(k, t0, eps), n = (int)(MS_SLOT * fs); double f1, f2; ms_range(MS_CH[k], xover, &f1, &f2);
    for (int i = 0; i < N; i++) { float v = i < n && a + i >= 0 && a + i < len ? rec[a+i] : 0; if (i < 480) v *= i / 480.f; if (n - i < 480 && i < n) v *= (n - i) / 480.f; H[i] = v; }
    fft(H, N, 0);
    for (int i = 0; i < N; i++) { double f = i * fs / N * (1 + eps); H[i] = i < N / 2 && f > f1 * 1.02 && f < f2 * .98 ? H[i] / X[s][i] / (k == MS_N - 1 ? MS_REPEAT : 1) : 0; }
}
static double parabola(double a, double b, double c) { double d = a - 2 * b + c; return d < 0 ? fmax(-.5, fmin(.5, .5 * (a - c) / d)) : 0; }
static timing time_of(const cf *H, int k, double t0, double eps) {
    static cf *y; if (!y) y = mem(sizeof *y * N);
    for (int i = 0; i < N; i++) { double f = i * fs / N; y[i] = i < N / 2 && H[i] != 0 ? 2 * H[i] * band(f, 700, 7000) : 0; }
    fft(y, N, 1); timing t = {.h = mem(sizeof(cf) * ENV)}; memcpy(t.h, y, sizeof(cf) * ENV);
    int m = 0, a = (int)(.02 * fs), b = (int)((PRE + .06) * fs); for (int i = a; i < b; i++) if (cabsf(t.h[i]) > cabsf(t.h[m])) m = i;
    double e = 0; int c = 0; for (int i = (int)(.005 * fs); i < m - (int)(.006 * fs); i++, c++) e += cabsf(t.h[i]) * cabsf(t.h[i]);
    t.noise = c > 50 ? sqrt(e / c) : 1; t.peak = cabsf(t.h[m]);
    // the direct sound comes first, even if a reflection is louder
    for (int i = m - (int)(.012 * fs) > a ? m - (int)(.012 * fs) : a; i < m; i++) { float p = cabsf(t.h[i]); if (p > .4 * t.peak && p > 5 * t.noise && p >= cabsf(t.h[i-1]) && p > cabsf(t.h[i+1])) { m = i; break; } }
    double off = parabola(cabsf(t.h[m-1]), cabsf(t.h[m]), cabsf(t.h[m+1]));
    t.at = (start_of(k, t0, eps) + m + off) / fs / (1 + eps) - k * MS_SLOT - t0 / (1 + eps);
    return t;
}
// Similarity of two sound arrivals. lag in samples, rho between -1 and 1 (negative: one of them is reversed)
static void compare(const cf *a, const cf *b, int ia, int ib, int before, int after, int maxlag, double *lag, double *pos, double *neg, double *mag) {
    double ea = 0; for (int i = -before; i < after; i++) if (ia + i >= 0 && ia + i < ENV) ea += cabsf(a[ia+i]) * cabsf(a[ia+i]);
    double best = 0, m[3] = {0}, last = 0, prev = 0; *pos = 0; *neg = 0; *lag = 0;
    for (int l = -maxlag; l <= maxlag; l++) {
        double complex s = 0; double eb = 0;
        for (int i = -before; i < after; i++) { int p = ia + i, q = ib + i + l; if (p < 0 || p >= ENV || q < 0 || q >= ENV) continue; s += b[q] * conjf(a[p]); eb += cabsf(b[q]) * cabsf(b[q]); }
        double z = 1 / sqrt(ea * eb + 1e-30), v = cabs(s) * z, r = creal(s) * z;
        if (last > best) { best = last; m[0] = prev; m[1] = last; m[2] = v; *lag = l - 1; }
        prev = last; last = v; if (r > *pos) *pos = r; if (r < *neg) *neg = r;
    }
    *lag += parabola(m[0], m[1], m[2]); *mag = best;
}

// Where does the signal start? Works at a quarter of the rate, 500 Hz - 5 kHz.
static int locate(double *t0) {
    int D = 4, n = len / D, P = 1 << 16; double r = fs / D, f1, f2; ms_range(FL, xover, &f1, &f2);
    float *d = mem(sizeof *d * (n + 1)); float w[33], sum = 0; for (int i = 0; i < 33; i++) { double x = i - 16; w[i] = (x ? sin(M_PI * x * .23) / (M_PI * x) : .23) * (.54 + .46 * cos(M_PI * x / 17)); sum += w[i]; }
    for (int i = 0; i < n; i++) { float s = 0; for (int j = 0; j < 33; j++) { int q = i * D + j - 16; if (q >= 0 && q < len) s += rec[q] * w[j]; } d[i] = s / sum; }
    cf *S = mem(sizeof *S * P), *y = mem(sizeof *y * P); int ref = (int)(MS_T * r), hop = P - ref; double L = MS_T / log(f2 / f1);
    for (int i = 0; i < ref; i++) { double f = f1 * exp(i / r / L); S[i] = f < 5000 ? ms_sweep(i / r, f1, f2) : 0; }
    fft(S, P, 0); int step = (int)(r * .002), m = n / step; float *e = mem(sizeof *e * (m + 1)), *sorted = mem(sizeof *e * (m + 1));
    for (int a = 0; a < n; a += hop) {
        for (int i = 0; i < P; i++) y[i] = a + i < n ? d[a+i] : 0;
        fft(y, P, 0); for (int i = 0; i < P; i++) y[i] = i < P / 2 ? y[i] * conjf(S[i]) * band(i * r / P, 500, 5000) * (i * r / P) : 0;      // times f: undo the emphasis of low notes
        fft(y, P, 1); for (int i = 0; i < hop && a + i < n; i++) { float v = cabsf(y[i]); int q = (a + i) / step; if (q < m && v > e[q]) e[q] = v; }
    }
    memcpy(sorted, e, sizeof *e * m); int cmp(const void *a, const void *b) { float x = *(float *)a, z = *(float *)b; return (x > z) - (x < z); } qsort(sorted, m, sizeof *e, cmp);
    float med = sorted[m/2] + 1e-12f; double best = -1e9; int at = -1, W = 20; long slot = lround(MS_SLOT * r / step);
    long need = 6 * slot + (long)((MS_T - .1) * r / step);
    for (int q = 0; q < m; q++) {
        if (e[q] < 6 * med) continue;
        double sc = 0; for (int k = 0; k < MS_N; k++) { float v = 0; for (int j = -W; j <= W; j++) { long i = q + lround(k * MS_SLOT * r / step) + j; if (i >= 0 && i < m && e[i] > v) v = e[i]; }
            double g = fmin(5, fmax(0, log2(v / (3 * med)))); sc += k == 5 ? -g : g; }
        sc += 1e-3 * log2(e[q] / med); if (sc > best) { best = sc; at = q; }
    }
    if (at < 0 || best < 4) return 1;
    if (at + need >= m) return 2;
    for (int j = -W; j <= W; j++) if (at + j >= 0 && at + j < m && e[at+j] > e[at]) { at += j; j = -W; }
    *t0 = (at + .5) * step / r; free(e); free(sorted); free(d); free(S); free(y); return 0;
}
static double rms(double a, double b) { double e = 0; int i0 = (int)fmax(0, a * fs), i1 = (int)fmin(len, b * fs); for (int i = i0; i < i1; i++) e += rec[i] * rec[i]; return i1 > i0 ? 10 * log10(e / (i1 - i0) + 1e-12) : -120; }

int main(int c, char **v) {
    if (c < 3) return 2;
    fs = atof(v[1]); xover = atof(v[2]); if (fs < 44000 || fs > 48100) return fail("rate");
    int cap = (int)(fs * 75); int16_t *in = mem(sizeof *in * cap); len = (int)fread(in, 2, cap, stdin); if (len < fs * (MS_N * MS_SLOT - .8)) return fail("short");
    rec = mem(sizeof *rec * len); double mean = 0; int top = 0; for (int i = 0; i < len; i++) { mean += in[i]; if (abs(in[i]) > top) top = abs(in[i]); } mean /= len; for (int i = 0; i < len; i++) rec[i] = (in[i] - mean) / 32768;
    if (top < 8) return fail("silent");
    double t0; int e = locate(&t0); if (e) return fail(e == 1 ? "not_found" : "short");
    int flat = 0; if (top > 32000) for (int i = (int)(t0 * fs) + 2; i < len; i++) if (abs(in[i]) >= .99 * top && in[i] == in[i-1] && in[i] == in[i-2]) flat++;      // hit the ceiling
    free(in);
    cf *H = mem(sizeof *H * N); timing T[MS_N]; double lag, p, n, coh, eps = 0;
    for (int pass = 0; pass < 3; pass++) {
        transfer(0, t0, eps, H); timing a = time_of(H, 0, t0, eps); transfer(6, t0, eps, H); timing b = time_of(H, 6, t0, eps);
        int ia = (int)lround((a.at + t0 / (1 + eps)) * (1 + eps) * fs - start_of(0, t0, eps)), ib = (int)lround((b.at + 6 * MS_SLOT + t0 / (1 + eps)) * (1 + eps) * fs - start_of(6, t0, eps));
        compare(a.h, b.h, ia, ib, 48, 720, 60, &lag, &p, &n, &coh);
        // difference of the two arrivals, with the fine position from the comparison
        double d = ((ib + lag + start_of(6, t0, eps)) - (ia + start_of(0, t0, eps))) / fs / (1 + eps) - 6 * MS_SLOT;
        free(a.h); free(b.h); if (pass == 2) break;
        eps += d / (6 * MS_SLOT); if (fabs(eps) > .002) break;
    }
    printf("{\"start\":%.3f,\"drift_ppm\":%.1f,\"similar\":%.3f,\"top_db\":%.1f,\"flat\":%d,\"noise_db\":%.1f,\"slots\":[", t0, eps * 1e6, coh, 20 * log10(top / 32768.), flat, rms(t0 - .9, t0 - .1));
    static const double lo = 25, hi = 14000; enum { NB = 74 };      // bands of an eighth of an octave
    cf *g = mem(sizeof *g * N); float *hd = mem(sizeof *hd * N);
    for (int k = 0; k < MS_N; k++) {
        double f1, f2; ms_range(MS_CH[k], xover, &f1, &f2); int sub = MS_CH[k] == LFE; transfer(k, t0, eps, H);
        T[k] = time_of(H, k, t0, eps); timing *t = &T[k]; int s0 = (int)start_of(k, t0, eps), ik = (int)lround((t->at + k * MS_SLOT + t0 / (1 + eps)) * (1 + eps) * fs - s0);
        printf("%s{\"ch\":%d,\"level_db\":%.1f", k ? "," : "", MS_CH[k], rms(t0 + k * MS_SLOT * (1 + eps), t0 + (k * MS_SLOT + MS_T) * (1 + eps)));
        if (!sub) {
            double pp = 1, nn = 0, m = 1; if (k) { int i0 = (int)lround((T[0].at + t0 / (1 + eps)) * (1 + eps) * fs - start_of(0, t0, eps)); compare(T[0].h, t->h, i0, ik, 24, 96, 40, &lag, &pp, &nn, &m); }
            printf(",\"at_ms\":%.4f,\"snr_db\":%.1f,\"same\":%.3f,\"reversed\":%.3f", t->at * 1000, 20 * log10(cabsf(t->h[ik]) / (t->noise + 1e-12)), pp, -nn);
        }
        // Only the first .4 s count, that keeps the noise out
        memcpy(g, H, sizeof *g * N); fft(g, N, 1);
        int a0 = (int)(.03 * fs), a1 = (int)(.06 * fs), b0 = (int)(.4 * fs), b1 = (int)(.5 * fs); double nz = 0, sg = 0;
        for (int i = 0; i < N; i++) hd[i] = crealf(g[i] * conjf(g[i]));
        for (int i = 0; i < N; i++) { double w = i < a0 ? 0 : i < a1 ? .5 - .5 * cos(M_PI * (i - a0) / (a1 - a0)) : i < b0 ? 1 : i < b1 ? .5 + .5 * cos(M_PI * (i - b0) / (b1 - b0)) : 0;
            if (i > (int)(.8 * fs) && i < (int)(1.2 * fs)) nz += crealf(g[i] * conjf(g[i])); g[i] *= w; sg += crealf(g[i] * conjf(g[i])); }
        // Overtones made by an overloaded microphone, a limiter or a rattling speaker arrive ahead of the sound, each at its own time
        double L = MS_T / log(f2 / f1), od = -nz * (.08 / .4) * 2;
        for (int o = 2; o <= 3; o++) { int m0 = (int)((PRE - L * log(o) - .02) * fs); for (int i = m0; i < m0 + (int)(.08 * fs); i++) od += hd[(i + N) % N]; }
        fft(g, N, 0); printf(",\"overtones_db\":%.1f", 10 * log10(fmax(od, 1e-9 * sg) / (sg + 1e-20) + 1e-12)); printf(",\"room_snr_db\":%.1f,\"bands\":[", 10 * log10((sg + 1e-20) / (nz + 1e-20)));
        for (int b = 0; b < NB; b++) {
            double fa = lo * exp2(b / 8.), fb = lo * exp2((b + 1) / 8.), en = 0; int cn = 0; if (fa < f1 * 1.03 || fb > f2 * .97 || fb > hi) { printf("%snull", b ? "," : ""); continue; }
            for (int i = (int)ceil(fa * N / fs); i <= (int)(fb * N / fs); i++, cn++) en += crealf(g[i] * conjf(g[i]));
            printf("%s%.2f", b ? "," : "", 10 * log10(en / (cn ? cn : 1) + 1e-20));
        }
        printf("]");
        if (xover > 0 && (sub || MS_CH[k] == FL || MS_CH[k] == FR) && k < 6) {      // both sides of the crossover, on a common clock
            printf(",\"xover\":[");
            double shift = (s0 / fs - t0) / (1 + eps) - k * MS_SLOT;
            for (int i = 0; i < 64; i++) { double f = xover / 1.5 * pow(2.25, i / 63.); int q = (int)lround(f * N / fs); double fq = q * fs / N * (1 + eps); double complex z = g[q] * cexp(-2 * M_PI * I * fq * shift); printf("%s[%.2f,%.4g,%.4g]", i ? "," : "", fq, creal(z), cimag(z)); }
            printf("]");
        }
        printf("}");
    }
    printf("]}\n"); return 0;
}

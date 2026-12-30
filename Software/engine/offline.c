// Test program without a sound card: raw S/PDIF data (S16LE stereo) in, 6 channel float out.
// measure CROSSOVER OUT: the measuring signal as the engine plays it
// render IN OUT MULTI [TRACE] < COMMANDS: the DSP alone, with the engine's own sound commands. 6 channel float in and out, MULTI 0 = only FL/FR carry sound.
//   TRACE: night mode gain, its bass gain and limiter in dB, one float each per 128 samples
// Modes: decode = decoder only; full = with clock matching and DSP, drift in ppm
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "iec61937.h"
#include "asrc.h"
#include "dsp.h"
#include "sweep.h"
static FILE *fo; static asrc q; static iec_dec *d; static int full, mode, period = 128;
static void cb(void *u, const float *f, int n, int m) { (void)u;
    if (!full) { fwrite(f, sizeof(float)*NCH, n, fo); return; }
    int b = iec_format(d) == FMT_PCM ? 0 : iec_format(d) == FMT_AC3 ? 1536 : 512;
    if (b != mode) { mode = b; asrc_mode(&q, b ? 288 : 192, b); }
    asrc_push(&q, f, n, m); }
static int channel(const char *n) { static const char *N[NCH] = {"FL","FR","FC","LFE","RL","RR"}; for (int i = 0; i < NCH; i++) if (!strcmp(n, N[i])) return i; return -1; }
static void setting(dsp_params *p, const char *l) {
    char k[24] = "", a[24] = ""; float v = 0, x, y, z; int ch, b, on, t = 0; if (sscanf(l, "%23s %23s", k, a) < 2) return;
    v = atof(a); ch = channel(a);
    struct { const char *k; float *f; } F[] = {{"volume",&p->volume_db},{"maxvolume",&p->max_db},{"crossover",&p->xover_hz},{"lfe",&p->lfe_db},{"center",&p->center_level},{"surround",&p->surround_level},
        {"bass",&p->bass_db},{"treble",&p->treble_db},{"dialog",&p->dialog_db},{"subsonic",&p->subsonic_hz}};
    for (unsigned i = 0; i < sizeof F / sizeof *F; i++) if (!strcmp(k, F[i].k)) *F[i].f = v;
    if (!strcmp(k, "upmix")) p->upmix = !strcmp(a, "stereo") ? UP_STEREO : !strcmp(a, "all") ? UP_ALL : UP_MATRIX;
    if (!strcmp(k, "loudness")) p->loudness = v; if (!strcmp(k, "night")) p->night = v;
    if (!strcmp(k, "gain") && ch >= 0) sscanf(l, "%*s %*s %f", &p->gain_db[ch]);
    if (!strcmp(k, "eq") && ch >= 0 && sscanf(l, "%*s %*s %d %d %f %f %f %d", &b, &on, &x, &y, &z, &t) >= 5 && b >= 0 && b < NEQ) p->eq[ch][b] = (eq_band){on, x, y, z, t};
}
static int render(int c, char **v) {
    static dsp_state s; static float in[NCH*128], o[NCH*128]; static unsigned char m[128]; char l[256]; dsp_params p; dsp_defaults(&p);
    while (fgets(l, sizeof l, stdin)) setting(&p, l);
    FILE *fi = fopen(v[2], "rb"), *tr = c > 5 ? fopen(v[5], "wb") : NULL; fo = fopen(v[3], "wb"); if (!fi || !fo) return 2;
    memset(m, atoi(v[4]), sizeof m); dsp_init(&s, &p); s.vol = powf(10, fminf(p.volume_db, p.max_db) / 20); size_t n;
    while ((n = fread(in, sizeof(float) * NCH, 128, fi)) > 0) {
        dsp_process(&s, in, m, o, n); fwrite(o, sizeof(float) * NCH, n, fo);
        float g[3] = {s.comp_db, 20 * log10f(s.bcomp), 20 * log10f(s.reduction)}; if (tr) fwrite(g, sizeof g, 1, tr);
    }
    if (tr) fclose(tr);
    fclose(fi); return fclose(fo) != 0;
}
int main(int c, char **v) {
    if (c < 4) return 2;
    if (!strcmp(v[1], "render")) return c < 5 ? 2 : render(c, v);
    if (!strcmp(v[1], "measure")) {
        static dsp_state s; dsp_params p; dsp_defaults(&p); p.max_db = 0; p.meas_db = MS_MAX_DB; p.xover_hz = atof(v[2]); dsp_init(&s, &p); p.meas_id = 1; dsp_apply(&s, &p);
        static float z[NCH*128], o[NCH*128]; static unsigned char m[128]; fo = fopen(v[3], "wb"); if (!fo) return 2;
        while (s.mpos >= 0) { dsp_process(&s, z, m, o, 128); fwrite(o, sizeof o, 1, fo); }
        fclose(fo); return 0;
    }
    full = !strcmp(v[1], "full"); FILE *fi = fopen(v[2], "rb"); fo = fopen(v[3], "wb"); if (!fi || !fo) return 2;
    double ppm = c > 4 ? atof(v[4]) : 0; asrc_init(&q, 192); d = iec_new(cb, NULL);
    static dsp_state s; dsp_params p; dsp_defaults(&p); p.volume_db = p.max_db = 0; p.xover_hz = 0; p.lfe_db = 0; if (c > 5) p.upmix = atoi(v[5]); if (c > 6) p.volume_db = p.max_db = atof(v[6]);
    dsp_init(&s, &p); s.vol = powf(10, p.volume_db / 20);
    int16_t in[2*1024]; float a[NCH*1024], o[NCH*1024]; unsigned char m[1024]; double need = 0; int last = -1; long pos = 0; size_t n;
    while ((n = fread(in, 4, period, fi)) > 0) {
        iec_feed(d, in, n); pos += n;
        if ((int)iec_format(d) != last) { last = iec_format(d); fprintf(stderr, "%.3f s %s\n", pos/48000., format_name(last)); }
        if (full) for (need += n * (1 + ppm*1e-6); need >= period; need -= period) { asrc_pull(&q, a, m, period); dsp_process(&s, a, m, o, period); fwrite(o, sizeof(float)*NCH, period, fo); }
    }
    fprintf(stderr, "bursts=%lu errors=%lu underruns=%lu drops=%lu fill=%d ratio_ppm=%.0f\n", iec_bursts(d), iec_errors(d), q.underruns, q.drops, asrc_fill(&q), (q.ratio-1)*1e6);
    fclose(fo); iec_free(d); return 0;
}

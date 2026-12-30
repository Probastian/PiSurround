#include "dsp.h"
#include "sweep.h"
#include <math.h>
#include <string.h>
#define FS 48000.0
// Night mode. Everything is pulled towards NIGHT_MID: louder passages down, quieter ones up, but never by more than the make-up gain, reached
// NIGHT_UP dB below it. Material at that level is as loud as without night mode. Levels in dBFS, all channels together, without the bass.
#define NIGHT_MID -18.f
#define NIGHT_UP 18.f
#define NIGHT_KNEE 10.f     // dB, how softly it sets in
#define NIGHT_CREST 6.f     // what suddenly stands out more than this from the last seconds is held back at once,
#define NIGHT_LOW -22.f     // but a voice after silence isn't: nothing below this level is held back,
#define NIGHT_TOP -9.f     // everything above this one always is
#define NIGHT_GATE 1e-6     // -60 dBFS: in silence the gain stays where it is, so noise isn't raised
#define NIGHT_BASS -12.f    // the subwoofer is held back above this level, by itself: a thump doesn't turn down the voices
static const float NIGHT_SLOPE[4] = {0, .35f, .55f, .7f}, NIGHT_HOLD[4] = {0, .6f, .9f, .95f};   // per level: the slow part, and the fast one
static float db(float x) { return powf(10.f, x / 20.f); }
static double run(biquad *q, double x) {
    double y = q->b0*x + q->z1; q->z1 = q->b1*x - q->a1*y + q->z2; q->z2 = q->b2*x - q->a2*y; return y;
}
static void coef(biquad *q, double b0,double b1,double b2,double a0,double a1,double a2) {
    q->b0=b0/a0; q->b1=b1/a0; q->b2=b2/a0; q->a1=a1/a0; q->a2=a2/a0;
}
static void lowpass(biquad *q, double f, double Q) {
    double w=2*M_PI*f/FS, c=cos(w), al=sin(w)/(2*Q); coef(q,(1-c)/2,1-c,(1-c)/2,1+al,-2*c,1-al); }
static void highpass(biquad *q, double f, double Q) {
    double w=2*M_PI*f/FS, c=cos(w), al=sin(w)/(2*Q); coef(q,(1+c)/2,-(1+c),(1+c)/2,1+al,-2*c,1-al); }
static void peaking(biquad *q, double f, double g, double Q) {
    double A=pow(10,g/40), w=2*M_PI*f/FS, c=cos(w), al=sin(w)/(2*Q);
    coef(q,1+al*A,-2*c,1-al*A,1+al/A,-2*c,1-al/A); }
static void shelf(biquad *q, double f, double g, double S, int high) {
    double A=pow(10,g/40), w=2*M_PI*f/FS, c=cos(w), al=sin(w)/2*sqrt((A+1/A)*(1/S-1)+2), r=2*sqrt(A)*al, k=high?-1:1;
    coef(q, A*((A+1)-k*(A-1)*c+r), k*2*A*((A-1)-k*(A+1)*c), A*((A+1)-k*(A-1)*c-r),
         (A+1)+k*(A-1)*c+r, -k*2*((A-1)+k*(A+1)*c), (A+1)+k*(A-1)*c-r); }

void dsp_defaults(dsp_params *p) {
    memset(p, 0, sizeof *p);
    p->volume_db = -40; p->max_db = -10; p->upmix = UP_MATRIX; p->xover_hz = 150; p->lfe_db = 10;
    p->center_level = 0.7f; p->surround_level = 0.7f; p->test_ch = -1;
    p->loud_ref_db = -30; p->subsonic_hz = 20;
    for (int c = 0; c < NCH; c++) p->polarity[c] = 1;
}
static float target_vol(const dsp_params *p) {
    float v = p->volume_db < p->max_db ? p->volume_db : p->max_db;
    return p->mute || v <= -80 ? 0 : db(v);
}
void dsp_apply(dsp_state *s, const dsp_params *p) {
    if (!s->init || p->xover_hz != s->p.xover_hz) {
        double f = p->xover_hz > 0 ? p->xover_hz : 120;
        for (int c = 0; c < NCH; c++) for (int k = 0; k < 2; k++) highpass(&s->hp[c][k], f, M_SQRT1_2);
        for (int k = 0; k < 2; k++) lowpass(&s->lp[k], f, M_SQRT1_2);
    }
    if (!s->init) {
        for (int k = 0; k < 2; k++) lowpass(&s->lfelp[k], 200, M_SQRT1_2);
        highpass(&s->upl, 100, M_SQRT1_2); lowpass(&s->upr, 7000, M_SQRT1_2);
    }
    int all = !s->init; const dsp_params *o = &s->p;
    if (all || p->bass_db != o->bass_db) for (int c = 0; c < NCH; c++) shelf(&s->bass[c], 120, p->bass_db, .8, 0);
    if (all || p->treble_db != o->treble_db) for (int c = 0; c < NCH; c++) shelf(&s->treb[c], 6000, p->treble_db, .8, 1);
    if (all || p->dialog_db != o->dialog_db) for (int c = 0; c < NCH; c++) peaking(&s->dia[c], 2500, p->dialog_db, .7);
    if (all || p->subsonic_hz != o->subsonic_hz) highpass(&s->subs, p->subsonic_hz > 0 ? p->subsonic_hz : 20, M_SQRT1_2);
    // Loudness: the quieter, the more bass; in half dB steps so turning the knob never crackles
    float under = p->loudness ? p->loud_ref_db - fminf(p->volume_db, p->max_db) : 0;
    float lb = roundf(fminf(fmaxf(under * .35f, 0), 9) * 2) / 2, lh = roundf(fminf(fmaxf(under * .12f, 0), 3) * 2) / 2;
    if (all || lb != s->lb) for (int c = 0; c < NCH; c++) shelf(&s->lo[c], 100, lb, .7, 0);
    if (all || lh != s->lh) for (int c = 0; c < NCH; c++) shelf(&s->hi[c], 8000, lh, .7, 1);
    s->lb = lb; s->lh = lh;
    for (int c = 0; c < NCH; c++) {
        for (int b = 0; b < NEQ; b++) {
            const eq_band *e = &p->eq[c][b];
            if (e->on && memcmp(e, &s->p.eq[c][b], sizeof *e)) { if (e->type) shelf(&s->eq[c][b], e->f, e->g, fminf(e->q, 1), e->type == 2); else peaking(&s->eq[c][b], e->f, e->g, e->q); }
        }
        for (int b = 0; b < NCORR; b++) { const eq_band *e = &p->corr[c][b]; if (e->on && memcmp(e, &s->p.corr[c][b], sizeof *e)) peaking(&s->corr[c][b], e->f, e->g, e->q); }
        int n = (int)lrintf((p->delay_ms[c] + p->lipsync_ms) * 48.f); if (n < 0) n = 0; if (n >= MAXDELAY) n = MAXDELAY - 1;
        if (n != s->dlen[c]) { if (s->dfade >= 1) memcpy(s->dold, s->dlen, sizeof s->dold); s->dlen[c] = n; s->dfade = 0; }
    }
    if (p->meas_id && p->meas_id != s->p.meas_id) {       // never louder than the user's own limit
        s->mamp = db(fminf(fminf(p->meas_db, p->max_db), MS_MAX_DB)); s->mgain = 1; s->mch = -1; s->mpos = 0; s->mxo = p->xover_hz; s->msub = p->subsonic_hz;
    }
    s->p = *p; s->init = 1;
}
// Next sample of the measuring signal. It passes the crossover but none of the other settings.
static float measure(dsp_state *s) {
    const int slot = (int)(MS_SLOT * FS), i = s->mpos - (int)(MS_LEAD * FS), k = i < 0 ? -1 : i / slot; const dsp_params *p = &s->p;
    if (k >= MS_N || (!p->meas_id && s->mgain <= 0)) { s->mpos = -1; return 0; }
    s->mpos = s->mpos + 1; if (!p->meas_id) s->mgain -= 1.f / 960;      // stopped: gone in 20 ms, without a click
    if (k < 0) return 0;
    if (i % slot == 0) {
        s->mch = MS_CH[k]; ms_range(s->mch, s->mxo, &s->mf1, &s->mf2); s->mfn = 0; memset(s->mf, 0, sizeof s->mf);
        if (s->mxo > 0) for (; s->mfn < 2; s->mfn++) { if (s->mch == LFE) lowpass(&s->mf[s->mfn], s->mxo, M_SQRT1_2); else highpass(&s->mf[s->mfn], s->mxo, M_SQRT1_2); }
        if (s->mch == LFE && s->msub > 0) highpass(&s->mf[s->mfn++], s->msub, M_SQRT1_2);
    }
    double y = ms_sweep((i % slot) / FS, s->mf1, s->mf2) * (k == MS_N - 1 ? MS_REPEAT : 1);
    for (int b = 0; b < s->mfn; b++) y = run(&s->mf[b], y);
    return fmaxf(-s->mamp, fminf(s->mamp, (float)y * s->mamp)) * fmaxf(s->mgain, 0);
}
void dsp_init(dsp_state *s, const dsp_params *p) {
    memset(s, 0, sizeof *s); s->lim = 1; s->comp = s->bcomp = 1; s->trim = db(p->trim_db); s->dfade = 1; s->rnd = 0x12345; s->mpos = -1; dsp_apply(s, p);
    memcpy(s->dold, s->dlen, sizeof s->dold); s->dfade = 1;
    for (int c = 0; c < NCH; c++) s->chg[c] = db(p->gain_db[c]) * p->polarity[c];
}
static float pinknoise(dsp_state *s) {
    s->rnd = s->rnd * 1664525u + 1013904223u; float w = (int)s->rnd / 2147483648.f;
    s->pink[0] = .99765f*s->pink[0] + w*.0990460f; s->pink[1] = .96300f*s->pink[1] + w*.2965164f;
    s->pink[2] = .57000f*s->pink[2] + w*1.0526913f;
    return (s->pink[0]+s->pink[1]+s->pink[2]+w*.1848f) * .1f;
}
void dsp_process(dsp_state *s, const float *in, const unsigned char *multi, float *out, int n) {
    const dsp_params *p = &s->p;
    const float tv = s->mpos >= 0 ? 0 : target_vol(p), lfeg = db(p->lfe_db), rel = 1.f / (0.15f * FS);
    float tg[NCH]; for (int c = 0; c < NCH; c++) tg[c] = db(p->gain_db[c]) * p->polarity[c];
    float mingr = 1;
    // Night mode follows the loudness of the last seconds, only sudden loud sounds are caught at once. So it doesn't pump. No look-ahead, hence no latency.
    const float slope = NIGHT_SLOPE[p->night & 3], hold = NIGHT_HOLD[p->night & 3], bthr = NIGHT_BASS + s->lb + (p->eq_off ? 0 : p->bass_db), trim = db(p->trim_db); float cg = s->comp, bg = s->bcomp;
#define TC(t) (1 - exp(-1 / ((t) * FS)))
    const double fa = TC(.015), fr = TC(.3), sa = TC(1.5), sr = TC(2), ba = TC(.012), br = TC(.25), hpk = TC(1 / (2 * M_PI * 80));
    const int tone = !p->eq_off;
    for (int i = 0; i < n; i++, in += NCH, out += NCH) {
        s->trim += (trim - s->trim) * .002f;
        double x[NCH]; for (int c = 0; c < NCH; c++) x[c] = isfinite(in[c]) ? in[c] * s->trim : 0;
        if (p->night) {
            double e = 0; for (int c = 0; c < NCH; c++) if (c != LFE) { s->side[c] += (x[c] - s->side[c]) * hpk; double h = x[c] - s->side[c]; e += h * h; }
            s->fast += (e - s->fast) * (e > s->fast ? fa : fr); if (s->fast > NIGHT_GATE) s->slow += (e - s->slow) * (e > s->slow ? sa : sr);
            if (!(i & 15) && s->fast > NIGHT_GATE) {
                float o = 10 * log10f(s->slow), l = o - (NIGHT_MID - NIGHT_UP), k = NIGHT_KNEE / 2, g = slope * (NIGHT_UP - (l < -k ? 0 : l > k ? l : (l + k) * (l + k) / (4 * k)));
                cg = db(g - hold * fmaxf(10 * log10f(s->fast) + g - fminf(fmaxf(o + g + NIGHT_CREST, NIGHT_LOW), NIGHT_TOP), 0));
            }
        } else { s->fast = 0; s->slow = pow(10, NIGHT_MID / 10); s->benv = 0; cg = bg = 1; }
        s->comp += (cg - s->comp) * .01f;
        // The rear channel filters always run so switching never clicks
        double L = x[FL], R = x[FR], diff = run(&s->upr, run(&s->upl, (L - R) * .5));
        s->sd[s->sdpos] = diff; s->sdpos = (s->sdpos + 1) % 480; double sd = s->sd[s->sdpos]; // 10 ms
        if (!multi[i]) {
            if (p->upmix == UP_ALL) { x[RL]=L*p->surround_level; x[RR]=R*p->surround_level; x[FC]=(L+R)*.5*p->center_level; }
            else if (p->upmix == UP_MATRIX) {
                double m = (L + R) * .5 * p->center_level;
                x[FC] = m; x[FL] = L - .5*m; x[FR] = R - .5*m;
                x[RL] = sd * p->surround_level * 1.4142; x[RR] = -x[RL];
            }
        }
        for (int c = 0; c < NCH; c++) x[c] *= s->comp;
        // Filters run even when neutral so switching never clicks
        int center = multi[i] || p->upmix != UP_STEREO;
        for (int c = 0; c < NCH; c++) {
            double y = run(&s->hi[c], run(&s->lo[c], x[c])); x[c] = y;
            y = run(&s->treb[c], run(&s->bass[c], x[c])); if (tone) x[c] = y;
            y = run(&s->dia[c], x[c]); if (center ? c == FC : c == FL || c == FR) x[c] = y;
        }
        if (p->test_ch >= 0) { double t = pinknoise(s); for (int c = 0; c < NCH; c++) x[c] = c == p->test_ch ? t : 0; }
        double sub = x[LFE] * (p->test_ch >= 0 ? 1 : lfeg);
        sub = run(&s->lfelp[1], run(&s->lfelp[0], sub));
        if (p->xover_hz > 0) {
            double b = 0;
            for (int c = 0; c < NCH; c++) if (c != LFE) {
                if (p->test_ch < 0) b += x[c];
                x[c] = run(&s->hp[c][1], run(&s->hp[c][0], x[c]));
            }
            sub += run(&s->lp[1], run(&s->lp[0], b));
        }
        if (p->night) {
            s->benv += (sub * sub - s->benv) * (sub * sub > s->benv ? ba : br);
            if (!(i & 15)) { float over = 10 * log10f((float)s->benv + 1e-12f) - bthr; bg = over > 0 && p->test_ch < 0 ? db(-over * slope) : 1; }
        }
        s->bcomp += (bg - s->bcomp) * .01f; sub *= s->bcomp;
        double ss = run(&s->subs, sub); x[LFE] = p->subsonic_hz > 0 ? ss : sub;
        s->vol += (tv - s->vol) * .002f; if (tv == 0 && s->vol < 1e-6f) s->vol = 0;
        if (s->dfade < 1) s->dfade += 1.f / 960;
        float pk = 0;
        for (int c = 0; c < NCH; c++) {
            for (int b = 0; b < NCORR; b++) if (p->corr[c][b].on) { double y = run(&s->corr[c][b], x[c]); if (!p->corr_off) x[c] = y; }
            for (int b = 0; b < NEQ; b++) if (p->eq[c][b].on) { double y = run(&s->eq[c][b], x[c]); if (tone) x[c] = y; }
            s->chg[c] += (tg[c] - s->chg[c]) * .002f;
            s->dl[c][s->dpos] = (float)x[c] * s->chg[c] * s->vol;
            float y = s->dl[c][(s->dpos - s->dlen[c] + MAXDELAY) & (MAXDELAY - 1)];
            if (s->dfade < 1) y = y * s->dfade + s->dl[c][(s->dpos - s->dold[c] + MAXDELAY) & (MAXDELAY - 1)] * (1 - s->dfade);
            if (!isfinite(y)) y = 0;
            out[c] = y; float a = fabsf(y); if (a > pk) pk = a;
        }
        s->dpos = (s->dpos + 1) % MAXDELAY;
        // One limiter for all channels: the sound stage stays put and nothing clips
        float want = pk > .95f ? .95f / pk : 1;
        if (want < s->lim) s->lim = want; else s->lim += (want - s->lim) * rel;
        if (s->lim < mingr) mingr = s->lim;
        float m = s->mpos >= 0 ? measure(s) : 0;
        for (int c = 0; c < NCH; c++) { out[c] *= s->lim; if (m != 0 && c == s->mch) out[c] = m; float a = fabsf(out[c]); s->peak[c] = a > s->peak[c] ? a : s->peak[c] * .9998f; }
    }
    s->reduction = mingr; s->comp_db = 20 * log10f(s->comp > 1e-6f ? s->comp : 1e-6f);
}

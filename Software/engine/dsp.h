// Upmix, bass management, delay, levels, EQ, volume, limiter. No look-ahead latency.
#pragma once
#include "iec61937.h"
#define MAXDELAY 16384    // 340 ms: speaker distance plus lip sync
#define NEQ 10
#define NCORR 4         // room correction from the measurement, separate from the equalizer
typedef enum { UP_STEREO = 0, UP_ALL, UP_MATRIX } upmix_mode;
#define VOL_MAX_DB 12.f
typedef struct { int on; float f, g, q; int type; } eq_band;   // type: 0 bell, 1 low shelf, 2 high shelf
typedef struct {
    float volume_db, max_db;   // max_db may be above 0 (up to VOL_MAX_DB): quiet sources get louder, the limiter catches the rest
    int mute; int upmix;
    float gain_db[NCH]; float delay_ms[NCH]; int polarity[NCH];
    float xover_hz;            // 0 = bass management off
    float lfe_db; float center_level, surround_level;
    eq_band eq[NCH][NEQ];
    float bass_db, treble_db;  // tone controls for all channels
    int loudness;              // equal loudness: raise bass and treble below loud_ref_db
    float loud_ref_db;
    int night;                 // 0 off, 1-3 strength of the dynamic range compression, see the numbers in dsp.c
    float dialog_db;           // speech range in the center (stereo without center: in FL/FR)
    float trim_db;             // level of the current source
    float lipsync_ms;          // extra delay on all channels
    float subsonic_hz;         // high-pass for the subwoofer, 0 = off
    int eq_off;                // compare without EQ and tone controls
    int test_ch;               // -1 off, otherwise pink noise on this channel only
    eq_band corr[NCH][NCORR]; int corr_off;
    int meas_id; float meas_db; // a new number other than 0 starts the measuring signal (sweep.h), 0 stops it
} dsp_params;
typedef struct { double b0,b1,b2,a1,a2,z1,z2; } biquad;
typedef struct {
    float vol, chg[NCH]; float lim;
    float dl[NCH][MAXDELAY]; int dpos, dlen[NCH], dold[NCH]; float dfade;
    biquad bass[NCH], treb[NCH], lo[NCH], hi[NCH], dia[NCH], subs; float comp, bcomp, trim; double side[NCH], fast, slow, benv; float lb, lh;
    biquad hp[NCH][2], lp[2], lfelp[2], eq[NCH][NEQ], upl, upr, uplp[2];
    float sd[480]; int sdpos;
    dsp_params p; int init; unsigned rnd; float pink[3];
    float peak[NCH]; float reduction, comp_db;
    biquad corr[NCH][NCORR], mf[5]; int mfn, mch; double mf1, mf2; float mamp, mgain, mxo, msub;
    volatile int mpos;         // position in the measuring signal, -1 = none
} dsp_state;
void dsp_defaults(dsp_params *p);
void dsp_init(dsp_state *s, const dsp_params *p);
void dsp_apply(dsp_state *s, const dsp_params *p);
// in: n*NCH floats, multich[n]; out: n*NCH, guaranteed |x| <= 1
void dsp_process(dsp_state *s, const float *in, const unsigned char *multich, float *out, int n);

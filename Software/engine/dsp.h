// Upmix, Bassmanagement, Laufzeit, Pegel, EQ, Lautstärke, Limiter. Keine lookahead-Latenz.
#pragma once
#include "iec61937.h"
#define MAXDELAY 16384    // 340 ms: Boxenabstand plus Lippensynchronität
#define NEQ 8
typedef enum { UP_STEREO = 0, UP_ALL, UP_MATRIX } upmix_mode;
typedef struct { int on; float f, g, q; int type; } eq_band;   // type: 0 Glocke, 1 Tiefen-, 2 Höhenregal
typedef struct {
    float volume_db, max_db; int mute; int upmix;
    float gain_db[NCH]; float delay_ms[NCH]; int polarity[NCH];
    float xover_hz;            // 0 = Bassmanagement aus
    float lfe_db; float center_level, surround_level;
    eq_band eq[NCH][NEQ];
    float bass_db, treble_db;  // Klangregler für alle Kanäle
    int loudness;              // gehörrichtig: unterhalb von loud_ref_db Bass und Höhen anheben
    float loud_ref_db;
    int night;                 // 0 aus, 1-3 Stärke der Dynamikbegrenzung
    float dialog_db;           // Sprachbereich im Center (bei Stereo ohne Center: in FL/FR)
    float trim_db;             // Pegel der aktuellen Quelle
    float lipsync_ms;          // zusätzliche Verzögerung aller Kanäle
    float subsonic_hz;         // Hochpass für den Subwoofer, 0 = aus
    int eq_off;                // Vergleich ohne EQ und Klangregler
    int test_ch;               // -1 aus, sonst rosa Rauschen nur auf diesem Kanal
} dsp_params;
typedef struct { double b0,b1,b2,a1,a2,z1,z2; } biquad;
typedef struct {
    float vol, chg[NCH]; float lim;
    float dl[NCH][MAXDELAY]; int dpos, dlen[NCH], dold[NCH]; float dfade;
    biquad bass[NCH], treb[NCH], lo[NCH], hi[NCH], dia[NCH], subs; float comp, trim; double cenv; float lb, lh;
    biquad hp[NCH][2], lp[2], lfelp[2], eq[NCH][NEQ], upl, upr, uplp[2];
    float sd[480]; int sdpos;
    dsp_params p; int init; unsigned rnd; float pink[3];
    float peak[NCH]; float reduction, comp_db;
} dsp_state;
void dsp_defaults(dsp_params *p);
void dsp_init(dsp_state *s, const dsp_params *p);
void dsp_apply(dsp_state *s, const dsp_params *p);
// in: n*NCH floats, multich[n]; out: n*NCH, garantiert |x| <= 1
void dsp_process(dsp_state *s, const float *in, const unsigned char *multich, float *out, int n);

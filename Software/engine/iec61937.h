// Erkennt am S/PDIF-Eingang, ob PCM oder ein Datenstrom (Dolby Digital/DTS) ankommt,
// und dekodiert ihn. Wichtigste Regel: Daten dürfen NIE als PCM hörbar werden.
#pragma once
#include <stdint.h>
#include <stddef.h>

typedef enum { FMT_NONE = 0, FMT_UNKNOWN, FMT_PCM, FMT_AC3, FMT_DTS, FMT_UNSUPPORTED, FMT_SUSPECT } in_format;
const char *format_name(in_format f);

// Kanalreihenfolge überall in der Engine
enum { FL, FR, FC, LFE, RL, RR, NCH };

// Ausgabe: n Frames, je NCH floats. multich=0 heisst: nur FL/FR belegt (Stereo).
typedef void (*frames_cb)(void *user, const float *frames, int n, int multich);

typedef struct iec_dec iec_dec;
iec_dec *iec_new(frames_cb cb, void *user);
void iec_free(iec_dec *d);
void iec_feed(iec_dec *d, const int16_t *stereo, int nframes); // 48 kHz S16 stereo
void iec_discontinuity(iec_dec *d);   // nach Aussetzern: wieder stumm und neu prüfen
in_format iec_format(const iec_dec *d);
unsigned long iec_bursts(const iec_dec *d);
unsigned long iec_errors(const iec_dec *d);

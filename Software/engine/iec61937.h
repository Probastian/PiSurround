// Detects whether the S/PDIF input carries PCM or a bitstream (Dolby Digital/DTS)
// and decodes it. The most important rule: data must NEVER be audible as PCM.
#pragma once
#include <stdint.h>
#include <stddef.h>

typedef enum { FMT_NONE = 0, FMT_UNKNOWN, FMT_PCM, FMT_AC3, FMT_DTS, FMT_UNSUPPORTED, FMT_SUSPECT } in_format;
const char *format_name(in_format f);

// Channel order everywhere in the engine
enum { FL, FR, FC, LFE, RL, RR, NCH };

// Output: n frames of NCH floats. multich=0 means only FL/FR carry sound (stereo).
typedef void (*frames_cb)(void *user, const float *frames, int n, int multich);

typedef struct iec_dec iec_dec;
iec_dec *iec_new(frames_cb cb, void *user);
void iec_free(iec_dec *d);
void iec_feed(iec_dec *d, const int16_t *stereo, int nframes); // 48 kHz S16 stereo
void iec_discontinuity(iec_dec *d);   // after dropouts: mute again and re-check
in_format iec_format(const iec_dec *d);
unsigned long iec_bursts(const iec_dec *d);
unsigned long iec_errors(const iec_dec *d);

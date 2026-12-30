// Short, low sounds for what happens at the device. Made here, no files. One at a time: a new one fades out the old one.
#pragma once
typedef struct { int now, next, pos; float gain; } chime;      // now, next: number of the sound + 1, 0 = none
int chime_find(const char *name);                               // -1 = there is no such sound
void chime_start(chime *c, int id, int wait);                   // wait: frames of silence before it
int chime_next(chime *c, float *out, int n);                    // mono, |x| <= 1. 0 = nothing plays, out is untouched

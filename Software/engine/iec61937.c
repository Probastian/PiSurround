#include "iec61937.h"
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdatomic.h>
#include <libavcodec/avcodec.h>
#include <libavutil/channel_layout.h>
#include <libavutil/log.h>

#define PA 0xF872
#define PB 0x4E1F
#define PCM_CONFIRM 8192      // frames without a preamble before PCM becomes audible (170 ms)
#define STREAM_TIMEOUT 9600   // bitstream gone: 200 ms without a burst
#define MAXPAY 65536
#define NOISE_FAST 96         // 2 ms while PCM is playing
#define NOISE_SLOW 480        // 10 ms while checking

struct iec_dec {
    frames_cb cb; void *user;
    _Atomic int fmt;
    _Atomic unsigned long bursts, errors;
    long since_burst;          // frames since the last preamble
    long clean;                // frames without a preamble in UNKNOWN
    int st;                    // 0 = searching, 1 = Pc/Pd, 2 = payload
    int type; int need, have; uint8_t pay[MAXPAY + AV_INPUT_BUFFER_PADDING_SIZE];
    long silent;
    // noise guard
    double el, er, r1, lr; int nw; float ll, lr1;
    // delayed PCM output: only after the whole block has been checked
    float out[NCH * 4096];
    AVCodecContext *ctx; int ctx_type; AVPacket *pkt; AVFrame *frm;
};

const char *format_name(in_format f) {
    static const char *n[] = {"none","checking","pcm","dolby_digital","dts","unsupported","suspect"};
    return n[f];
}
iec_dec *iec_new(frames_cb cb, void *user) {
    iec_dec *d = calloc(1, sizeof *d);
    if (!d) return NULL;
    av_log_set_level(AV_LOG_QUIET);
    d->cb = cb; d->user = user; d->pkt = av_packet_alloc(); d->frm = av_frame_alloc();
    d->fmt = FMT_UNKNOWN;
    return d;
}
void iec_free(iec_dec *d) {
    if (!d) return;
    avcodec_free_context(&d->ctx); av_packet_free(&d->pkt); av_frame_free(&d->frm); free(d);
}
in_format iec_format(const iec_dec *d) { return (in_format)atomic_load(&d->fmt); }
unsigned long iec_bursts(const iec_dec *d) { return atomic_load(&d->bursts); }
unsigned long iec_errors(const iec_dec *d) { return atomic_load(&d->errors); }

static void reset_check(iec_dec *d, in_format f) {
    d->fmt = f; d->clean = 0; d->st = 0; d->el = d->er = d->r1 = d->lr = 0; d->nw = 0;
}
void iec_discontinuity(iec_dec *d) { d->silent = 0; d->since_burst = 0; reset_check(d, FMT_UNKNOWN); }

static int open_dec(iec_dec *d, int type) {
    if (d->ctx && d->ctx_type == type) return 0;
    avcodec_free_context(&d->ctx);
    const AVCodec *c = avcodec_find_decoder(type == 1 ? AV_CODEC_ID_AC3 : AV_CODEC_ID_DTS);
    if (!c || !(d->ctx = avcodec_alloc_context3(c))) return -1;
    d->ctx->thread_count = 1;            // threads would cost latency
    d->ctx->flags |= AV_CODEC_FLAG_LOW_DELAY;
    if (avcodec_open2(d->ctx, c, NULL) < 0) { avcodec_free_context(&d->ctx); return -1; }
    d->ctx_type = type; return 0;
}
static int slot(enum AVChannel c) {
    switch (c) {
    case AV_CHAN_FRONT_LEFT: return FL; case AV_CHAN_FRONT_RIGHT: return FR;
    case AV_CHAN_FRONT_CENTER: return FC; case AV_CHAN_LOW_FREQUENCY: return LFE;
    case AV_CHAN_SIDE_LEFT: case AV_CHAN_BACK_LEFT: return RL;
    case AV_CHAN_SIDE_RIGHT: case AV_CHAN_BACK_RIGHT: return RR;
    case AV_CHAN_BACK_CENTER: return -2;
    default: return -1;
    }
}
static void decode(iec_dec *d) {
    int type = d->type;
    if (open_dec(d, type) < 0) { d->errors++; return; }
    memset(d->pay + d->need, 0, AV_INPUT_BUFFER_PADDING_SIZE);
    d->pkt->data = d->pay; d->pkt->size = d->need;
    if (avcodec_send_packet(d->ctx, d->pkt) < 0) { d->errors++; return; }
    while (avcodec_receive_frame(d->ctx, d->frm) == 0) {
        AVFrame *f = d->frm;
        if (f->sample_rate != 48000 || f->format != AV_SAMPLE_FMT_FLTP) { d->errors++; av_frame_unref(f); continue; }
        if (f->decode_error_flags) d->errors++;
        int nc = f->ch_layout.nb_channels, multi = nc > 2;
        for (int o = 0; o < f->nb_samples; o += 4096) {
            int n = f->nb_samples - o; if (n > 4096) n = 4096;
            memset(d->out, 0, sizeof(float) * NCH * n);
            for (int c = 0; c < nc; c++) {
                int s = nc == 1 ? -3 : slot(av_channel_layout_channel_from_index(&f->ch_layout, c));
                const float *in = (const float *)f->extended_data[c] + o;
                for (int i = 0; i < n; i++) {
                    float *q = d->out + i * NCH;
                    if (s >= 0) q[s] += in[i];
                    else if (s == -2) { q[RL] += .7071f * in[i]; q[RR] += .7071f * in[i]; }
                    else if (s == -3) { q[FL] = q[FR] = .7071f * in[i]; }
                }
            }
            d->cb(d->user, d->out, n, multi);
        }
        av_frame_unref(f);
    }
}

// A bitstream played as PCM sounds like loud white noise: neither neighbouring samples
// nor the left and right channel are correlated. With music, that practically never happens for both.
static int noise_window(iec_dec *d, float l, float r, int running) {
    d->el += l*l; d->er += r*r; d->r1 += l*d->ll + r*d->lr1; d->lr += l*r; d->ll = l; d->lr1 = r;
    int win = running ? NOISE_FAST : NOISE_SLOW;
    if (++d->nw < win) return 0;
    double e = d->el + d->er, rms = sqrt(e / (2.*d->nw)), g = sqrt(d->el * d->er);
    double ac = e > 0 ? fabs(d->r1 / e) : 1, cc = g > 0 ? fabs(d->lr / g) : 1;
    d->el = d->er = d->r1 = d->lr = 0; d->nw = 0;
    return running ? rms > .3 && ac < .2 && cc < .3 : rms > .02 && ac < .15 && cc < .2;
}

void iec_feed(iec_dec *d, const int16_t *s, int n) {
    while (n > 0) {
        int blk = n > 1024 ? 1024 : n, npcm = 0;
        for (int i = 0; i < blk; i++) {
            uint16_t a = (uint16_t)s[2*i], b = (uint16_t)s[2*i+1];
            in_format f = d->fmt;
            d->since_burst++;
            if (a == 0 && b == 0) d->silent++; else d->silent = 0;

            if (d->st == 1) {                       // Pc, Pd
                d->type = a & 0x1f;
                int data = d->type == 1 || (d->type >= 11 && d->type <= 13);
                if (data) {
                    d->need = (b + 7) / 8; d->have = 0;
                    d->st = d->need > 0 && d->need <= MAXPAY ? 2 : 0;
                    d->fmt = d->type == 1 ? FMT_AC3 : FMT_DTS;
                    if (d->type != 1) d->type = 11;
                } else {
                    d->st = 0;
                    // 0 = null, 3 = pause: keep the format. We can't handle anything else.
                    if (d->type != 0 && d->type != 3) d->fmt = FMT_UNSUPPORTED;
                    else if (f != FMT_AC3 && f != FMT_DTS) d->fmt = FMT_UNSUPPORTED;
                }
                continue;
            }
            if (d->st == 2) {
                uint8_t w[4] = { a >> 8, a & 255, b >> 8, b & 255 };
                for (int k = 0; k < 4 && d->have < d->need; k++) d->pay[d->have++] = w[k];
                // decode as soon as the payload is complete, not at the end of the burst
                if (d->have >= d->need) { d->st = 0; d->bursts++; decode(d); }
                continue;
            }
            if (a == PA && b == PB) {
                // mute from here on: PCM collected before this point is harmless
                if (f == FMT_PCM && npcm) { d->cb(d->user, d->out, npcm, 0); npcm = 0; }
                d->st = 1; d->since_burst = 0; d->clean = 0;
                continue;
            }
            if (f == FMT_AC3 || f == FMT_DTS || f == FMT_UNSUPPORTED) {
                if (d->since_burst > STREAM_TIMEOUT) reset_check(d, FMT_UNKNOWN);
                continue;
            }
            float l = (int16_t)a / 32768.f, r = (int16_t)b / 32768.f;
            int noisy = noise_window(d, l, r, f == FMT_PCM);
            if (f == FMT_PCM) {
                if (noisy) { reset_check(d, FMT_SUSPECT); npcm = 0; continue; }
                float *q = d->out + NCH * npcm++;
                q[FL] = l; q[FR] = r; q[FC] = q[LFE] = q[RL] = q[RR] = 0;
            } else {
                if (noisy) { d->clean = 0; d->fmt = FMT_SUSPECT; }
                else if (++d->clean >= PCM_CONFIRM) d->fmt = FMT_PCM;
            }
        }
        if (npcm) d->cb(d->user, d->out, npcm, 0);
        s += 2 * blk; n -= blk;
    }
}

// pisurroundd: S/PDIF, network sources and what Home Assistant plays -> decoder -> DSP -> 6 channels
#define _GNU_SOURCE
#include <alsa/asoundlib.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#include <poll.h>
#include <math.h>
#include <time.h>
#include <malloc.h>
#include "iec61937.h"
#include "asrc.h"
#include "dsp.h"
#include "sweep.h"
#include "chime.h"
#include "stream.h"

#define NSRC 5
#define MEDIA 4             // comes over a socket, all others from a card
static const char *SRC[NSRC] = {"tv", "airplay", "spotify", "bluetooth", "media"};
static const char *CHN[NCH] = {"FL","FR","FC","LFE","RL","RR"};
typedef struct { int id; char dev[96]; asrc q; _Atomic int open; _Atomic unsigned long xruns, lost; _Atomic int err;      // lost: errors that interrupted a signal; err: reason of the last one
    _Atomic int sound; int gap; _Atomic int64_t came, loud; } source;       // for choose(): see hear()
static source src[NSRC];
static iec_dec *dec;
static char out_dev[96] = "hw:CARD=Device,DEV=0", sock_path[108] = "/run/pisurround/engine.sock";
static int period = 128, nperiods = 3, margin_pcm = 192, margin_burst = 288;
static int map[NCH] = {0,1,2,3,4,5}, map_new[NCH], map_set, map_forced;   // map_new/map_set are guarded by plock
static _Atomic int quit_, cur_src = 0, out_open;
static _Atomic uint64_t want;                      // source + 1 in the low byte (0 = automatic). Above it the number of a hold, which ends as soon as something else starts. 0 = fixed
static _Atomic uint32_t broke;                     // number of the last hold that ended this way
static stream media, announce; static _Atomic int duck_left;      // frames until "duck 1" ends by itself
static _Atomic int chimes = 1, chime_want, bye; static pthread_t main_thread;
static _Atomic unsigned long out_xruns; static _Atomic int src_active[NSRC];
static pthread_mutex_t plock = PTHREAD_MUTEX_INITIALIZER;
static dsp_params params; static _Atomic int dirty = 1;
static int meas_by = -1, meas_n;                   // connection that started the measuring signal
static float src_trim[NSRC], lipsync;          // belong to the source, not to the sound profile
static dsp_state dsp;

static const char *start_file;                    // last saved settings, so sound doesn't have to wait for the control service
static int dry;                                  // tests: pace the ALSA dummies ourselves
static int64_t now_us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000LL + t.tv_nsec / 1000; }
static void pace(int64_t *due, int n) { int64_t t = now_us(); *due = (*due < t - 20000 ? t : *due) + n * 1000000LL / 48000; if (*due > t) usleep(*due - t); }
static void on_sig(int s) { (void)s; quit_ = 1; }
static void on_bye(int s) { (void)s; if (out_open) bye = 1; else quit_ = 1; }      // the system goes down: say goodbye first
static void on_hang(int s) { (void)s; static const char m[] = "Realtime thread is stuck, exiting\n"; if (write(2, m, sizeof m - 1) < 0) {} _exit(3); }
static void rt(int prio) {
    if (dry) return;
    // Emergency brake: if a thread computes for 200 ms without a break (broken sound card), the kernel ends
    // the engine instead of letting it block the whole Pi. systemd starts it again.
    struct rlimit rl = { 200000, 400000 }; setrlimit(RLIMIT_RTTIME, &rl);
    struct sched_param sp = { .sched_priority = prio };
    if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp)) fprintf(stderr, "Note: no realtime priority\n");
}
// Card not there yet: every tenth of a second counts while booting, later two seconds are enough
static void retry_wait(void) {
    static struct timespec t0; struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); if (!t0.tv_sec) t0 = t;
    for (int i = t.tv_sec - t0.tv_sec < 60 ? 1 : 20; i && !quit_; i--) usleep(100000);
}
static int parse_map(const char *s, int *t) {
    int used = 0, end = 0; if (sscanf(s, "%d,%d,%d,%d,%d,%d%n", t,t+1,t+2,t+3,t+4,t+5,&end) != 6 || s[end]) return 0;
    for (int i = 0; i < NCH; i++) if (t[i] >= 0 && t[i] < NCH) used |= 1 << t[i];
    return used == (1 << NCH) - 1;
}
static int setup(snd_pcm_t **h, const char *dev, snd_pcm_stream_t dir, int ch, int per, int np) {
    int e = snd_pcm_open(h, dev, dir, 0); if (e < 0) return e;
    snd_pcm_hw_params_t *hw; snd_pcm_hw_params_alloca(&hw); snd_pcm_hw_params_any(*h, hw);
    unsigned rate = 48000; snd_pcm_uframes_t p = per, b = per * np;
    // Forbid resampling: it would destroy a Dolby bitstream
    snd_pcm_hw_params_set_rate_resample(*h, hw, 0);
    if ((e = snd_pcm_hw_params_set_access(*h, hw, SND_PCM_ACCESS_RW_INTERLEAVED)) < 0 ||
        (e = snd_pcm_hw_params_set_format(*h, hw, SND_PCM_FORMAT_S16_LE)) < 0 ||
        (e = snd_pcm_hw_params_set_channels(*h, hw, ch)) < 0 ||
        (e = snd_pcm_hw_params_set_rate(*h, hw, rate, 0)) < 0 ||
        (e = snd_pcm_hw_params_set_period_size_near(*h, hw, &p, NULL)) < 0 ||
        (e = snd_pcm_hw_params_set_buffer_size_near(*h, hw, &b)) < 0 ||
        (e = snd_pcm_hw_params(*h, hw)) < 0) { snd_pcm_close(*h); *h = NULL; return e; }
    snd_pcm_sw_params_t *sw; snd_pcm_sw_params_alloca(&sw); snd_pcm_sw_params_current(*h, sw);
    snd_pcm_sw_params_set_start_threshold(*h, sw, dir == SND_PCM_STREAM_PLAYBACK ? b : 1);
    snd_pcm_sw_params_set_avail_min(*h, sw, p); snd_pcm_sw_params(*h, sw);
    return 0;
}

// What arrives at an input, as seen by choose(). A click counts for 5 ms only, a signal for as long as it lasts
#define SIGNAL 0.0005f         // -66 dBFS
#define START 1920             // so many frames of signal are a start
static void hear(source *s, const float *f, int n, int ch) {
    int64_t now = now_us(); int snd = s->sound, gap = s->gap, loud = -1; if (now - s->came > 100000) snd = 0, gap = 240;
    for (int i = 0; i < n; i++, f += ch) {
        float pk = 0; for (int c = 0; c < ch; c++) if (fabsf(f[c]) > pk) pk = fabsf(f[c]);
        if (pk > SIGNAL) { gap = 0; loud = i; } else gap++;
        if (gap < 240) { if (snd < 2 * START) snd++; } else if (snd) snd--;
    }
    s->sound = snd; s->gap = gap < 240 ? gap : 240; s->came = now; if (loud >= 0) s->loud = now - (n - 1 - loud) * 1000000LL / 48000;
}
static void media_heard(const float *f, int n) { hear(&src[MEDIA], f, n, 2); }
static _Atomic int tv_mode;
static void tv_frames(void *u, const float *f, int n, int multi) {
    source *s = u; int m = iec_format(dec) == FMT_PCM ? 0 : iec_format(dec) == FMT_AC3 ? 1536 : 512;
    if (m != tv_mode) { tv_mode = m; asrc_mode(&s->q, m ? margin_burst : margin_pcm, m); }
    hear(s, f, n, NCH); asrc_push(&s->q, f, n, multi);
}
static void *cap_thread(void *arg) {
    source *s = arg; rt(60); int16_t buf[2 * 1024]; float f[NCH * 1024];
    int per = s->id == 0 ? period : 256, bad = 0; long run = 0; int64_t due = 0;
    while (!quit_) {
        snd_pcm_t *h = NULL; int e = setup(&h, s->dev, SND_PCM_STREAM_CAPTURE, 2, per, s->id == 0 ? 8 : 16);
        if (e < 0) { s->open = 0; retry_wait(); continue; }
        s->open = 1; if (s->id == 0) iec_discontinuity(dec);
        while (!quit_) {
            snd_pcm_sframes_t n = snd_pcm_readi(h, buf, per);
            if (n < 0) {
                s->xruns++;
                if (s->id == 0) {
                    in_format m = iec_format(dec); if (m == FMT_PCM || m == FMT_AC3 || m == FMT_DTS) s->lost++;
                    if (s->err != (int)n) fprintf(stderr, "Input %s: %s after %ld frames\n", s->dev, snd_strerror(n), run);
                    s->err = n; iec_discontinuity(dec);
                    // Without a signal, some cards fail many times a second. Don't keep them and the USB bus busy with that
                    bad = run < 48000 ? bad + 1 : 0; if (bad > 20) for (int i = 0; i < 5 && !quit_; i++) usleep(100000);
                    run = 0;
                }
                if (snd_pcm_recover(h, n, 1) < 0) break;
                continue;
            }
            run += n; if (dry) pace(&due, n);
            if (s->id == 0) iec_feed(dec, buf, n);
            else {
                memset(f, 0, sizeof(float) * NCH * n);
                for (int i = 0; i < n; i++) { f[i*NCH+FL] = buf[2*i]/32768.f; f[i*NCH+FR] = buf[2*i+1]/32768.f; }
                hear(s, f, n, NCH); asrc_push(&s->q, f, n, 0);
            }
        }
        s->open = 0; snd_pcm_close(h);
    }
    return NULL;
}
static void read_chmap(snd_pcm_t *h) {
    if (map_forced) return;
    snd_pcm_chmap_t *m = snd_pcm_get_chmap(h); if (!m) return;
    static const int pos[NCH][2] = {{SND_CHMAP_FL,-1},{SND_CHMAP_FR,-1},{SND_CHMAP_FC,-1},{SND_CHMAP_LFE,-1},
                                    {SND_CHMAP_RL,SND_CHMAP_SL},{SND_CHMAP_RR,SND_CHMAP_SR}};
    int t[NCH], ok = 0;
    for (int c = 0; c < NCH; c++) { t[c] = -1; for (unsigned i = 0; i < m->channels && i < NCH; i++)
        if ((int)m->pos[i] == pos[c][0] || (int)m->pos[i] == pos[c][1]) { t[c] = i; ok++; break; } }
    if (ok == NCH) memcpy(map, t, sizeof t);
    free(m);
}
// Automatic: of all sources that play, the one that started last. It is heard after 40 ms of signal. If none plays, stay.
// When does a source stop? The one you hear after 2 s if another one plays, otherwise after 3 s: gaps between tracks are shorter, and if it goes on
// after all, that is a new start. In the background a pause of 1.5 s is enough to come back with a new start, only TV needs 3 s: films have quiet moments
static atomic_int restarted;       // bits of the inputs that something new started on without a pause: another phone took over
static int choose(int cur) {
    static int act[NSRC]; static unsigned started[NSRC], count; const int64_t t = now_us(); int again = atomic_exchange(&restarted, 0);
    uint64_t w = want; const int held = (int)(w & 255) - 1; int fresh = -1, others = 0, pick = cur; unsigned last = 0;
    for (int i = 0; i < NSRC; i++) if (i != cur) others |= act[i];
    for (int i = 0; i < NSRC; i++) {
        float quiet = (t - src[i].loud) / 1e6f;
        if (act[i] && quiet > (i == cur ? others ? 2 : 3 : i ? 1.5f : 3)) act[i] = 0;
        if (act[i] ? again >> i & 1 : src[i].sound >= START && quiet < .1f) { act[i] = 1; started[i] = ++count; fresh = i; }
        src_active[i] = act[i];
    }
    if (w >> 8 && fresh >= 0 && fresh != held) {       // afterwards, the source that was held comes next
        started[held] = ++count; started[fresh] = ++count;
        if (atomic_compare_exchange_strong(&want, &w, 0)) { broke = (uint32_t)(w >> 8); w = 0; }
    }
    if (w) return (int)(w & 255) - 1;
    for (int i = 0; i < NSRC; i++) if (act[i] && started[i] > last) { last = started[i]; pick = i; }
    return pick;
}
// Once after booting: /run/pisurround outlives a restart of the engine, but not of the system
static int first_time(void) {
    char p[128]; snprintf(p, sizeof p, "%s", sock_path); char *sl = strrchr(p, '/'); snprintf(sl ? sl + 1 : p, 9, "started");
    int fd = open(p, O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0644); if (fd >= 0) close(fd); return fd >= 0;
}
// Announcements and chimes, on top of the source. They pass the crossover and the volume like everything else
static void mix_extras(float *in, float *tmp) {
    static chime bell; static float duck = 1, level; static int hold, left = -1; const int leaving = bye; int c = atomic_exchange(&chime_want, 0);
    const float even = powf(10.f, -dsp.p.trim_db / 20.f), low = powf(10.f, -15 / 20.f);         // the level of the source doesn't concern them
    if (stream_pull(&announce, tmp, period)) hold = 14400; else if (hold > 0) hold -= period;   // not up again in every pause for breath
    int d = duck_left; if (d > 0) atomic_compare_exchange_strong(&duck_left, &d, d > period ? d - period : 0);
    const float to = leaving ? 0 : hold > 0 || d > 0 ? low : 1;
    for (int i = 0; i < period; i++) {
        duck += (to - duck) * (to < duck ? .0008f : .00015f);
        for (int k = 0; k < NCH; k++) in[i*NCH+k] *= duck;
        in[i*NCH+FL] += tmp[2*i] * even; in[i*NCH+FR] += tmp[2*i+1] * even;
    }
    if (leaving) {
        if (left < 0) { left = 4800 + (int)(dsp.p.lipsync_ms * 48); if (chimes && !dsp.p.mute && dsp.mpos < 0) chime_start(&bell, chime_find("off"), 0); else bell.now = 0; }
        if (!bell.now && (left -= period) <= 0) { quit_ = 1; pthread_kill(main_thread, SIGTERM); }
    } else if (c) chime_start(&bell, (c & 255) - 1, c >> 8);
    if (dsp.mpos >= 0) bell.now = bell.next = 0;                                 // never into a measurement
    // As loud as quiet music, and at most -30 dBFS at the output, however far the volume is turned up
    const float want_level = fminf(.3f, .032f / fmaxf(dsp.vol, 1e-3f)) * even;
    if (bell.pos <= 0) level = want_level;
    if (chime_next(&bell, tmp, period)) for (int i = 0; i < period; i++) { level += (want_level - level) * .002f; in[i*NCH+FL] += tmp[i] * level; in[i*NCH+FR] += tmp[i] * level; }
}
static void *play_thread(void *arg) {
    (void)arg; rt(70);
    static float in[NCH*1024], tmp[NCH*1024], out[NCH*1024], two[2*1024]; static unsigned char mu[1024], tmu[1024]; static int16_t pcm[NCH*1024];
    unsigned rnd = 1; int cur = 0; float fade = 1; int next = 0, said = 0, greeted = 0; int64_t due = 0;
    while (!quit_) {
        snd_pcm_t *h = NULL; int e = setup(&h, out_dev, SND_PCM_STREAM_PLAYBACK, NCH, period, nperiods);
        if (e < 0) { if (e != said) fprintf(stderr, "Output %s: %s\n", out_dev, snd_strerror(e)); said = e; out_open = 0; retry_wait(); continue; }
        said = 0;
        read_chmap(h); out_open = 1;
        if (!greeted) { greeted = 1; if (first_time() && chimes) chime_want = (chime_find("on") + 1) | 24000 << 8; }      // the card needs a moment
        while (!quit_) {
            if (atomic_load(&dirty) && !pthread_mutex_trylock(&plock)) { dsp_params p = params; p.trim_db = src_trim[cur]; p.lipsync_ms = cur == 0 ? lipsync : 0; dsp_apply(&dsp, &p); if (map_set) { memcpy(map, map_new, sizeof map); map_set = 0; } dirty = 0; pthread_mutex_unlock(&plock); }
            next = choose(next);
            for (int i = 0; i < NSRC; i++) {
                if (i == MEDIA) {
                    if (next == MEDIA && cur != MEDIA) continue;      // nothing of the beginning gets lost
                    stream_pull(&media, two, period); if (i != cur) continue;
                    memset(in, 0, sizeof(float) * NCH * period); memset(mu, 0, period); for (int k = 0; k < period; k++) { in[k*NCH+FL] = two[2*k]; in[k*NCH+FR] = two[2*k+1]; }
                } else if (i == cur) asrc_pull(&src[i].q, in, mu, period);
                else asrc_pull(&src[i].q, tmp, tmu, period);      // keep draining so nothing stale lags behind
            }
            float step = 1.f / 480;
            for (int i = 0; i < period; i++) {
                fade += next == cur ? step : -step; if (fade > 1) fade = 1; if (fade < 0) fade = 0;
                for (int c = 0; c < NCH; c++) in[i*NCH+c] *= fade;
            }
            if (next != cur && fade <= 0) { cur = next; cur_src = cur; dirty = 1; }
            mix_extras(in, two); dsp_process(&dsp, in, mu, out, period);
            for (int i = 0; i < period; i++) for (int c = 0; c < NCH; c++) {
                float d = 0;
                if (out[i*NCH+c] != 0) { rnd = rnd*1664525u+1013904223u; d = (int)(rnd >> 16)/65536.f; rnd = rnd*1664525u+1013904223u; d -= (int)(rnd >> 16)/65536.f; }
                pcm[i*NCH + map[c]] = (int16_t)lrintf(out[i*NCH+c] * 32766.f + d);
            }
            snd_pcm_sframes_t w = snd_pcm_writei(h, pcm, period);
            if (dry) pace(&due, period);
            if (w < 0) { out_xruns++; if (snd_pcm_recover(h, w, 1) < 0) break; }
        }
        out_open = 0; snd_pcm_drop(h); snd_pcm_close(h);
    }
    return NULL;
}
static int chan(const char *s) { for (int c = 0; c < NCH; c++) if (!strcasecmp(s, CHN[c])) return c; return -1; }
static int in(float v, float a, float b) { return isfinite(v) && v >= a && v <= b; }
// Text protocol, one line per command
static void meas_stop(void) { pthread_mutex_lock(&plock); params.meas_id = 0; dirty = 1; meas_by = -1; pthread_mutex_unlock(&plock); }
static int command(char *line, char *rep, size_t cap, int who) {
    char k[24] = "", a[24] = ""; float v = 0, x = 0, y = 0, z = 0; int n = 0;
    if (sscanf(line, "%23s", k) != 1) return snprintf(rep, cap, "{\"ok\":false}\n");
    if (!strcmp(k, "status")) {
        int cur = cur_src; asrc *q = &src[cur].q; int tgt = cur == MEDIA ? stream_fill(&media) : q->target;
        int l = snprintf(rep, cap, "{\"ok\":true,\"source\":\"%s\",\"active\":%s,\"auto\":%s,\"tv_format\":\"%s\",\"out_open\":%s,\"tv_open\":%s,\"buffer_ms\":%.1f,\"ratio_ppm\":%.0f,"
            "\"out_xruns\":%lu,\"tv_xruns\":%lu,\"tv_lost\":%lu,\"tv_error\":\"%s\",\"underruns\":%lu,\"bursts\":%lu,\"decode_errors\":%lu,\"limiter_db\":%.1f,\"night_db\":%.1f,\"volume_db\":%.1f,\"peaks\":{",
            SRC[cur], src_active[cur] ? "true" : "false", !want ? "true" : "false", format_name(iec_format(dec)), out_open ? "true":"false", src[0].open ? "true":"false",
            (tgt + (double)period*nperiods + period)/48. + (cur == 0 ? lipsync : 0), (q->ratio-1)*1e6, out_xruns, src[0].xruns, src[0].lost, src[0].err ? snd_strerror(src[0].err) : "", q->underruns, iec_bursts(dec), iec_errors(dec),
            20*log10f(dsp.reduction > 1e-4f ? dsp.reduction : 1e-4f), dsp.comp_db, params.volume_db);
        for (int c = 0; c < NCH; c++) l += snprintf(rep+l, cap-l, "%s\"%s\":%.1f", c?",":"", CHN[c], 20*log10f(dsp.peak[c] > 1e-5f ? dsp.peak[c] : 1e-5f));
        l += snprintf(rep+l, cap-l, "},\"playing\":["); n = 0;
        for (int i = 0; i < NSRC; i++) if (src_active[i]) l += snprintf(rep+l, cap-l, "%s\"%s\"", n++ ? "," : "", SRC[i]);
        return l + snprintf(rep+l, cap-l, "],\"broke\":%u,\"map\":[%d,%d,%d,%d,%d,%d]}\n", broke, map[0],map[1],map[2],map[3],map[4],map[5]);
    }
    if (!strcmp(k, "measure")) {   // belongs to the connection that starts it and ends with it
        int pos = dsp.mpos, wait = params.meas_id && params.meas_id != dsp.p.meas_id, run = wait || pos >= 0;
        if (sscanf(line, "%*s %23s %f", a, &v) == 2 && !strcmp(a, "start") && in(v, -70, MS_MAX_DB)) {
            if (who < 0 || run || !out_open) return snprintf(rep, cap, "{\"ok\":false,\"error\":\"%s\"}\n", run ? "busy" : "output");
            pthread_mutex_lock(&plock); params.meas_id = ++meas_n; params.meas_db = v; params.test_ch = -1; meas_by = who; dirty = 1; pthread_mutex_unlock(&plock); run = 1; pos = 0;
        } else if (!strcmp(a, "stop")) meas_stop(); else if (*a) return snprintf(rep, cap, "{\"ok\":false,\"error\":\"command\"}\n");
        float t = pos < 0 || wait ? 0 : pos / 48000.f; int n1 = (int)((t - MS_LEAD) / MS_SLOT);
        return snprintf(rep, cap, "{\"ok\":true,\"running\":%s,\"pos\":%.2f,\"total\":%.2f,\"channel\":%s%s%s,\"xruns\":%lu,\"out_open\":%s}\n", run ? "true" : "false", t, MS_LEN,
            run && t >= MS_LEAD && n1 < MS_N ? "\"" : "", run && t >= MS_LEAD && n1 < MS_N ? CHN[MS_CH[n1]] : "null", run && t >= MS_LEAD && n1 < MS_N ? "\"" : "", out_xruns, out_open ? "true" : "false");
    }
    if (!strcmp(k, "source")) {
        char how[8] = ""; unsigned id = 0; int got = sscanf(line, "%*s %23s %7s %u", a, how, &id), s = -2;      // "source tv" is fixed, "source tv hold 7" lasts until something else starts
        if (!strcmp(a, "auto")) s = -1; else for (int i = 0; i < NSRC; i++) if (!strcmp(a, SRC[i])) s = i;
        if (s == -2 || (got > 1 && (got != 3 || strcmp(how, "hold") || !id || s < 0))) return snprintf(rep, cap, "{\"ok\":false,\"error\":\"source\"}\n");
        want = (uint64_t)id << 8 | (unsigned)(s + 1); return snprintf(rep, cap, "{\"ok\":true}\n");
    }
    if (!strcmp(k, "started")) {
        sscanf(line, "%*s %23s", a); int s = -1; for (int i = 0; i < NSRC; i++) if (!strcmp(a, SRC[i])) s = i;
        if (s < 0) return snprintf(rep, cap, "{\"ok\":false,\"error\":\"source\"}\n");
        atomic_fetch_or(&restarted, 1 << s); return snprintf(rep, cap, "{\"ok\":true}\n");
    }
    if (!strcmp(k, "chime")) {
        int c = sscanf(line, "%*s %23s", a) == 1 ? chime_find(a) : -1, busy = dsp.mpos >= 0 || params.meas_id;
        if (c >= 0 && !busy && chimes && out_open) chime_want = c + 1;
        return snprintf(rep, cap, c < 0 ? "{\"ok\":false,\"error\":\"chime\"}\n" : busy ? "{\"ok\":false,\"error\":\"busy\"}\n" : "{\"ok\":true}\n");
    }
    if (!strcmp(k, "duck") || !strcmp(k, "chimes")) {
        int one = sscanf(line, "%*s %d", &n) == 1 && (n == 0 || n == 1); if (one && k[0] == 'd') duck_left = n * 30 * 48000; else if (one) chimes = n;
        return snprintf(rep, cap, one ? "{\"ok\":true}\n" : "{\"ok\":false,\"error\":\"command\"}\n");
    }
    pthread_mutex_lock(&plock); dsp_params p = params; int ok = 1, c, b, n2;
    if (!strcmp(k, "volume") && sscanf(line, "%*s %f", &v) == 1 && in(v, -90, VOL_MAX_DB)) p.volume_db = v;
    else if (!strcmp(k, "maxvolume") && sscanf(line, "%*s %f", &v) == 1 && in(v, -60, VOL_MAX_DB)) p.max_db = v;
    else if (!strcmp(k, "mute") && sscanf(line, "%*s %d", &n) == 1) p.mute = !!n;
    else if (!strcmp(k, "upmix") && sscanf(line, "%*s %23s", a) == 1) {
        if (!strcmp(a,"stereo")) p.upmix = UP_STEREO; else if (!strcmp(a,"all")) p.upmix = UP_ALL; else if (!strcmp(a,"matrix")) p.upmix = UP_MATRIX; else ok = 0; }
    else if (!strcmp(k, "crossover") && sscanf(line, "%*s %f", &v) == 1 && (v == 0 || in(v, 40, 300))) p.xover_hz = v;
    else if (!strcmp(k, "lfe") && sscanf(line, "%*s %f", &v) == 1 && in(v, -20, 12)) p.lfe_db = v;
    else if (!strcmp(k, "center") && sscanf(line, "%*s %f", &v) == 1 && in(v, 0, 1)) p.center_level = v;
    else if (!strcmp(k, "surround") && sscanf(line, "%*s %f", &v) == 1 && in(v, 0, 1)) p.surround_level = v;
    else if (!strcmp(k, "gain") && sscanf(line, "%*s %23s %f", a, &v) == 2 && (c = chan(a)) >= 0 && in(v, -24, 12)) p.gain_db[c] = v;
    else if (!strcmp(k, "delay") && sscanf(line, "%*s %23s %f", a, &v) == 2 && (c = chan(a)) >= 0 && in(v, 0, 99)) p.delay_ms[c] = v;
    else if (!strcmp(k, "polarity") && sscanf(line, "%*s %23s %d", a, &n) == 2 && (c = chan(a)) >= 0) p.polarity[c] = n < 0 ? -1 : 1;
    else if (!strcmp(k, "eq") && (n2 = 0, sscanf(line, "%*s %23s %d %d %f %f %f %d", a, &b, &n, &x, &y, &z, &n2)) >= 6 && n2 >= 0 && n2 <= 2 && (c = chan(a)) >= 0 && b >= 0 && b < NEQ && in(x,20,20000) && in(y,-15,12) && in(z,.2f,10))
        p.eq[c][b] = (eq_band){ !!n, x, y, z, n2 };
    else if (!strcmp(k, "corr") && sscanf(line, "%*s %23s %d %d %f %f %f", a, &b, &n, &x, &y, &z) == 6 && (c = chan(a)) >= 0 && b >= 0 && b < NCORR && in(x,20,1000) && in(y,-12,0) && in(z,.3f,12))
        p.corr[c][b] = (eq_band){ !!n, x, y, z, 0 };          // cuts only, a dip in the room can't be filled up
    else if (!strcmp(k, "corroff") && sscanf(line, "%*s %d", &n) == 1) p.corr_off = !!n;
    else if (!strcmp(k, "bass") && sscanf(line, "%*s %f", &v) == 1 && in(v, -10, 10)) p.bass_db = v;
    else if (!strcmp(k, "treble") && sscanf(line, "%*s %f", &v) == 1 && in(v, -10, 10)) p.treble_db = v;
    else if (!strcmp(k, "dialog") && sscanf(line, "%*s %f", &v) == 1 && in(v, 0, 9)) p.dialog_db = v;
    else if (!strcmp(k, "loudness") && sscanf(line, "%*s %d", &n) == 1) p.loudness = !!n;
    else if (!strcmp(k, "night") && sscanf(line, "%*s %d", &n) == 1 && n >= 0 && n <= 3) p.night = n;
    else if (!strcmp(k, "eqoff") && sscanf(line, "%*s %d", &n) == 1) p.eq_off = !!n;
    else if (!strcmp(k, "subsonic") && sscanf(line, "%*s %f", &v) == 1 && (v == 0 || in(v, 15, 60))) p.subsonic_hz = v;
    else if (!strcmp(k, "lipsync") && sscanf(line, "%*s %f", &v) == 1 && in(v, 0, 200)) lipsync = v;
    else if (!strcmp(k, "trim") && sscanf(line, "%*s %23s %f", a, &v) == 2 && in(v, -12, 12)) { ok = 0; for (int i = 0; i < NSRC; i++) if (!strcmp(a, SRC[i])) { src_trim[i] = v; ok = 1; } }
    else if (!strcmp(k, "map") && sscanf(line, "%*s %23s", a) == 1) { int t[NCH]; if ((ok = parse_map(a, t))) { memcpy(map_new, t, sizeof t); map_set = map_forced = 1; } }
    else if (!strcmp(k, "test") && sscanf(line, "%*s %23s", a) == 1) p.test_ch = chan(a);
    else ok = 0;
    if (ok) { params = p; dirty = 1; }
    pthread_mutex_unlock(&plock);
    return snprintf(rep, cap, ok ? "{\"ok\":true}\n" : "{\"ok\":false,\"error\":\"command\"}\n");
}
static void load_start(void) {
    FILE *f = start_file ? fopen(start_file, "r") : NULL; if (!f) return;
    char l[256], rep[1024]; int bad = 0;
    while (fgets(l, sizeof l, f)) { l[strcspn(l, "\n")] = 0; if (*l && command(l, rep, sizeof rep, -1) > 0 && strncmp(rep, "{\"ok\":true", 10)) bad++; }
    fclose(f); if (bad) fprintf(stderr, "%s: %d lines not understood\n", start_file, bad);
}
static void serve(void) {
    char dir[108]; snprintf(dir, sizeof dir, "%s", sock_path); char *sl = strrchr(dir, '/'); if (sl) { *sl = 0; mkdir(dir, 0755); }
    int ls = listen_on(sock_path); if (ls < 0) { quit_ = 1; return; }
    // Next to it, for sound: see stream.h
    pthread_t t; pthread_attr_t at; pthread_attr_init(&at); pthread_attr_setstacksize(&at, 1 << 18); media.heard = media_heard;      // the default stack would be locked into memory
    for (int i = 0; i < 2; i++) { stream *x = i ? &announce : &media; if (snprintf(x->path, sizeof x->path, "%s/%s.sock", sl ? dir : ".", i ? "announce" : "media") < (int)sizeof x->path) pthread_create(&t, &at, stream_thread, x); }
    enum { MAXC = 8 }; int fd[MAXC]; static char ib[MAXC][1024]; int il[MAXC] = {0}; for (int i = 0; i < MAXC; i++) fd[i] = -1;
    while (!quit_) {
        struct pollfd pf[MAXC+1]; pf[0] = (struct pollfd){ ls, POLLIN, 0 };
        for (int i = 0; i < MAXC; i++) pf[i+1] = (struct pollfd){ fd[i], POLLIN, 0 };
        if (poll(pf, MAXC+1, 300) <= 0) continue;
        for (int i = 0; i < MAXC; i++) if (fd[i] >= 0 && pf[i+1].revents) {
            ssize_t r = read(fd[i], ib[i]+il[i], sizeof ib[i]-il[i]-1);
            if (r <= 0) { if (meas_by == i) meas_stop(); close(fd[i]); fd[i] = -1; il[i] = 0; continue; }
            il[i] += r; ib[i][il[i]] = 0; char *st = ib[i], *nl;
            while ((nl = strchr(st, '\n'))) { *nl = 0; char rep[1024]; int n = command(st, rep, sizeof rep, i); if (send(fd[i], rep, n, MSG_NOSIGNAL) < 0) {} st = nl + 1; }
            il[i] -= st - ib[i]; memmove(ib[i], st, il[i] + 1); if (il[i] >= (int)sizeof ib[i]-1) il[i] = 0;
        }
        if (pf[0].revents & POLLIN) { int c = accept4(ls, NULL, NULL, SOCK_CLOEXEC); int k = 0; while (k < MAXC && fd[k] >= 0) k++; if (k == MAXC) close(c); else if (c >= 0) { fd[k] = c; il[k] = 0; } }
    }
    close(ls); unlink(sock_path); unlink(media.path); unlink(announce.path);
}
int main(int argc, char **argv) {
    static const char *def[MEDIA] = {"hw:CARD=Device,DEV=0","hw:Loopback,1,0","hw:Loopback,1,1","hw:Loopback,1,2"};
    for (int i = 0; i < MEDIA; i++) snprintf(src[i].dev, sizeof src[i].dev, "%s", def[i]);
    dry = getenv("PISURROUND_DRY") != NULL;
    int o; while ((o = getopt(argc, argv, "i:a:s:b:o:p:n:m:M:c:f:S:h")) != -1) switch (o) {
        case 'i': snprintf(src[0].dev, 96, "%s", optarg); break; case 'a': snprintf(src[1].dev, 96, "%s", optarg); break;
        case 's': snprintf(src[2].dev, 96, "%s", optarg); break; case 'b': snprintf(src[3].dev, 96, "%s", optarg); break;
        case 'o': snprintf(out_dev, 96, "%s", optarg); break; case 'p': period = atoi(optarg); break; case 'n': nperiods = atoi(optarg); break;
        case 'm': margin_pcm = atoi(optarg); break; case 'M': margin_burst = atoi(optarg); break; case 'S': snprintf(sock_path, sizeof sock_path, "%s", optarg); break;
        case 'f': start_file = optarg; break;
        case 'c': { int t[NCH]; if (!parse_map(optarg, t)) { fprintf(stderr, "-c needs six different numbers 0-5\n"); return 2; } memcpy(map, t, sizeof t); map_forced = 1; break; }
        default: fprintf(stderr, "pisurroundd -i IN -o OUT [-a airplay] [-s spotify] [-b bluetooth] [-p period] [-n periods] [-m margin_pcm] [-M margin_dolby] [-c FL,FR,FC,LFE,RL,RR] [-f start_commands] [-S socket]\n"); return 2; }
    if (period < 32 || period > 1024 || nperiods < 2 || nperiods > 16 || margin_pcm < 64 || margin_burst < 64) { fprintf(stderr, "Invalid buffer size\n"); return 2; }
    main_thread = pthread_self(); signal(SIGUSR1, on_bye); signal(SIGINT, on_sig); signal(SIGTERM, on_sig); signal(SIGPIPE, SIG_IGN); signal(SIGXCPU, on_hang);
    mallopt(M_ARENA_MAX, 1); mallopt(M_TRIM_THRESHOLD, -1);
    if (mlockall(MCL_CURRENT | MCL_FUTURE)) fprintf(stderr, "Note: memory not locked\n");
    dsp_defaults(&params); load_start(); dsp_init(&dsp, &params);   // before the socket answers: an all-zero state looks like a running measurement
    pthread_t t[MEDIA], pt; pthread_attr_t at; pthread_attr_init(&at); pthread_attr_setstacksize(&at, 1 << 20);
    for (int i = 0; i < NSRC; i++) { src[i].id = i; asrc_init(&src[i].q, i ? 1024 : margin_pcm); }
    dec = iec_new(tv_frames, &src[0]);
    for (int i = 0; i < MEDIA; i++) pthread_create(&t[i], &at, cap_thread, &src[i]);
    pthread_create(&pt, &at, play_thread, NULL);
    serve(); quit_ = 1;
    pthread_join(pt, NULL);
    // Capture threads may be waiting in readi(); the process ends anyway
    return 0;
}

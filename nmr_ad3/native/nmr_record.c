/* nmr_record: the AD3 AnalogIn record-mode stream, in native threads, for nmr_ad3 (WP4).
 *
 * Software scope F4: one continuous record per scan at 125/15 = 8.33 MS/s.  The S3 spike
 * (spikes/ad3_record) showed the Python reader stalls past the device's ~64 Ki-sample FIFO and the
 * C reader does not, so everything on the data path is here, in two threads Python never enters:
 *
 *   reader  time-critical; polls FDwfAnalogInStatus / StatusRecord / StatusData16 on the device
 *           handle Python opened (same process, same dwf.dll) and copies every sample into a
 *           preallocated raw ring per channel; counts lost / corrupted samples and the gaps.
 *   demod   for one channel: volts = raw * scale + offset, mixed down at the band-pass alias
 *           f_alias (cycles per sample, from the sample's absolute index, so the phase is the
 *           same in every scan), FIR low-pass and decimation by D into a complex IQ ring:
 *               iq[m] = sum_k taps[k] * v[m*D + k] * exp(-j 2 pi f_alias (m*D + k))
 *           whose time is (m*D + (ntaps - 1) / 2) / fs.
 *
 * Python configures AnalogIn (rate, range, record length, trigger), allocates the rings, starts
 * the reader (which issues the AnalogIn start itself, so its first poll follows at once), triggers
 * the sequence, then reads the IQ ring (and the raw ring on request) and checks the accounting:
 * received + lost must equal the record length, lost and corrupted must be zero.  (In S3 every slip
 * the SDK did not report showed as a shortfall of whole 64 Ki-sample pages.)
 *
 * Build: build.bat (MSVC x64; links dwf.lib and avrt.lib).  ASCII only.
 */
#include <windows.h>
#include <avrt.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "dwf.h"

#define NMR_API __declspec(dllexport)
#define ABI 2
#define MAX_CH 2
#define MAX_GAPS 4096
#define MAX_TAPS 2048
#define CHUNK_OUT 4096                 /* demodulator outputs per pass */

enum { ST_IDLE = 0, ST_STARTING, ST_ARMED, ST_RUNNING, ST_DONE, ST_ERROR, ST_STOPPED };
enum { F_PRIORITY = 1, F_MMCSS = 2, F_DEMOD = 4, F_START = 8 };

typedef struct {
    int64_t expected, written, lost, corrupted, iq_written;
    int64_t max_backlog, polls, max_demod_lag;
    double max_gap_ms, max_status_ms, t_first_data_s, t_end_s;
    int32_t state, channels, n_gaps, flags;
    char error[256];
} NmrRecStatus;

static struct {
    HDWF hdwf;
    int channels, flags;
    int chan[MAX_CH];                   /* the AnalogIn channel index of each ring (0, 1 real; the
                                           AWG loopbacks after the real and filter channels) */
    int64_t raw_cap, iq_cap, expected;
    int16_t *raw[MAX_CH];
    float *iq;                          /* interleaved re, im */
    /* demodulator */
    int dch, decim, ntaps;
    double f_alias, scale, offset;
    float taps[MAX_TAPS];
    /* shared progress */
    volatile LONG64 written, lost, corrupted, iq_written;
    volatile LONG state, stop;
    int64_t gap_at[MAX_GAPS], gap_lost[MAX_GAPS];
    volatile LONG n_gaps;
    int64_t max_backlog, polls, max_demod_lag;
    double max_gap_ms, max_status_ms, t_first, t_end;
    HANDLE th_reader, th_demod;
    LARGE_INTEGER qpf, t0;
    char error[256];
} R;

static double now_s(void) {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return (double)(t.QuadPart - R.t0.QuadPart) / (double)R.qpf.QuadPart;
}

static void set_error(const char *what, int with_dwf) {
    char msg[512] = "";
    if (with_dwf) FDwfGetLastErrorMsg(msg);
    _snprintf(R.error, sizeof R.error - 1, "%s%s%s", what, msg[0] ? ": " : "", msg);
    InterlockedExchange(&R.state, ST_ERROR);
}

/* ------------------------------------------------------------------ the demodulator core */
/* v holds (nout - 1) * D + ntaps volts starting at absolute index n0 (n0 a multiple of D). */
static void demod_core(const float *v, int64_t n0, int64_t nout, float *out, float *zr, float *zi) {
    const int64_t nin = (nout - 1) * R.decim + R.ntaps;
    const double w = 2.0 * M_PI * R.f_alias;
    const double cw = cos(w), sw = sin(w);
    double ph = 2.0 * M_PI * fmod(R.f_alias * (double)n0, 1.0);
    double re = cos(ph), im = -sin(ph);
    for (int64_t i = 0; i < nin; i++) {
        zr[i] = (float)(v[i] * re);
        zi[i] = (float)(v[i] * im);
        double r2 = re * cw + im * sw;          /* times exp(-j w) */
        im = im * cw - re * sw;
        re = r2;
        if ((i & 1023) == 1023) {               /* renormalise the recurrence */
            double g = 1.0 / sqrt(re * re + im * im);
            re *= g;
            im *= g;
        }
    }
    for (int64_t m = 0; m < nout; m++) {
        const float *a = zr + m * R.decim, *b = zi + m * R.decim;
        double sr = 0, si = 0;
        for (int k = 0; k < R.ntaps; k++) {
            sr += R.taps[k] * a[k];
            si += R.taps[k] * b[k];
        }
        out[2 * m] = (float)sr;
        out[2 * m + 1] = (float)si;
    }
}

/* the absolute index of received sample s: plus every sample lost before it */
static int64_t absolute(int64_t s) {
    int64_t add = 0;
    LONG n = R.n_gaps;
    for (LONG g = 0; g < n && R.gap_at[g] <= s; g++) add += R.gap_lost[g];
    return s + add;
}

static DWORD WINAPI demod_thread(LPVOID unused) {
    (void)unused;
    const int64_t nin_max = (CHUNK_OUT - 1) * (int64_t)R.decim + R.ntaps;
    float *v = (float *)malloc(sizeof(float) * nin_max);
    float *zr = (float *)malloc(sizeof(float) * nin_max), *zi = (float *)malloc(sizeof(float) * nin_max);
    float *out = (float *)malloc(sizeof(float) * 2 * CHUNK_OUT);
    if (!v || !zr || !zi || !out) { set_error("demodulator: out of memory", 0); goto done; }
    int64_t m = 0;                              /* next output index */
    for (;;) {
        int64_t w = R.written;
        int64_t need_first = m * R.decim;
        int64_t avail_out = w >= R.ntaps ? (w - R.ntaps) / R.decim + 1 - m : 0;
        if (w - need_first > R.max_demod_lag) R.max_demod_lag = w - need_first;
        if (w - need_first > R.raw_cap) { set_error("demodulator fell a whole raw ring behind", 0); break; }
        if (avail_out <= 0) {
            LONG st = R.state;
            if (st == ST_DONE || st == ST_ERROR || st == ST_STOPPED) break;
            Sleep(1);
            continue;
        }
        int64_t nout = avail_out < CHUNK_OUT ? avail_out : CHUNK_OUT;
        int64_t nin = (nout - 1) * R.decim + R.ntaps;
        const int16_t *src = R.raw[R.dch];
        for (int64_t i = 0; i < nin; i++)
            v[i] = (float)(src[(need_first + i) % R.raw_cap] * R.scale + R.offset);
        demod_core(v, absolute(need_first), nout, out, zr, zi);
        for (int64_t i = 0; i < nout; i++) {
            int64_t p = (m + i) % R.iq_cap;
            R.iq[2 * p] = out[2 * i];
            R.iq[2 * p + 1] = out[2 * i + 1];
        }
        m += nout;
        InterlockedExchange64(&R.iq_written, m);
    }
done:
    free(v); free(zr); free(zi); free(out);
    return 0;
}

/* ------------------------------------------------------------------ the reader */
static DWORD WINAPI reader_thread(LPVOID unused) {
    (void)unused;
    HANDLE av = NULL;
    DWORD task = 0;
    int16_t *scratch = NULL;
    if (R.flags & F_PRIORITY) SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    if (R.flags & F_MMCSS) av = AvSetMmThreadCharacteristicsA("Pro Audio", &task);
    if ((R.flags & F_START) && !FDwfAnalogInConfigure(R.hdwf, 0, 1)) { set_error("FDwfAnalogInConfigure (start)", 1); goto out; }
    DwfState sts;
    int avail, lost, corrupt, started = 0;
    double last = now_s();
    while (!R.stop && R.written + R.lost < R.expected) {
        double t1 = now_s();
        if (!FDwfAnalogInStatus(R.hdwf, 1, &sts)) { set_error("FDwfAnalogInStatus", 1); goto out; }
        double t2 = now_s();
        if (sts == DwfStateConfig || sts == DwfStatePrefill || sts == DwfStateArmed) {
            InterlockedCompareExchange(&R.state, ST_ARMED, ST_STARTING);
            last = t2;
            continue;
        }
        if (started) {
            double gap = (t2 - last) * 1e3;
            if (gap > R.max_gap_ms) R.max_gap_ms = gap;
            if ((t2 - t1) * 1e3 > R.max_status_ms) R.max_status_ms = (t2 - t1) * 1e3;
        } else {
            InterlockedExchange(&R.state, ST_RUNNING);
        }
        started = 1;
        last = t2;
        R.polls++;
        if (!FDwfAnalogInStatusRecord(R.hdwf, &avail, &lost, &corrupt)) { set_error("FDwfAnalogInStatusRecord", 1); goto out; }
        if (lost) {
            LONG g = R.n_gaps;
            if (g < MAX_GAPS) { R.gap_at[g] = R.written; R.gap_lost[g] = lost; InterlockedExchange(&R.n_gaps, g + 1); }
            InterlockedExchangeAdd64(&R.lost, lost);
        }
        if (corrupt) InterlockedExchangeAdd64(&R.corrupted, corrupt);
        if (avail == 0) {
            if (sts == DwfStateDone) break;
            continue;
        }
        if (R.t_first == 0) R.t_first = t2;
        if (avail > R.max_backlog) R.max_backlog = avail;
        int64_t w = R.written, p = w % R.raw_cap;
        int first = (int)((int64_t)avail < R.raw_cap - p ? avail : R.raw_cap - p);
        for (int c = 0; c < R.channels; c++) {
            if (!FDwfAnalogInStatusData16(R.hdwf, R.chan[c], R.raw[c] + p, 0, first)) { set_error("FDwfAnalogInStatusData16", 1); goto out; }
            if (first < avail && !FDwfAnalogInStatusData16(R.hdwf, R.chan[c], R.raw[c], first, avail - first)) {
                set_error("FDwfAnalogInStatusData16", 1); goto out;
            }
        }
        InterlockedExchange64(&R.written, w + avail);
    }
    R.t_end = now_s();
    InterlockedCompareExchange(&R.state, R.stop ? ST_STOPPED : ST_DONE, ST_RUNNING);
    InterlockedCompareExchange(&R.state, R.stop ? ST_STOPPED : ST_DONE, ST_ARMED);
out:
    if (av) AvRevertMmThreadCharacteristics(av);
    free(scratch);
    return 0;
}

/* ------------------------------------------------------------------ the API */
NMR_API int nmr_rec_abi(void) { return ABI; }

NMR_API void nmr_rec_free(void) {
    for (int c = 0; c < MAX_CH; c++) { if (R.raw[c]) VirtualFree(R.raw[c], 0, MEM_RELEASE); R.raw[c] = NULL; }
    if (R.iq) VirtualFree(R.iq, 0, MEM_RELEASE);
    R.iq = NULL;
    R.raw_cap = R.iq_cap = 0;
}

static void *alloc_touched(size_t bytes) {
    void *p = VirtualAlloc(NULL, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (p) memset(p, 0, bytes);                 /* every page faulted in before the run */
    return p;
}

/* one raw ring of raw_cap samples per AnalogIn channel in idx; iq_cap complex outputs.  Kept across
 * scans while the sizes do not change. */
NMR_API int nmr_rec_alloc(int channels, const int *idx, int64_t raw_cap, int64_t iq_cap) {
    if (R.state == ST_STARTING || R.state == ST_ARMED || R.state == ST_RUNNING) return 0;
    if (channels < 1 || channels > MAX_CH || raw_cap < 65536 || iq_cap < 1024) return 0;
    for (int c = 0; c < channels; c++) R.chan[c] = idx[c];
    if (R.raw_cap == raw_cap && R.iq_cap == iq_cap && R.channels == channels && R.raw[channels - 1]) return 1;
    nmr_rec_free();
    for (int c = 0; c < channels; c++)
        if (!(R.raw[c] = (int16_t *)alloc_touched((size_t)raw_cap * sizeof(int16_t)))) { nmr_rec_free(); return 0; }
    if (!(R.iq = (float *)alloc_touched((size_t)iq_cap * 2 * sizeof(float)))) { nmr_rec_free(); return 0; }
    R.channels = channels;
    R.raw_cap = raw_cap;
    R.iq_cap = iq_cap;
    return 1;
}

NMR_API int nmr_rec_demod_setup(int channel, double f_alias, int decim, const float *taps, int ntaps,
                                double scale, double offset) {
    if (channel < 0 || channel >= MAX_CH || decim < 1 || ntaps < 1 || ntaps > MAX_TAPS) return 0;
    R.dch = channel;
    R.f_alias = f_alias - floor(f_alias);
    R.decim = decim;
    R.ntaps = ntaps;
    memcpy(R.taps, taps, sizeof(float) * ntaps);
    R.scale = scale;
    R.offset = offset;
    return 1;
}

NMR_API int nmr_rec_start(int hdwf, int64_t expected, int flags) {
    if (!R.raw[0] || expected < 1) return 0;
    if (R.state == ST_STARTING || R.state == ST_ARMED || R.state == ST_RUNNING) return 0;
    if ((flags & F_DEMOD) && (R.dch >= R.channels || R.ntaps < 1 || !R.iq)) return 0;
    R.hdwf = hdwf;
    R.flags = flags;
    R.expected = expected;
    R.written = R.lost = R.corrupted = R.iq_written = 0;
    R.n_gaps = 0;
    R.stop = 0;
    R.max_backlog = R.polls = R.max_demod_lag = 0;
    R.max_gap_ms = R.max_status_ms = R.t_first = R.t_end = 0;
    R.error[0] = 0;
    QueryPerformanceFrequency(&R.qpf);
    QueryPerformanceCounter(&R.t0);
    R.state = ST_STARTING;
    R.th_reader = CreateThread(NULL, 0, reader_thread, NULL, 0, NULL);
    if (!R.th_reader) { set_error("CreateThread (reader)", 0); return 0; }
    R.th_demod = NULL;
    if (flags & F_DEMOD) {
        R.th_demod = CreateThread(NULL, 0, demod_thread, NULL, 0, NULL);
        if (!R.th_demod) { R.stop = 1; set_error("CreateThread (demodulator)", 0); return 0; }
    }
    return 1;
}

NMR_API int nmr_rec_status(NmrRecStatus *st) {
    memset(st, 0, sizeof *st);
    st->expected = R.expected;
    st->written = R.written;
    st->lost = R.lost;
    st->corrupted = R.corrupted;
    st->iq_written = R.iq_written;
    st->max_backlog = R.max_backlog;
    st->polls = R.polls;
    st->max_demod_lag = R.max_demod_lag;
    st->max_gap_ms = R.max_gap_ms;
    st->max_status_ms = R.max_status_ms;
    st->t_first_data_s = R.t_first;
    st->t_end_s = R.t_end;
    st->state = R.state;
    st->channels = R.channels;
    st->n_gaps = R.n_gaps;
    st->flags = R.flags;
    memcpy(st->error, R.error, sizeof st->error);
    return 1;
}

/* both threads finished (or the timeout passed): the state, or -1 on a timeout */
NMR_API int nmr_rec_wait(double timeout_s) {
    HANDLE hs[2];
    int n = 0;
    if (R.th_reader) hs[n++] = R.th_reader;
    if (R.th_demod) hs[n++] = R.th_demod;
    if (n) {
        DWORD rc = WaitForMultipleObjects(n, hs, TRUE, timeout_s < 0 ? INFINITE : (DWORD)(timeout_s * 1e3));
        if (rc == WAIT_TIMEOUT) return -1;
        for (int i = 0; i < n; i++) CloseHandle(hs[i]);
        R.th_reader = R.th_demod = NULL;
    }
    return R.state;
}

NMR_API int nmr_rec_stop(void) {
    InterlockedExchange(&R.stop, 1);
    return nmr_rec_wait(5.0);
}

NMR_API int nmr_rec_gap(int i, int64_t *at, int64_t *lost) {
    if (i < 0 || i >= R.n_gaps) return 0;
    *at = R.gap_at[i];
    *lost = R.gap_lost[i];
    return 1;
}

/* copies of the rings; -1 if the range is not (or no longer) in the ring */
NMR_API int64_t nmr_rec_copy_raw(int ch, int64_t start, int64_t n, int16_t *dst) {
    if (ch < 0 || ch >= R.channels || !R.raw[ch]) return -1;
    int64_t w = R.written;
    if (start < 0 || start + n > w || start < w - R.raw_cap) return -1;
    for (int64_t i = 0; i < n; i++) dst[i] = R.raw[ch][(start + i) % R.raw_cap];
    return n;
}

NMR_API int64_t nmr_rec_copy_iq(int64_t start, int64_t n, float *dst) {
    int64_t w = R.iq_written;
    if (!R.iq || start < 0 || start + n > w || start < w - R.iq_cap) return -1;
    for (int64_t i = 0; i < n; i++) {
        int64_t p = (start + i) % R.iq_cap;
        dst[2 * i] = R.iq[2 * p];
        dst[2 * i + 1] = R.iq[2 * p + 1];
    }
    return n;
}

/* the demodulator on a caller's buffer, no device (tests): x holds n raw samples whose first is
 * absolute index n0 (a multiple of D); returns the outputs written to out (interleaved). */
NMR_API int64_t nmr_demod_run(const int16_t *x, int64_t n, int64_t n0, float *out, int64_t max_out) {
    if (R.ntaps < 1 || n < R.ntaps) return 0;
    int64_t total = (n - R.ntaps) / R.decim + 1;
    if (total > max_out) total = max_out;
    const int64_t nin_max = (CHUNK_OUT - 1) * (int64_t)R.decim + R.ntaps;
    float *v = (float *)malloc(sizeof(float) * nin_max);
    float *zr = (float *)malloc(sizeof(float) * nin_max), *zi = (float *)malloc(sizeof(float) * nin_max);
    if (!v || !zr || !zi) { free(v); free(zr); free(zi); return -1; }
    for (int64_t m = 0; m < total; m += CHUNK_OUT) {
        int64_t nout = total - m < CHUNK_OUT ? total - m : CHUNK_OUT;
        int64_t nin = (nout - 1) * R.decim + R.ntaps;
        for (int64_t i = 0; i < nin; i++) v[i] = (float)(x[m * R.decim + i] * R.scale + R.offset);
        demod_core(v, n0 + m * R.decim, nout, out + 2 * m, zr, zi);
    }
    free(v); free(zr); free(zi);
    return total;
}

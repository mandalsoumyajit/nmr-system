/* ad3_record: AD3 AnalogIn record mode read from C, to tell whether the sample losses seen with
 * the Python reader (spikes/s3_record_stream.py) come from Python or from the host below it.
 *
 * W1 plays a continuous sine at f0 into CH1 (loopback).  One thread does nothing but move samples
 * from dwf.dll into a preallocated 1 GiB ring (FDwfAnalogInStatus / StatusRecord / StatusData16);
 * a second thread demodulates every 4096-sample block against its absolute sample index and
 * writes the block phases to a file, so a dropped sample shows as a phase step (the Python wrapper
 * spikes/s3_record_stream_c.py analyses them).  The reader also times the gap between its own
 * successive polls: a long gap there is a stall of the reader thread itself, below Python.
 *
 *   ad3_record N channels seconds phases.bin [p] [m]
 *       p  reader thread time-critical, process high priority
 *       m  also register the reader with MMCSS ("Pro Audio")
 *
 * Prints one line of key=value results.  Build: build.bat (MSVC x64, links dwf.lib, avrt.lib).
 * Nothing but the W1 -> CH1 loopback may be on the AD3: V+ and the DIO lines are left off.
 */
#include <windows.h>
#include <avrt.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "dwf.h"

#define FS 125e6
#define F0 18.292e6
#define TONE_V 0.2
#define RANGE_V 5.0
#define BLOCK 4096
#define RING (1u << 29)                 /* 512 Mi samples = 1 GiB of int16 */
#define MAX_EVENTS 4096

typedef struct { int64_t at; double t; int lost, corrupt, avail; } Event;

static HDWF hdwf;
static int16_t *ring;
static volatile LONG64 g_write;         /* samples written to the ring (stream index) */
static volatile LONG64 g_lost_total;
static volatile LONG g_done;
static int g_channels;
static int64_t g_total;
static double g_fs, g_f_alias;
static LARGE_INTEGER g_qpf, g_t0;

/* reader results */
static Event events[MAX_EVENTS];
static int n_events;
static int64_t n_corrupt, max_avail;
static double max_gap_ms, max_status_ms;
static int64_t gaps_over[5];            /* reader poll gaps over 1, 2, 5, 10, 20 ms */
static const double gap_edges[5] = {1, 2, 5, 10, 20};
static int64_t polls;
/* the samples lost before each gap, for the demodulator's absolute index */
static int64_t gap_at[MAX_EVENTS], gap_lost[MAX_EVENTS];
static volatile LONG n_gaps;
static char err[512];

static double now_s(void) {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return (double)(t.QuadPart - g_t0.QuadPart) / (double)g_qpf.QuadPart;
}

static void fail(const char *what) {
    char msg[512];
    FDwfGetLastErrorMsg(msg);
    _snprintf(err, sizeof err, "%s failed: %s", what, msg);
}

#define CHECK(call, what) do { if (!(call)) { fail(what); goto out; } } while (0)

static DWORD WINAPI reader(LPVOID arg) {
    int prio = ((int *)arg)[0], mmcss = ((int *)arg)[1];
    HANDLE av = NULL;
    DWORD task = 0;
    int16_t *scratch = (int16_t *)malloc(sizeof(int16_t) * (1 << 22));
    if (prio) SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    if (mmcss) av = AvSetMmThreadCharacteristicsA("Pro Audio", &task);
    DwfState sts;
    int avail, lost, corrupt, started = 0;
    double last = now_s();
    while (g_write + g_lost_total < g_total) {
        double t1 = now_s();
        if (!FDwfAnalogInStatus(hdwf, 1, &sts)) { fail("FDwfAnalogInStatus"); break; }
        double t2 = now_s();
        if (!started && (sts == DwfStateConfig || sts == DwfStatePrefill || sts == DwfStateArmed)) { last = t2; continue; }
        if (started) {
            double gap = (t2 - last) * 1e3;
            if (gap > max_gap_ms) max_gap_ms = gap;
            for (int k = 0; k < 5; k++) if (gap > gap_edges[k]) gaps_over[k]++;
            if ((t2 - t1) * 1e3 > max_status_ms) max_status_ms = (t2 - t1) * 1e3;
        }
        started = 1;
        last = t2;
        polls++;
        if (!FDwfAnalogInStatusRecord(hdwf, &avail, &lost, &corrupt)) { fail("FDwfAnalogInStatusRecord"); break; }
        if ((lost || corrupt) && n_events < MAX_EVENTS)
            events[n_events++] = (Event){g_write + g_lost_total, t2, lost, corrupt, avail};
        if (lost) {
            LONG g = n_gaps;
            if (g < MAX_EVENTS) { gap_at[g] = g_write; gap_lost[g] = lost; InterlockedExchange(&n_gaps, g + 1); }
            InterlockedExchangeAdd64(&g_lost_total, lost);
        }
        n_corrupt += corrupt;
        if (avail == 0) {
            if (sts == DwfStateDone) break;
            continue;
        }
        if (avail > max_avail) max_avail = avail;
        int64_t w = g_write;
        int64_t p = w % RING;
        int first = (int)((int64_t)avail < (int64_t)RING - p ? avail : (int64_t)RING - p);
        if (!FDwfAnalogInStatusData16(hdwf, 0, ring + p, 0, first)) { fail("FDwfAnalogInStatusData16"); break; }
        if (first < avail && !FDwfAnalogInStatusData16(hdwf, 0, ring, first, avail - first)) { fail("FDwfAnalogInStatusData16"); break; }
        for (int c = 1; c < g_channels; c++)
            if (!FDwfAnalogInStatusData16(hdwf, c, scratch, 0, avail < (1 << 22) ? avail : (1 << 22))) { fail("FDwfAnalogInStatusData16"); break; }
        InterlockedExchange64(&g_write, w + avail);
    }
    if (av) AvRevertMmThreadCharacteristics(av);
    free(scratch);
    InterlockedExchange(&g_done, 1);
    return 0;
}

typedef struct { FILE *f; int64_t blocks; int64_t max_lag; int overrun; } Demod;

static DWORD WINAPI demod(LPVOID arg) {
    Demod *d = (Demod *)arg;
    int64_t read = 0, lost_before = 0;
    LONG gi = 0;
    const double w = 2.0 * M_PI * g_f_alias;
    const double cw = cos(w), sw = sin(w);
    for (;;) {
        int64_t wr = g_write;
        if (wr - read > d->max_lag) d->max_lag = wr - read;
        if (wr - read > (int64_t)RING) { d->overrun = 1; break; }
        if (wr - read < BLOCK) {
            if (g_done && g_write - read < BLOCK) break;
            Sleep(1);
            continue;
        }
        while (gi < n_gaps && gap_at[gi] <= read) { lost_before += gap_lost[gi]; gi++; }
        /* the phasor at this block's first absolute index, then rotated sample by sample */
        int64_t n0 = read + lost_before;
        double ph0 = 2.0 * M_PI * fmod(g_f_alias * (double)n0, 1.0);
        double re = cos(ph0), im = -sin(ph0), zr = 0, zi = 0;
        for (int k = 0; k < BLOCK; k++) {
            double x = ring[(read + k) % RING];
            zr += x * re;
            zi += x * im;
            double r2 = re * cw + im * sw;      /* multiply by exp(-j w) */
            im = im * cw - re * sw;
            re = r2;
        }
        float rec[2] = {(float)atan2(zi, zr), (float)(sqrt(zr * zr + zi * zi) * 2.0 / BLOCK)};
        fwrite(rec, sizeof rec, 1, d->f);
        d->blocks++;
        read += BLOCK;
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 5) {
        fprintf(stderr, "usage: ad3_record N channels seconds phases.bin [p] [m]\n");
        return 2;
    }
    int n = atoi(argv[1]);
    g_channels = atoi(argv[2]);
    double seconds = atof(argv[3]);
    const char *phases_path = argv[4];
    int flags[2] = {0, 0};
    for (int a = 5; a < argc; a++) {
        if (!strcmp(argv[a], "p")) flags[0] = 1;
        if (!strcmp(argv[a], "m")) flags[1] = 1;
    }
    int rc = 1;
    QueryPerformanceFrequency(&g_qpf);
    QueryPerformanceCounter(&g_t0);
    ring = (int16_t *)VirtualAlloc(NULL, (SIZE_T)RING * sizeof(int16_t), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!ring) { fprintf(stderr, "cannot allocate the ring\n"); return 1; }
    memset(ring, 0, (size_t)RING * sizeof(int16_t));    /* touch every page before the run */
    FILE *pf = fopen(phases_path, "wb");
    if (!pf) { fprintf(stderr, "cannot open %s\n", phases_path); return 1; }

    double f_tone = 0, fs = 0;
    int ndev = 0;
    hdwf = hdwfNone;
    CHECK(FDwfParamSet(DwfParamOnClose, 2), "OnClose shutdown");
    CHECK(FDwfParamSet(DwfParamFrequency, (int)FS), "system clock 125 MHz");
    CHECK(FDwfEnum(enumfilterAll, &ndev), "FDwfEnum");
    if (ndev < 1) { _snprintf(err, sizeof err, "no device"); goto out; }
    CHECK(FDwfDeviceConfigOpen(0, 1, &hdwf), "FDwfDeviceConfigOpen (configuration 1)");
    CHECK(FDwfDeviceAutoConfigureSet(hdwf, 0), "AutoConfigure off");

    CHECK(FDwfAnalogOutReset(hdwf, 0), "AO reset");
    CHECK(FDwfAnalogOutNodeEnableSet(hdwf, 0, AnalogOutNodeCarrier, 1), "AO enable");
    CHECK(FDwfAnalogOutNodeFunctionSet(hdwf, 0, AnalogOutNodeCarrier, funcSine), "AO sine");
    CHECK(FDwfAnalogOutNodeFrequencySet(hdwf, 0, AnalogOutNodeCarrier, F0), "AO frequency");
    CHECK(FDwfAnalogOutNodeAmplitudeSet(hdwf, 0, AnalogOutNodeCarrier, TONE_V), "AO amplitude");
    CHECK(FDwfAnalogOutNodeOffsetSet(hdwf, 0, AnalogOutNodeCarrier, 0.0), "AO offset");
    CHECK(FDwfAnalogOutRunSet(hdwf, 0, 0.0), "AO continuous");
    CHECK(FDwfAnalogOutRepeatSet(hdwf, 0, 0), "AO repeat");
    CHECK(FDwfAnalogOutConfigure(hdwf, 0, 1), "AO start");
    CHECK(FDwfAnalogOutNodeFrequencyGet(hdwf, 0, AnalogOutNodeCarrier, &f_tone), "AO frequency get");

    CHECK(FDwfAnalogInReset(hdwf), "AI reset");
    for (int c = 0; c < 2; c++) CHECK(FDwfAnalogInChannelEnableSet(hdwf, c, c < g_channels), "AI channel");
    for (int c = 0; c < g_channels; c++) {
        CHECK(FDwfAnalogInChannelRangeSet(hdwf, c, RANGE_V), "AI range");
        CHECK(FDwfAnalogInChannelFilterSet(hdwf, c, filterDecimate), "AI decimate");
    }
    CHECK(FDwfAnalogInFrequencySet(hdwf, FS / n), "AI rate");
    CHECK(FDwfAnalogInAcquisitionModeSet(hdwf, acqmodeRecord), "AI record");
    CHECK(FDwfAnalogInRecordLengthSet(hdwf, seconds), "AI record length");
    CHECK(FDwfAnalogInTriggerSourceSet(hdwf, trigsrcNone), "AI no trigger");
    CHECK(FDwfAnalogInConfigure(hdwf, 1, 0), "AI configure");
    CHECK(FDwfAnalogInFrequencyGet(hdwf, &fs), "AI rate get");
    if (fabs(fs - FS / n) > 1e-6 * fs) { _snprintf(err, sizeof err, "AI rate %.4f MS/s, not %.4f", fs / 1e6, FS / n / 1e6); goto out; }
    g_fs = fs;
    g_total = (int64_t)llround(seconds * fs);
    g_f_alias = fmod(f_tone / fs, 1.0);
    Sleep(2000);                        /* Digilent's record example: let the input offset settle */

    if (flags[0]) SetPriorityClass(GetCurrentProcess(), HIGH_PRIORITY_CLASS);
    Demod dm = {pf, 0, 0, 0};
    CHECK(FDwfAnalogInConfigure(hdwf, 0, 1), "AI start");
    QueryPerformanceCounter(&g_t0);
    HANDLE th_r = CreateThread(NULL, 0, reader, flags, 0, NULL);
    HANDLE th_d = CreateThread(NULL, 0, demod, &dm, 0, NULL);
    WaitForSingleObject(th_r, INFINITE);
    WaitForSingleObject(th_d, INFINITE);
    double wall = now_s();
    if (flags[0]) SetPriorityClass(GetCurrentProcess(), NORMAL_PRIORITY_CLASS);
    if (err[0]) goto out;
    if (dm.overrun) { _snprintf(err, sizeof err, "demodulator fell a whole ring behind"); goto out; }

    printf("N=%d channels=%d fs=%.6f seconds=%.1f prio=%d mmcss=%d samples=%lld lost=%lld corrupted=%lld "
           "events=%d max_avail=%lld blocks=%lld wall=%.3f polls=%lld max_gap_ms=%.3f max_status_ms=%.3f "
           "gaps_over_1ms=%lld gaps_over_2ms=%lld gaps_over_5ms=%lld gaps_over_10ms=%lld gaps_over_20ms=%lld "
           "f_alias=%.9f max_demod_lag=%lld\n",
           n, g_channels, fs / 1e6, seconds, flags[0], flags[1], (long long)g_write, (long long)g_lost_total,
           (long long)n_corrupt, n_events, (long long)max_avail, (long long)dm.blocks, wall, (long long)polls,
           max_gap_ms, max_status_ms, (long long)gaps_over[0], (long long)gaps_over[1], (long long)gaps_over[2],
           (long long)gaps_over[3], (long long)gaps_over[4], g_f_alias, (long long)dm.max_lag);
    for (int i = 0; i < n_events && i < 50; i++)
        printf("event at=%lld t=%.3f lost=%d corrupt=%d avail=%d\n", (long long)events[i].at, events[i].t,
               events[i].lost, events[i].corrupt, events[i].avail);
    rc = 0;
out:
    if (err[0]) printf("error=%s\n", err);
    if (hdwf != hdwfNone) {
        FDwfAnalogOutConfigure(hdwf, 0, 0);
        FDwfDeviceClose(hdwf);
    }
    fclose(pf);
    VirtualFree(ring, 0, MEM_RELEASE);
    return rc;
}

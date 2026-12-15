#include "inversion.h"

#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int usage(void)
{
    fprintf(stderr, "Usage: inversion (--no-pi | --pi) [-n 1..10000] "
                    "[--control-us 0..20000] [--deadline-us 100..30000] "
                    "[--csv FILE] [--report FILE]\n");
    return 2;
}

static int parse_unsigned(const char *arg, unsigned min, unsigned max, unsigned *out)
{
    if (!*arg || arg[strspn(arg, "0123456789")])
        return 0;
    errno = 0;
    unsigned long value = strtoul(arg, NULL, 10);
    if (errno || value < min || value > max)
        return 0;
    *out = (unsigned)value;
    return 1;
}

static void metric(FILE *f, const char *name, struct distribution d)
{
    fprintf(f, "%-12s %12.3f %12.3f %12.3f\n", name,
            d.p50 / 1000., d.p99 / 1000., d.max / 1000.);
}

static void diagnosis_report(FILE *f, const struct sample *data, const struct summary *stats)
{
    const unsigned *counts = stats->diagnoses;
    const struct sample *s = &data[stats->worst_response_index];
    int inversion = classify(s);
    fprintf(f, "Diagnoses: healthy=%u hidden=%u critical=%u budget=%u unexplained=%u\n",
            counts[HEALTHY], counts[HIDDEN], counts[CRITICAL], counts[BUDGET], counts[UNEXPLAINED]);
    fprintf(f, "Worst response #%u: %.3f us | %s | %s.\n",
            stats->worst_response_index + 1, stats->response.max / 1000.,
            stats->response.max > stats->deadline_us * UINT64_C(1000) ? "missed" : "met",
            inversion ? "inversion observed" : "no inversion observed");
    if (counts[BUDGET])
        fprintf(f, "Insufficient budget: shorten the %u us owner work or allow more time.%s\n",
                OWNER_US, stats->inversions ? " Also enable priority inheritance." : "");
    else if (counts[CRITICAL])
        fprintf(f, "Deadline-breaking inversion: enable priority inheritance and retest.\n");
    else if (counts[UNEXPLAINED])
        fprintf(f, "Inconclusive miss: inspect wake delay and lock hold time in a trace.\n");
    else if (counts[HIDDEN])
        fprintf(f, "Hidden inversion: enable priority inheritance before load increases.\n");
    else
        fprintf(f, "Healthy: repeat at peak control load to check margin.\n");
}

static void report(FILE *f, const struct sample *data, unsigned n, int pi,
                   const struct summary *stats)
{
    const struct sample *s = &data[stats->worst_index];
    fprintf(f, "Inversion | %s | %u trials | deadline %u us\n",
            pi ? "PTHREAD_PRIO_INHERIT" : "PTHREAD_PRIO_NONE", n, stats->deadline_us);
    fprintf(f, "SCHED_FIFO | brake_loop %d | control_task %d | nav_worker %d\n",
            BRAKE_PRIO, CONTROL_PRIO, NAV_PRIO);
    fprintf(f, "%-12s %12s %12s %12s\n", "Time (us)", "p50", "p99", "max");
    metric(f, "Lock wait", stats->wait);
    metric(f, "Wake delay", stats->wake);
    metric(f, "Response", stats->response);
    fprintf(f, "Inversions: %u/%u | Deadline misses: %u/%u\n",
            stats->inversions, n, stats->misses, n);
    fprintf(f, "Worst wait #%u: brake_loop waited %.3f us for bus_mutex (nav_worker).\n",
            stats->worst_index + 1, stats->wait.max / 1000.);
    if (classify(s))
        fprintf(f, "INVERSION: control_task ran during the wait (%.3f us elapsed).\n",
                (s->control_end_ns - s->control_start_ns) / 1000.);
    else
        fprintf(f, "No inversion observed in this trial: control_task ran after brake_loop.\n");
    diagnosis_report(f, data, stats);
}

static void csv(FILE *f, const struct sample *data, unsigned n)
{
    fprintf(f, "trial,owner_ns,release_ns,wake_ns,request_ns,control_start_ns,"
               "control_end_ns,unlock_ns,acquired_ns,done_ns\n");
    for (unsigned i = 0; i < n; i++) {
        const struct sample *s = &data[i];
        fprintf(f, "%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64
                ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n",
                i + 1, s->owner_ns, s->release_ns, s->wake_ns, s->request_ns,
                s->control_start_ns, s->control_end_ns, s->unlock_ns,
                s->acquired_ns, s->done_ns);
    }
}

/* Publish only complete results. Open readers retain their previous inode. */
static int publish(const char *path, const struct sample *data, unsigned n,
                   int pi, const struct summary *stats)
{
    char tmp[1024];
    if (snprintf(tmp, sizeof tmp, "%s.XXXXXX", path) >= (int)sizeof tmp)
        return ENAMETOOLONG;
    int fd = mkstemp(tmp);
    if (fd < 0)
        return errno;
    FILE *f = fdopen(fd, "w");
    int err = 0;
    if (!f) {
        err = errno;
        close(fd);
    } else {
        if (stats)
            report(f, data, n, pi, stats);
        else
            csv(f, data, n);
        if (ferror(f))
            err = EIO;
        if (fclose(f))
            err = errno;
    }
    if (!err && rename(tmp, path))
        err = errno;
    if (err)
        unlink(tmp);
    return err;
}

int main(int argc, char **argv)
{
    if (argc < 2 || (strcmp(argv[1], "--pi") && strcmp(argv[1], "--no-pi")))
        return usage();
    int pi = !strcmp(argv[1], "--pi");
    unsigned n = 100, control_us = CONTROL_US, deadline_us = DEADLINE_US;
    const char *samples = NULL, *latest = NULL;
    for (int i = 2; i < argc; i += 2) {
        if (i + 1 == argc || !argv[i + 1][0])
            return usage();
        if (!strcmp(argv[i], "-n")) {
            if (!parse_unsigned(argv[i + 1], 1, 10000, &n))
                return usage();
        } else if (!strcmp(argv[i], "--control-us")) {
            if (!parse_unsigned(argv[i + 1], 0, MAX_CONTROL_US, &control_us))
                return usage();
        } else if (!strcmp(argv[i], "--deadline-us")) {
            if (!parse_unsigned(argv[i + 1], MIN_DEADLINE_US, MAX_DEADLINE_US, &deadline_us))
                return usage();
        } else if (!strcmp(argv[i], "--csv"))
            samples = argv[i + 1];
        else if (!strcmp(argv[i], "--report"))
            latest = argv[i + 1];
        else
            return usage();
    }
    if (samples && latest && !strcmp(samples, latest))
        return usage();

    struct sample *data = calloc(n, sizeof(*data));
    if (!data) {
        perror("samples");
        return 1;
    }
    struct summary stats;
    const char *stage = "workload (requires one online CPU and FIFO priorities 20/40/60)";
    int err = run_workload(data, n, pi, control_us);
    if (!err) {
        stage = "invalid event order";
        err = summarize(data, n, deadline_us, &stats);
    }
    if (!err && samples) {
        stage = samples;
        err = publish(samples, data, n, pi, NULL);
    }
    if (!err && latest) {
        stage = latest;
        err = publish(latest, data, n, pi, &stats);
    }
    if (err)
        fprintf(stderr, "%s: %s\n", stage, strerror(err));
    else
        report(stdout, data, n, pi, &stats);
    free(data);
    return err ? 1 : 0;
}

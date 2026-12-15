#ifndef INVERSION_H
#define INVERSION_H

#include <stdint.h>

enum {
    BRAKE_PRIO = 60, CONTROL_PRIO = 40, NAV_PRIO = 20,
    CONTROL_US = 10000, OWNER_US = 350, DEADLINE_US = 5000,
    MAX_CONTROL_US = 20000, MIN_DEADLINE_US = 100, MAX_DEADLINE_US = 30000
};

/* Absolute CLOCK_MONOTONIC timestamps in ns, collected by the three threads. */
struct sample {
    uint64_t owner_ns, release_ns, wake_ns, request_ns;
    uint64_t control_start_ns, control_end_ns;
    uint64_t unlock_ns, acquired_ns, done_ns;
};

struct distribution { uint64_t p50, p99, max; };
enum diagnosis { HEALTHY, HIDDEN, CRITICAL, BUDGET, UNEXPLAINED, DIAGNOSIS_COUNT };
struct summary {
    struct distribution wait, wake, response;
    unsigned deadline_us, misses, inversions, worst_index, worst_response_index;
    unsigned diagnoses[DIAGNOSIS_COUNT];
};

int run_workload(struct sample *out, unsigned count, int pi, unsigned control_us);
int classify(const struct sample *s);
int summarize(const struct sample *samples, unsigned count,
              unsigned deadline_us, struct summary *out);

#endif

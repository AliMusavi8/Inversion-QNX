#include "inversion.h"

#include <errno.h>
#include <stdlib.h>

int classify(const struct sample *s)
{
    if (!s || !s->owner_ns || s->owner_ns > s->release_ns ||
        s->release_ns > s->wake_ns || s->wake_ns > s->request_ns ||
        s->request_ns > s->unlock_ns || s->unlock_ns > s->acquired_ns ||
        s->acquired_ns > s->done_ns ||
        s->control_start_ns < s->request_ns ||
        s->control_start_ns >= s->control_end_ns)
        return -1;

    /* On one CPU, control either finishes before nav resumes or starts
       after brake finishes. An interval spanning unlock violates FIFO. */
    if (s->control_end_ns <= s->unlock_ns)
        return 1;
    return s->control_start_ns >= s->done_ns ? 0 : -1;
}

static int compare_ns(const void *a, const void *b)
{
    uint64_t x = *(const uint64_t *)a;
    uint64_t y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

static struct distribution distribution(uint64_t *values, size_t n)
{
    qsort(values, n, sizeof(*values), compare_ns);
    /* Nearest rank, indexed from zero. Subtraction avoids 99*n overflow. */
    return (struct distribution){
        .p50 = values[(n - 1) / 2],
        .p99 = values[n - 1 - n / 100],
        .max = values[n - 1]
    };
}

int summarize(const struct sample *samples, unsigned count,
              unsigned deadline_us, struct summary *out)
{
    if (!samples || !count || !out ||
        deadline_us < MIN_DEADLINE_US || deadline_us > MAX_DEADLINE_US)
        return EINVAL;

    size_t n = count;
    if (n != count || n > SIZE_MAX / sizeof(uint64_t) / 3)
        return ENOMEM;
    uint64_t *wait = malloc(3 * n * sizeof(*wait));
    if (!wait)
        return ENOMEM;
    uint64_t *wake = wait + n;
    uint64_t *response = wake + n;
    struct summary result = { .deadline_us = deadline_us };

    for (unsigned i = 0; i < count; ++i) {
        const struct sample *s = &samples[i];
        int inversion = classify(s);
        if (inversion < 0) {
            free(wait);
            return EINVAL;
        }
        wait[i] = s->acquired_ns - s->request_ns;
        wake[i] = s->wake_ns - s->release_ns;
        response[i] = s->done_ns - s->release_ns;
        result.inversions += (unsigned)inversion;
        enum diagnosis cause;
        if (response[i] > deadline_us * UINT64_C(1000)) {
            ++result.misses;
            /* The owner alone consumes this budget even with inheritance. */
            cause = deadline_us <= OWNER_US ? BUDGET : (inversion ? CRITICAL : UNEXPLAINED);
        } else {
            cause = inversion ? HIDDEN : HEALTHY;
        }
        ++result.diagnoses[cause];
        if (response[i] > response[result.worst_response_index])
            result.worst_response_index = i;
        if (wait[i] > wait[result.worst_index])
            result.worst_index = i;
    }

    result.wait = distribution(wait, n);
    result.wake = distribution(wake, n);
    result.response = distribution(response, n);
    free(wait);
    *out = result;
    return 0;
}

#include "inversion.h"

#include <errno.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdatomic.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>

enum role { BRAKE, CONTROL, NAV, WORKERS };
static const int priority[] = { BRAKE_PRIO, CONTROL_PRIO, NAV_PRIO };
static const char *const names[] = { "brake_loop", "control_task", "nav_worker" };

struct run {
    struct sample *samples;
    unsigned count, control_us;
    pthread_mutex_t bus;
    sem_t gate[WORKERS]; /* NAV counts ready workers, the others release work. */
    atomic_int error;
};

struct worker {
    struct run *run;
    enum role role;
};

static void stop_workers(struct run *r, int error)
{
    int ok = 0;
    if (atomic_compare_exchange_strong(&r->error, &ok, error)) {
        /* Wake anyone waiting, including after a partial pthread_create. */
        for (int i = 0; i < WORKERS; ++i)
            sem_post(&r->gate[i]);
    }
}

static int wait_gate(struct run *r, enum role role)
{
    while (sem_wait(&r->gate[role]) == -1) {
        if (errno != EINTR)
            return errno;
    }
    return atomic_load(&r->error);
}

static int stamp(uint64_t *ns)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) == -1)
        return errno;
    *ns = (uint64_t)ts.tv_sec * 1000000000ULL + ts.tv_nsec;
    return 0;
}

/* Elapsed busy-spin budgets, including any guest or host preemption. */
static int spin(unsigned us, uint64_t *end)
{
    uint64_t start = 0;
    int rc = stamp(&start);
    if (rc)
        return rc;
    do {
        rc = stamp(end);
        if (rc)
            return rc;
    } while (*end - start < (uint64_t)us * 1000);
    return 0;
}

static int nav_worker(struct run *r, struct sample *s)
{
    /* Each consumer announces once, then blocks until released. Neither can
       announce the next round until this round's work is complete. */
    int rc = wait_gate(r, NAV);
    if (!rc)
        rc = wait_gate(r, NAV);
    if (!rc)
        rc = pthread_mutex_lock(&r->bus);
    if (rc)
        return rc;

    rc = stamp(&s->owner_ns);
    if (!rc)
        rc = stamp(&s->release_ns);
    if (!rc && sem_post(&r->gate[BRAKE]) == -1)
        rc = errno;
    /* On one CPU brake preempts us at the post. Start our budget only
       when scheduled again, so time spent waiting never pays for work. */
    if (!rc)
        rc = spin(OWNER_US, &s->unlock_ns);
    int unlock_rc = pthread_mutex_unlock(&r->bus);
    return rc ? rc : unlock_rc;
}

static int brake_loop(struct run *r, struct sample *s)
{
    int rc = stamp(&s->wake_ns);
    /* Control becomes runnable but cannot preempt brake. */
    if (!rc && r->control_us && sem_post(&r->gate[CONTROL]) == -1)
        rc = errno;
    if (!rc)
        rc = stamp(&s->request_ns);
    if (!rc)
        rc = pthread_mutex_lock(&r->bus);
    if (rc)
        return rc;

    rc = stamp(&s->acquired_ns);
    int unlock_rc = pthread_mutex_unlock(&r->bus);
    if (rc || unlock_rc)
        return rc ? rc : unlock_rc;
    rc = stamp(&s->done_ns);
    /* With no interference, release the idle worker only after brake finishes. */
    if (!rc && !r->control_us && sem_post(&r->gate[CONTROL]) == -1)
        rc = errno;
    return rc;
}

static int control_task(struct sample *s, unsigned us)
{
    int rc = stamp(&s->control_start_ns);
    if (rc || us)
        return rc ? rc : spin(us, &s->control_end_ns);
    /* Keep the empty dispatch measurable even on equal clock reads. */
    do {
        rc = stamp(&s->control_end_ns);
    } while (!rc && s->control_end_ns == s->control_start_ns);
    return rc;
}

static void *work(void *arg)
{
    struct worker *w = arg;
    struct run *r = w->run;
    enum role role = w->role;
    struct sched_param param;
    int policy;
    int rc = pthread_getschedparam(pthread_self(), &policy, &param);
    if (!rc && (policy != SCHED_FIFO || param.sched_priority != priority[role]))
        rc = EPERM;
    if (!rc)
        rc = pthread_setname_np(pthread_self(), names[role]);

    for (unsigned i = 0; !rc && i < r->count; ++i) {
        struct sample *s = &r->samples[i];
        if (role == NAV) {
            rc = nav_worker(r, s);
        } else {
            if (sem_post(&r->gate[NAV]) == -1) {
                rc = errno;
                break;
            }
            rc = wait_gate(r, role);
            if (!rc)
                rc = role == BRAKE ? brake_loop(r, s) : control_task(s, r->control_us);
        }
    }
    if (rc)
        stop_workers(r, rc);
    return NULL;
}

static int launch(struct run *r)
{
    struct worker workers[WORKERS];
    pthread_t threads[WORKERS];
    pthread_attr_t attr;
    int rc = pthread_attr_init(&attr);
    if (rc)
        return rc;
    rc = pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    if (!rc)
        rc = pthread_attr_setschedpolicy(&attr, SCHED_FIFO);

    int started = 0;
    while (!rc && started < WORKERS && !atomic_load(&r->error)) {
        struct sched_param param = { .sched_priority = priority[started] };
        workers[started] = (struct worker){ r, started };
        rc = pthread_attr_setschedparam(&attr, &param);
        if (!rc)
            rc = pthread_create(&threads[started], &attr, work, &workers[started]);
        if (!rc)
            ++started;
    }
    pthread_attr_destroy(&attr);
    if (rc)
        stop_workers(r, rc);
    for (int i = 0; i < started; ++i) {
        rc = pthread_join(threads[i], NULL);
        if (rc)
            stop_workers(r, rc);
    }
    return atomic_load(&r->error);
}

int run_workload(struct sample *out, unsigned count, int pi, unsigned control_us)
{
    if (!out || !count || control_us > MAX_CONTROL_US)
        return EINVAL;
    if (sysconf(_SC_NPROCESSORS_ONLN) != 1)
        return ENOTSUP;

    struct run r = { .samples = out, .count = count, .control_us = control_us };
    atomic_init(&r.error, 0);
    pthread_mutexattr_t attr;
    int protocol = pi ? PTHREAD_PRIO_INHERIT : PTHREAD_PRIO_NONE;
    int actual;
    int rc = pthread_mutexattr_init(&attr);
    if (rc)
        return rc;
    rc = pthread_mutexattr_setprotocol(&attr, protocol);
    if (!rc)
        rc = pthread_mutexattr_getprotocol(&attr, &actual);
    if (!rc && actual != protocol)
        rc = ENOTSUP;
    if (!rc)
        rc = pthread_mutex_init(&r.bus, &attr);
    pthread_mutexattr_destroy(&attr);
    if (rc)
        return rc;

    int initialized = 0;
    while (initialized < WORKERS) {
        if (sem_init(&r.gate[initialized], 0, 0) == -1) {
            rc = errno;
            break;
        }
        ++initialized;
    }
    if (!rc)
        rc = launch(&r);
    while (initialized)
        sem_destroy(&r.gate[--initialized]);
    pthread_mutex_destroy(&r.bus);
    return rc;
}

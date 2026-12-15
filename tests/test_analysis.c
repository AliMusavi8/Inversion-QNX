#include "inversion.h"

#include <assert.h>
#include <errno.h>
#include <stdio.h>

static const struct sample blocked = {
    .owner_ns = 10, .release_ns = 20, .wake_ns = 30, .request_ns = 40,
    .control_start_ns = 50, .control_end_ns = 60,
    .unlock_ns = 70, .acquired_ns = 80, .done_ns = 90
};

static void test_order(void)
{
    struct sample s = blocked;
    assert(classify(NULL) == -1);
    assert(classify(&s) == 1);
    s.control_start_ns = s.request_ns;
    s.control_end_ns = s.unlock_ns;
    assert(classify(&s) == 1);
    s.control_start_ns = s.done_ns;
    s.control_end_ns = s.done_ns + 10;
    assert(classify(&s) == 0);

    struct sample bad[12];
    for (unsigned i = 0; i < 12; ++i)
        bad[i] = blocked;
    bad[0].owner_ns = 0;
    bad[1].release_ns = 9;
    bad[2].wake_ns = 19;
    bad[3].request_ns = 29;
    bad[4].unlock_ns = 39;
    bad[5].acquired_ns = 69;
    bad[6].done_ns = 79;
    bad[7].control_start_ns = 39;
    bad[8].control_end_ns = 50;
    bad[9].control_end_ns = 71;
    bad[10].control_start_ns = 81;
    bad[10].control_end_ns = 100;
    bad[11].control_end_ns = 49;
    for (unsigned i = 0; i < 12; ++i)
        assert(classify(&bad[i]) == -1);
}

static void test_deadline(void)
{
    struct summary out;
    struct sample pair[] = {blocked, blocked};
    uint64_t limit = DEADLINE_US * UINT64_C(1000);
    pair[0].done_ns = pair[0].release_ns + limit;
    pair[1].done_ns = pair[0].done_ns + 1;
    pair[1].control_start_ns = pair[1].done_ns;
    pair[1].control_end_ns = UINT64_MAX;
    assert(summarize(pair, 2, DEADLINE_US, &out) == 0);
    assert(out.misses == 1 && out.inversions == 1 && out.worst_index == 0);
    assert(out.worst_response_index == 1);
    assert(out.diagnoses[HIDDEN] == 1 && out.diagnoses[UNEXPLAINED] == 1);
    assert(out.response.p50 == limit && out.response.p99 == limit + 1);
    assert(summarize(pair, 1, DEADLINE_US, &out) == 0);
    assert(out.misses == 0 && out.wait.p99 == 40 && out.wake.max == 10);

    assert(summarize(pair, 2, MIN_DEADLINE_US, &out) == 0);
    assert(out.misses == 2 && out.deadline_us == MIN_DEADLINE_US);
    assert(out.diagnoses[BUDGET] == 2 && out.inversions == 1);
    assert(summarize(pair, 2, OWNER_US, &out) == 0);
    assert(out.diagnoses[BUDGET] == 2 && out.diagnoses[CRITICAL] == 0);
    assert(summarize(pair, 2, OWNER_US + 1, &out) == 0);
    assert(out.diagnoses[CRITICAL] == 1 && out.diagnoses[UNEXPLAINED] == 1);
    assert(summarize(pair, 2, MAX_DEADLINE_US, &out) == 0);
    assert(out.misses == 0 && out.deadline_us == MAX_DEADLINE_US);
    assert(summarize(pair, 2, MIN_DEADLINE_US - 1, &out) == EINVAL);
    assert(summarize(pair, 2, MAX_DEADLINE_US + 1, &out) == EINVAL);

    assert(out.diagnoses[HEALTHY] == 1 && out.diagnoses[HIDDEN] == 1);
    pair[1].done_ns = 0;
    assert(summarize(pair, 2, DEADLINE_US, &out) == EINVAL);
    assert(summarize(NULL, 1, DEADLINE_US, &out) == EINVAL);
    assert(summarize(pair, 0, DEADLINE_US, &out) == EINVAL);
    assert(summarize(pair, 1, DEADLINE_US, NULL) == EINVAL);
}

static void test_ranks(void)
{
    struct summary out;
    struct sample samples[101];
    for (unsigned i = 0; i < 101; ++i) {
        uint64_t rank = (i + 17) % 101 + 1;
        struct sample *s = &samples[i];
        *s = blocked;
        s->wake_ns = s->release_ns + rank;
        s->request_ns = s->wake_ns;
        s->unlock_ns = s->acquired_ns = s->request_ns + 2 * rank;
        s->done_ns = s->acquired_ns + rank;
        s->control_start_ns = s->done_ns;
        s->control_end_ns = s->done_ns + 1;
    }
    assert(summarize(samples, 101, DEADLINE_US, &out) == 0);
    assert(out.inversions == 0 && out.worst_index == 83);
    assert(out.wake.p50 == 51 && out.wake.p99 == 100 && out.wake.max == 101);
    assert(out.wait.p50 == 102 && out.wait.p99 == 200 && out.wait.max == 202);
    assert(out.response.p50 == 204 && out.response.p99 == 400 && out.response.max == 404);
    assert(summarize(samples, 100, DEADLINE_US, &out) == 0);
    assert(out.wake.p50 == 51 && out.wake.p99 == 100);
}

int main(void)
{
    test_order();
    test_deadline();
    test_ranks();
    puts("analysis tests passed");
    return 0;
}

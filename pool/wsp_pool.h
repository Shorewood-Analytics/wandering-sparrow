#ifndef WSP_POOL_H
#define WSP_POOL_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Opaque bounded POSIX thread pool. No persistent daemon or per-job allocation.
 * Job callbacks must return normally (no pthread_exit, longjmp or cancellation).
 * The caller owns each job argument until that job returns.
 * Result 0 = success, nonzero = failure, counted but not retried.
 * All API status codes are errno-style (0 = success).
 */
#define WSP_POOL_ABI_VERSION 1u
uint32_t wsp_pool_abi_version(void);
typedef struct wsp_pool wsp_pool;
typedef int (*wsp_job_fn)(void *);
/* Completion receives callback result (0 success). Called once on the worker
 * outside pool lock. Context must remain valid until completion returns. */
typedef void (*wsp_job_done_fn)(void *,int);
typedef struct {
    size_t workers,active_limit,capacity,queued,active,waiting_submitters;
    uint64_t accepted,completed,failed;
    int closed;
} wsp_pool_stats;
/* 1..32 workers, 1..4096 queue slots. stack_bytes=0 uses platform default. */
int wsp_pool_create(wsp_pool **out,size_t workers,size_t capacity,size_t stack_bytes);
/* Blocking submit: bounded backpressure. Not permitted inside a pool callback.
 * try_submit returns EAGAIN for a full queue, ECANCELED after close.
 */
int wsp_pool_submit(wsp_pool *p,wsp_job_fn fn,void *arg);
int wsp_pool_try_submit(wsp_pool *p,wsp_job_fn fn,void *arg);
/* Non-blocking asynchronous acceptance and one completion callback per job. */
int wsp_pool_try_submit_async(wsp_pool *p,wsp_job_fn fn,void *arg,wsp_job_done_fn done,void *context);
/* Change permitted concurrent jobs (1..workers); never interrupts active jobs. */
int wsp_pool_set_limit(wsp_pool *p,size_t limit);
/* Stops acceptance and wakes producers; existing jobs drain. Idempotent. */
int wsp_pool_close(wsp_pool *p);
/* Snapshot does not wait. Idle is momentary unless acceptance is closed. */
/* Caller passes sizeof(wsp_pool_stats); mismatch is EINVAL before writing. */
int wsp_pool_get_stats(wsp_pool *p,wsp_pool_stats *out,size_t out_size);
int wsp_pool_wait_idle(wsp_pool *p);
/* Call only after all other API callers have returned. Closes, drains, joins,
 * then frees. Never call from callback. No concurrent use after destruction;
 * pthread_cancel is not a supported control mechanism.
 */
int wsp_pool_destroy(wsp_pool *p);
#ifdef __cplusplus
}
#endif
#endif

# Bounded C17/POSIX pthread worker pool

A reusable static library; no daemon, network access or per-job allocations.
`make -C pool` builds `libwsp_pool.a`; `make -C pool test` exercises concurrent workers, backpressure, close/drain, failure counts, multiple producers and recursive blocking rejection.

Example (caller owns each argument until its callback returns):

    #include "wsp_pool.h"
    static int process(void *arg) { /* bounded independent job */ (void)arg; return 0; }
    /* Check every returned status in real use. */
    wsp_pool *p;
    int rc = wsp_pool_create(&p, 4, 16, 0); /* 4 workers, 16 queued, system stack */
    if (!rc) {
        rc = wsp_pool_submit(p, process, 0);
        wsp_pool_close(p);
        wsp_pool_wait_idle(p);
        wsp_pool_stats stats;
        wsp_pool_get_stats(p, &stats, sizeof stats);
        wsp_pool_destroy(p);
    }

Compile and link with `cc -std=c17 -pthread -Ipool example.c pool/libwsp_pool.a -o example`.
The C ABI is versioned by `WSP_POOL_ABI_VERSION` and `wsp_pool_abi_version()`. Public stats calls require exact struct size, while pool handles remain opaque. Build the static archive separately for each architecture/OS; C ABI is not a universal binary format. Future incompatible signatures/layouts need a new ABI version. Optional C++ smoke test links the same C archive without adding C++ to runtime. The installed header/archive are under the active user-local release's `pool/`.
Choose concurrency from measured workload and memory, not from CPU count alone. `wsp_pool_set_limit(p,n)` changes the active budget within the precreated worker maximum; decreasing it never interrupts running work, and increasing it wakes sleeping workers. Policy is caller-controlled, not an automatic CPU-load governor. `wsp_pool_try_submit_async` submits without queue-blocking and calls a supplied completion function exactly once for accepted jobs that return normally; the callback receives the job result and runs outside the pool lock on a worker. Keep callback/context valid until it returns; callbacks must not block on pool operations. No per-job thread or new event runtime. One to 32 workers, 1–4096 pending jobs. Explicit stack size optional; default is platform choice. Blocking submissions backpressure rather than expand the queue; non-blocking submission returns EAGAIN when full. Close stops acceptance and drains accepted work. Stats report failures; no implicit retry. Callbacks run outside pool lock and must return normally; never pthread_exit, longjmp out, fork with the pool active, or use pthread_cancel. No blocking pool submissions, wait, or destroy from pool callbacks. Caller must stop/join all external API callers before destruction; it must manage argument ownership, external I/O deadlines, and cancellation cooperatively. No claim of power-loss durability, hard real-time deadlines, kernel scheduling control, or production deployment. Debian AMD64 and ARM64 CI; native macOS qualification still pending.

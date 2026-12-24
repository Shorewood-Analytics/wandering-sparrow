#define _POSIX_C_SOURCE 200809L
#include "wsp_pool.h"
#include <pthread.h>
#include <errno.h>
#include <stdlib.h>
#include <stdint.h>

typedef struct {wsp_job_fn fn;void *arg;wsp_job_done_fn done;void *context;} job;
struct wsp_pool {
    pthread_mutex_t lock;
    pthread_cond_t not_empty,not_full,idle;
    pthread_t *threads;
    job *queue;
    size_t workers,limit,capacity,head,tail,queued,active,waiting;
    uint64_t accepted,completed,failed;
    int closed;
};
static _Thread_local wsp_pool *worker_pool;
uint32_t wsp_pool_abi_version(void){return WSP_POOL_ABI_VERSION;}
static void invariant(int rc){if(rc)abort();}
static void lock(wsp_pool*p){invariant(pthread_mutex_lock(&p->lock));}
static void unlock(wsp_pool*p){invariant(pthread_mutex_unlock(&p->lock));}
static void *worker(void *arg){
    wsp_pool*p=arg;worker_pool=p;
    invariant(pthread_setcancelstate(PTHREAD_CANCEL_DISABLE,NULL));
    for(;;){
        lock(p);
        while((!p->queued||p->active>=p->limit)&&!(p->closed&&!p->queued))
            invariant(pthread_cond_wait(&p->not_empty,&p->lock));
        if(!p->queued&&p->closed){unlock(p);break;}
        job j=p->queue[p->head];p->head=(p->head+1)%p->capacity;p->queued--;p->active++;
        if(p->closed&&!p->queued)invariant(pthread_cond_broadcast(&p->not_empty));
        invariant(pthread_cond_signal(&p->not_full));unlock(p);
        int result=j.fn(j.arg);
        if(j.done)j.done(j.context,result);
        lock(p);p->active--;p->completed++;if(result)p->failed++;
        if(!p->queued&&!p->active)invariant(pthread_cond_broadcast(&p->idle));
        if(p->closed&&!p->queued)invariant(pthread_cond_broadcast(&p->not_empty));
        else if(p->queued&&p->active<p->limit)invariant(pthread_cond_signal(&p->not_empty));
        unlock(p);
    }
    worker_pool=NULL;return NULL;
}
int wsp_pool_create(wsp_pool **out,size_t workers,size_t capacity,size_t stack_bytes){
    if(!out)return EINVAL;
    *out=NULL;
    if(!workers||workers>32||!capacity||capacity>4096)return EINVAL;
    wsp_pool*p=calloc(1,sizeof *p);if(!p)return ENOMEM;
    p->threads=calloc(workers,sizeof *p->threads);p->queue=calloc(capacity,sizeof *p->queue);
    if(!p->threads||!p->queue){free(p->threads);free(p->queue);free(p);return ENOMEM;}
    p->workers=workers;p->limit=workers;p->capacity=capacity;
    int rc=pthread_mutex_init(&p->lock,NULL);if(rc)goto fail0;
    rc=pthread_cond_init(&p->not_empty,NULL);if(rc)goto fail1;
    rc=pthread_cond_init(&p->not_full,NULL);if(rc)goto fail2;
    rc=pthread_cond_init(&p->idle,NULL);if(rc)goto fail3;
    pthread_attr_t attr;rc=pthread_attr_init(&attr);if(rc)goto fail4;
    if(stack_bytes){rc=pthread_attr_setstacksize(&attr,stack_bytes);if(rc){invariant(pthread_attr_destroy(&attr));goto fail4;}}
    size_t n=0;
    while(n<workers){rc=pthread_create(&p->threads[n],&attr,worker,p);if(rc)break;n++;}
    invariant(pthread_attr_destroy(&attr));
    if(n!=workers){
        lock(p);p->closed=1;invariant(pthread_cond_broadcast(&p->not_empty));unlock(p);
        for(size_t i=0;i<n;i++)invariant(pthread_join(p->threads[i],NULL));
        goto fail4;
    }
    *out=p;return 0;
fail4: invariant(pthread_cond_destroy(&p->idle));
fail3: invariant(pthread_cond_destroy(&p->not_full));
fail2: invariant(pthread_cond_destroy(&p->not_empty));
fail1: invariant(pthread_mutex_destroy(&p->lock));
fail0: free(p->queue);free(p->threads);free(p);return rc;
}
static int submit(wsp_pool*p,wsp_job_fn fn,void*arg,wsp_job_done_fn done,void*context,int block){
    if(!p||!fn)return EINVAL;
    if(block&&worker_pool)return EDEADLK;
    int oldstate,rc=pthread_setcancelstate(PTHREAD_CANCEL_DISABLE,&oldstate);if(rc)return rc;
    lock(p);
    while(block&&p->queued==p->capacity&&!p->closed){
        p->waiting++;
        invariant(pthread_cond_wait(&p->not_full,&p->lock));
        p->waiting--;
    }
    if(p->closed)rc=ECANCELED;
    else if(p->queued==p->capacity)rc=EAGAIN;
    else if(p->accepted==UINT64_MAX)rc=EOVERFLOW;
    else{
        p->queue[p->tail]=(job){fn,arg,done,context};p->tail=(p->tail+1)%p->capacity;p->queued++;p->accepted++;
        invariant(pthread_cond_signal(&p->not_empty));rc=0;
    }
    unlock(p);
    invariant(pthread_setcancelstate(oldstate,NULL));
    return rc;
}
int wsp_pool_submit(wsp_pool*p,wsp_job_fn fn,void*arg){return submit(p,fn,arg,NULL,NULL,1);}
int wsp_pool_try_submit(wsp_pool*p,wsp_job_fn fn,void*arg){return submit(p,fn,arg,NULL,NULL,0);}
int wsp_pool_try_submit_async(wsp_pool*p,wsp_job_fn fn,void*arg,wsp_job_done_fn done,void*context){
    if(!done)return EINVAL;
    return submit(p,fn,arg,done,context,0);
}
int wsp_pool_set_limit(wsp_pool*p,size_t limit){
    if(!p||!limit)return EINVAL;
    lock(p);
    int rc=0;
    if(limit>p->workers)rc=EINVAL;
    else if(p->closed)rc=ECANCELED;
    else{p->limit=limit;invariant(pthread_cond_broadcast(&p->not_empty));}
    unlock(p);return rc;
}
int wsp_pool_close(wsp_pool*p){
    if(!p)return EINVAL;
    lock(p);p->closed=1;invariant(pthread_cond_broadcast(&p->not_empty));invariant(pthread_cond_broadcast(&p->not_full));unlock(p);
    return 0;
}
int wsp_pool_get_stats(wsp_pool*p,wsp_pool_stats*out,size_t out_size){
    if(!p||!out||out_size!=sizeof *out)return EINVAL;
    lock(p);*out=(wsp_pool_stats){p->workers,p->limit,p->capacity,p->queued,p->active,p->waiting,p->accepted,p->completed,p->failed,p->closed};unlock(p);
    return 0;
}
int wsp_pool_wait_idle(wsp_pool*p){
    if(!p)return EINVAL;
    if(worker_pool)return EDEADLK;
    int oldstate,rc=pthread_setcancelstate(PTHREAD_CANCEL_DISABLE,&oldstate);if(rc)return rc;
    lock(p);while(p->queued||p->active)invariant(pthread_cond_wait(&p->idle,&p->lock));unlock(p);
    invariant(pthread_setcancelstate(oldstate,NULL));return 0;
}
int wsp_pool_destroy(wsp_pool*p){
    if(!p)return EINVAL;
    if(worker_pool)return EDEADLK;
    int oldstate,rc=pthread_setcancelstate(PTHREAD_CANCEL_DISABLE,&oldstate);if(rc)return rc;
    wsp_pool_close(p);
    for(size_t i=0;i<p->workers;i++)invariant(pthread_join(p->threads[i],NULL));
    invariant(pthread_cond_destroy(&p->idle));invariant(pthread_cond_destroy(&p->not_full));
    invariant(pthread_cond_destroy(&p->not_empty));invariant(pthread_mutex_destroy(&p->lock));
    free(p->queue);free(p->threads);free(p);
    invariant(pthread_setcancelstate(oldstate,NULL));return 0;
}

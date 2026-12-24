#define _POSIX_C_SOURCE 200809L
#include "wsp_pool.h"
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"FAIL pthread test at line %d\n",__LINE__);exit(1);}}while(0)
static int noop(void *x){(void)x;return 0;}
static int error_job(void *x){(void)x;return 1;}
typedef struct {pthread_mutex_t lock;pthread_cond_t cv;size_t entered;int release;} gate;
static int gated(void *arg){
    gate*g=arg;CHECK(!pthread_mutex_lock(&g->lock));g->entered++;
    CHECK(!pthread_cond_broadcast(&g->cv));
    while(!g->release)CHECK(!pthread_cond_wait(&g->cv,&g->lock));
    CHECK(!pthread_mutex_unlock(&g->lock));return 0;
}
static void await_gate(gate*g,size_t n){
    struct timespec deadline;CHECK(timespec_get(&deadline,TIME_UTC)==TIME_UTC);deadline.tv_sec+=5;
    CHECK(!pthread_mutex_lock(&g->lock));
    while(g->entered<n)CHECK(!pthread_cond_timedwait(&g->cv,&g->lock,&deadline));
    CHECK(!pthread_mutex_unlock(&g->lock));
}
static void release_gate(gate*g){CHECK(!pthread_mutex_lock(&g->lock));g->release=1;CHECK(!pthread_cond_broadcast(&g->cv));CHECK(!pthread_mutex_unlock(&g->lock));}
static void *delayed_release(void*arg){struct timespec delay={0,50000000};nanosleep(&delay,NULL);release_gate(arg);return NULL;}
static void clear_gate(gate*g){CHECK(!pthread_cond_destroy(&g->cv));CHECK(!pthread_mutex_destroy(&g->lock));}
typedef struct{wsp_pool*p;int rc;} submitter;
static void *blocking_producer(void*arg){submitter*s=arg;s->rc=wsp_pool_submit(s->p,noop,NULL);return NULL;}
typedef struct{atomic_uint*slots;size_t first,count;wsp_pool*p;} producer;
static int mark(void*arg){atomic_uint*x=arg;atomic_fetch_add(x,1);return 0;}
static void *produce(void*arg){producer*p=arg;for(size_t i=0;i<p->count;i++)CHECK(!wsp_pool_submit(p->p,mark,&p->slots[p->first+i]));return NULL;}
static int nested(void*arg){
    wsp_pool*p=arg;
    CHECK(wsp_pool_submit(p,noop,NULL)==EDEADLK);
    CHECK(wsp_pool_wait_idle(p)==EDEADLK);
    CHECK(wsp_pool_destroy(p)==EDEADLK);
    return 0;
}
typedef struct{atomic_uint n;atomic_int result;} completion;
static void completed(void*ctx,int rc){completion*c=ctx;atomic_store(&c->result,rc);atomic_fetch_add(&c->n,1);}
int main(void){
    alarm(15);
    wsp_pool*p=NULL;wsp_pool_stats s;
    CHECK(wsp_pool_create(&p,0,1,0)==EINVAL&&!p);
    CHECK(wsp_pool_create(&p,1,0,0)==EINVAL&&!p);
    CHECK(wsp_pool_create(&p,33,1,0)==EINVAL&&!p);
    CHECK(wsp_pool_create(&p,1,4097,0)==EINVAL&&!p);
    CHECK(wsp_pool_create(&p,1,1,1)==EINVAL&&!p);
    puts("PASS pthread pool rejects invalid worker queue and stack budgets");
    CHECK(!wsp_pool_create(&p,2,2,0));
    CHECK(wsp_pool_abi_version()==WSP_POOL_ABI_VERSION&&wsp_pool_get_stats(p,&s,1)==EINVAL);
    puts("PASS versioned C ABI rejects mismatched public struct size");
    gate g={.lock=PTHREAD_MUTEX_INITIALIZER,.cv=PTHREAD_COND_INITIALIZER};
    CHECK(!wsp_pool_submit(p,gated,&g));CHECK(!wsp_pool_submit(p,gated,&g));await_gate(&g,2);
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.active==2&&s.queued==0);
    puts("PASS two jobs run concurrently outside the queue mutex");
    CHECK(!wsp_pool_try_submit(p,noop,NULL));CHECK(!wsp_pool_try_submit(p,error_job,NULL));
    CHECK(wsp_pool_try_submit(p,noop,NULL)==EAGAIN);
    puts("PASS full bounded queue returns EAGAIN");
    submitter block={p,-1};pthread_t t;CHECK(!pthread_create(&t,NULL,blocking_producer,&block));
    struct timespec pause={0,1000000};size_t spins=0;
    do{CHECK(!wsp_pool_get_stats(p,&s,sizeof s));if(!s.waiting_submitters)nanosleep(&pause,NULL);}while(!s.waiting_submitters&&++spins<5000);
    CHECK(s.waiting_submitters==1);
    CHECK(!wsp_pool_close(p));CHECK(!pthread_join(t,NULL)&&block.rc==ECANCELED);
    CHECK(wsp_pool_try_submit(p,noop,NULL)==ECANCELED);
    puts("PASS close wakes blocked submitter and refuses new work");
    release_gate(&g);CHECK(!wsp_pool_wait_idle(p));
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.accepted==4&&s.completed==4&&s.failed==1&&s.closed&&!s.active&&!s.queued);
    CHECK(!wsp_pool_close(p)&&!wsp_pool_destroy(p));clear_gate(&g);
    puts("PASS close drains accepted jobs and counts failure without retry");
    CHECK(!wsp_pool_create(&p,4,7,0));
    atomic_uint slots[1000];for(size_t i=0;i<1000;i++)atomic_init(&slots[i],0);
    pthread_t producers[4];producer ps[4];
    for(size_t i=0;i<4;i++){ps[i]=(producer){slots,i*250,250,p};CHECK(!pthread_create(&producers[i],NULL,produce,&ps[i]));}
    for(size_t i=0;i<4;i++)CHECK(!pthread_join(producers[i],NULL));
    CHECK(!wsp_pool_submit(p,nested,p));CHECK(!wsp_pool_close(p));CHECK(!wsp_pool_wait_idle(p));
    for(size_t i=0;i<1000;i++)CHECK(atomic_load(&slots[i])==1);
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.accepted==1001&&s.completed==1001&&!s.failed);
    CHECK(!wsp_pool_destroy(p));
    puts("PASS 1000 concurrent producer jobs execute exactly once");
    puts("PASS callback cannot block or destroy its own worker pool");
    CHECK(!wsp_pool_create(&p,1,1,262144));CHECK(!wsp_pool_destroy(p));
    puts("PASS custom 256 KiB stack and empty shutdown");
    CHECK(!wsp_pool_create(&p,4,4,0));
    CHECK(!wsp_pool_set_limit(p,1));
    CHECK(wsp_pool_set_limit(p,0)==EINVAL&&wsp_pool_set_limit(p,5)==EINVAL);
    gate adaptive={.lock=PTHREAD_MUTEX_INITIALIZER,.cv=PTHREAD_COND_INITIALIZER};
    for(int i=0;i<3;i++)CHECK(!wsp_pool_submit(p,gated,&adaptive));
    await_gate(&adaptive,1);
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.active==1&&s.active_limit==1&&s.queued==2);
    CHECK(!wsp_pool_set_limit(p,3));await_gate(&adaptive,3);
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.active==3&&s.active_limit==3);
    puts("PASS live concurrency limit scales queued work up");
    CHECK(!wsp_pool_set_limit(p,1));CHECK(!wsp_pool_submit(p,noop,NULL));
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.active==3&&s.active_limit==1&&s.queued==1);
    release_gate(&adaptive);CHECK(!wsp_pool_wait_idle(p));
    CHECK(!wsp_pool_get_stats(p,&s,sizeof s)&&s.completed==4);
    puts("PASS lower active limit preserves running jobs and drains queue");
    completion c;atomic_init(&c.n,0);atomic_init(&c.result,-1);
    CHECK(!wsp_pool_try_submit_async(p,error_job,NULL,completed,&c));CHECK(!wsp_pool_wait_idle(p));
    CHECK(atomic_load(&c.n)==1&&atomic_load(&c.result)==1);
    CHECK(!wsp_pool_close(p)&&wsp_pool_set_limit(p,2)==ECANCELED);
    CHECK(wsp_pool_try_submit_async(p,noop,NULL,completed,&c)==ECANCELED);
    CHECK(!wsp_pool_destroy(p)&&atomic_load(&c.n)==1);clear_gate(&adaptive);
    puts("PASS async completion reports result once, rejected job has no callback");
    CHECK(!wsp_pool_create(&p,4,4,0));CHECK(!wsp_pool_set_limit(p,1));
    gate drain={.lock=PTHREAD_MUTEX_INITIALIZER,.cv=PTHREAD_COND_INITIALIZER};
    CHECK(!wsp_pool_submit(p,gated,&drain));await_gate(&drain,1);
    CHECK(!wsp_pool_submit(p,noop,NULL)&&!wsp_pool_submit(p,noop,NULL));
    pthread_t releaser;CHECK(!pthread_create(&releaser,NULL,delayed_release,&drain));
    /* Destroy itself closes and joins while a job is gated and backlog remains. */
    CHECK(!wsp_pool_destroy(p));CHECK(!pthread_join(releaser,NULL));clear_gate(&drain);
    puts("PASS direct destroy drains lowered-limit queue and wakes all sleeping workers");
    alarm(0);return 0;
}

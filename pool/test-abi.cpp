#include "wsp_pool.h"
#include <cstdio>
#include <cstdint>
static int mark(void *ptr){++*static_cast<int*>(ptr);return 0;}
int main(){
    if(wsp_pool_abi_version()!=WSP_POOL_ABI_VERSION)return 1;
    wsp_pool *p=nullptr;int n=0;
    if(wsp_pool_create(&p,1,2,0))return 1;
    if(wsp_pool_submit(p,mark,&n)||wsp_pool_close(p)||wsp_pool_wait_idle(p))return 1;
    wsp_pool_stats s{};
    if(wsp_pool_get_stats(p,&s,sizeof s)||n!=1||s.completed!=1||wsp_pool_destroy(p))return 1;
    std::puts("PASS C++ client links versioned static C ABI");
}

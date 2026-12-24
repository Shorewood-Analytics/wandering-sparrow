/* Read-only IMAPS client: Gmail or explicitly loopback synthetic fixture.
 * Password is stdin only. No search mutation, no redirects, no partial fetch output.
 * Caller must verify provenance and MIME fields before taking action.
 */
#include <curl/curl.h>
#include <errno.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_MESSAGE (2U*1024U*1024U)
struct buffer { unsigned char *data; size_t bytes,capacity,limit; };
struct mailbox { int read_only,invalid; uintmax_t uidvalidity; };
static size_t receive(char *p,size_t size,size_t count,void *opaque){
    struct buffer *b=opaque;
    if(size&&count>SIZE_MAX/size)return 0;
    size_t n=size*count;
    if(!n)return 0;
    if(n>b->limit-b->bytes)return 0;
    size_t needed=b->bytes+n;
    if(needed>b->capacity){
        size_t cap=b->capacity?b->capacity:4096;
        while(cap<needed){if(cap>b->limit/2){cap=b->limit;break;}cap*=2;}
        unsigned char *q=realloc(b->data,cap);if(!q)return 0;b->data=q;b->capacity=cap;
    }
    memcpy(b->data+b->bytes,p,n);b->bytes+=n;return n;
}
static size_t header_readonly(char *p,size_t size,size_t count,void *opaque){
    struct mailbox*m=opaque;if(size&&count>SIZE_MAX/size)return 0;size_t n=size*count;
    const char marker[]="[READ-ONLY]";
    for(size_t i=0;i+sizeof marker-1<=n;i++)if(!memcmp(p+i,marker,sizeof marker-1))m->read_only=1;
    const char v[]="[UIDVALIDITY ";
    for(size_t i=0;i+sizeof v-1<n;i++)if(!memcmp(p+i,v,sizeof v-1)){
        size_t j=i+sizeof v-1;uintmax_t x=0;size_t digits=0;
        while(j<n&&p[j]>='0'&&p[j]<='9'){
            if(digits++>=10||x>(UINT32_MAX-(uintmax_t)(p[j]-'0'))/10){m->invalid=1;break;}
            x=x*10+(uintmax_t)(p[j++]-'0');
        }
        if(!digits||j>=n||p[j]!=']'||!x||(m->uidvalidity&&m->uidvalidity!=x))m->invalid=1;
        else m->uidvalidity=x;
    }
    return n;
}
static curl_socket_t no_reconnect(void *opaque,curlsocktype purpose,struct curl_sockaddr *addr){
    (void)opaque;(void)purpose;(void)addr;return CURL_SOCKET_BAD;
}
static void erase(char*s,size_t n){volatile char*p=s;while(n--)*p++=0;}
static int number(const char*s,uintmax_t lo,uintmax_t hi,uintmax_t*out){
    if(!*s||strlen(s)>10||strspn(s,"0123456789")!=strlen(s))return 0;
    errno=0;char*end;uintmax_t n=strtoumax(s,&end,10);if(errno||*end||n<lo||n>hi)return 0;*out=n;return 1;
}
/* Convert exact SEARCH response to bounded, complete UID list. No partial success. */
static int search_output(const struct buffer*b,uintmax_t epoch){
    const char pre[]="* SEARCH";uintmax_t ids[512];size_t count=0,i=sizeof pre-1;
    if(b->bytes<i+2||memcmp(b->data,pre,i)||b->data[b->bytes-2]!='\r'||b->data[b->bytes-1]!='\n')return 0;
    size_t end=b->bytes-2;
    while(i<end){
        if(b->data[i++]!=' ')return 0;
        size_t start=i;uintmax_t n=0;
        while(i<end&&b->data[i]>='0'&&b->data[i]<='9'){
            if(i-start>=10||n>(UINT32_MAX-(uintmax_t)(b->data[i]-'0'))/10)return 0;
            n=n*10+(uintmax_t)(b->data[i++]-'0');
        }
        if(i==start||!n||count>=sizeof ids/sizeof ids[0])return 0;
        for(size_t j=0;j<count;j++)if(ids[j]==n)return 0;
        ids[count++]=n;
    }
    if(printf("UIDVALIDITY %" PRIuMAX "\n",epoch)<0)return 0;
    for(size_t j=0;j<count;j++)if(printf("%" PRIuMAX "\n",ids[j])<0)return 0;
    return fflush(stdout)!=EOF&&!ferror(stdout);
}
static int email_ok(const char*s){
    size_t n=strlen(s);const char*a=strchr(s,'@');
    return n>=3&&n<=254&&a&&a!=s&&a[1]&&!strchr(a+1,'@')&&
      strspn(s,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+._-@")==n;
}
static int date_ok(const char*s){
    /* IMAP date format dd-Mon-yyyy; reject arbitrary IMAP syntax. */
    if(strlen(s)!=11||s[2]!='-'||s[6]!='-'||strspn(s,"0123456789")!=2||strspn(s+7,"0123456789")!=4)return 0;
    const char *months[]={"Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"};
    const int days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    int m=0;while(m<12&&memcmp(s+3,months[m],3))m++;
    int day=(s[0]-'0')*10+s[1]-'0',year=atoi(s+7);
    return m<12&&day>=1&&year>=1970&&year<=2099&&day<=days[m]+(m==1&&year%4==0&&(year%100!=0||year%400==0));
}
static int password_read(char*p){
    char line[128]={0};if(!fgets(line,sizeof line,stdin))return 0;
    char*nl=strchr(line,'\n');size_t n=0;int ok=nl!=NULL;
    if(ok){*nl=0;for(char*s=line;*s;s++){if(*s==' '||*s=='\t')continue;if(n>=16||strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",*s)==NULL){ok=0;break;}p[n++]=*s;}}
    erase(line,sizeof line);return ok&&n==16;
}
int main(int argc,char**argv){
    const char *user=NULL,*op=NULL,*arg=NULL,*ca=NULL;
    char host[80]="imaps://imap.gmail.com:993",password[17]={0},url[160],cmd[80];
    uintmax_t uid=0,port=0,expected_epoch=0;int fixture=0;
    if((argc==6||argc==7)&&!strcmp(argv[1],"--fixture")){
        fixture=1; if(!number(argv[2],1024,65535,&port))return 2;
        int n=snprintf(host,sizeof host,"imaps://127.0.0.1:%" PRIuMAX,port);if(n<0||(size_t)n>=sizeof host)return 2;
        ca=argv[3];user="mock@example.invalid";op=argv[4];arg=argv[5];
        if(argc==7&&(!number(argv[5],1,UINT32_MAX,&expected_epoch)))return 2;
        if(argc==7)arg=argv[6];
    }else if(argc==4||argc==5){user=argv[1];op=argv[2];arg=argv[3];if(!email_ok(user))return 2;
        if(argc==5){if(!number(argv[3],1,UINT32_MAX,&expected_epoch))return 2;arg=argv[4];}
    }else{fputs("usage: mail-fetch ACCOUNT search DD-Mon-YYYY | ACCOUNT fetch UIDVALIDITY UID < app-password\n",stderr);return 2;}
    int searching=!strcmp(op,"search");
    if(searching?(expected_epoch||!date_ok(arg)):strcmp(op,"fetch")||!expected_epoch||!number(arg,1,UINT32_MAX,&uid))return 2;
    if(!password_read(password)){erase(password,sizeof password);return 2;}
    if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK){erase(password,sizeof password);return 3;}
    CURL*c=curl_easy_init();struct buffer b={.limit=MAX_MESSAGE};struct mailbox m={0};int rc=3;
    if(!c)goto done;
#define SET(opt,val) do{if(curl_easy_setopt(c,opt,val)!=CURLE_OK)goto done;}while(0)
    int n=snprintf(url,sizeof url,"%s/INBOX",host);
    if(n<0||(size_t)n>=sizeof url)goto done;
    SET(CURLOPT_URL,url);SET(CURLOPT_USERNAME,user);SET(CURLOPT_PASSWORD,password);
    SET(CURLOPT_LOGIN_OPTIONS,"AUTH=PLAIN");SET(CURLOPT_SSL_VERIFYPEER,1L);SET(CURLOPT_SSL_VERIFYHOST,2L);
    SET(CURLOPT_SSLVERSION,CURL_SSLVERSION_TLSv1_2);SET(CURLOPT_PROTOCOLS_STR,"imaps");
    SET(CURLOPT_FOLLOWLOCATION,0L);SET(CURLOPT_NOPROXY,"*");SET(CURLOPT_NOSIGNAL,1L);
    SET(CURLOPT_CONNECTTIMEOUT,5L);SET(CURLOPT_TIMEOUT,20L);
    if(fixture)SET(CURLOPT_CAINFO,ca);
    SET(CURLOPT_WRITEFUNCTION,receive);SET(CURLOPT_WRITEDATA,&b);
    SET(CURLOPT_CUSTOMREQUEST,"EXAMINE INBOX");SET(CURLOPT_HEADERFUNCTION,header_readonly);SET(CURLOPT_HEADERDATA,&m);
    if(curl_easy_perform(c)!=CURLE_OK||!m.read_only||m.invalid||!m.uidvalidity||(expected_epoch&&m.uidvalidity!=expected_epoch)){fputs("read-only access failed\n",stderr);rc=4;goto done;}
    b.bytes=0;SET(CURLOPT_HEADERFUNCTION,NULL);SET(CURLOPT_HEADERDATA,NULL);SET(CURLOPT_OPENSOCKETFUNCTION,no_reconnect);
    if(searching){
        b.limit=16384;
        n=snprintf(cmd,sizeof cmd,"UID SEARCH SINCE %s",arg);
        if(n<0||(size_t)n>=sizeof cmd)goto done;
        SET(CURLOPT_CUSTOMREQUEST,cmd);
    }else{
        n=snprintf(url,sizeof url,"%s/INBOX/;UID=%" PRIuMAX,host,uid);
        if(n<0||(size_t)n>=sizeof url)goto done;
        SET(CURLOPT_URL,url);SET(CURLOPT_CUSTOMREQUEST,NULL);SET(CURLOPT_MAXFILESIZE_LARGE,(curl_off_t)MAX_MESSAGE);
    }
    if(curl_easy_perform(c)!=CURLE_OK){fputs("read-only operation unsuccessful or oversized\n",stderr);rc=4;goto done;}
    if(searching){rc=search_output(&b,m.uidvalidity)?0:4;goto done;}
    if(!b.bytes){fputs("no message bytes returned\n",stderr);rc=4;goto done;}
    if(b.bytes&&fwrite(b.data,1,b.bytes,stdout)!=b.bytes){rc=4;goto done;}
    rc=fflush(stdout)==EOF||ferror(stdout)?4:0;
done:
    if(c)curl_easy_cleanup(c);
    free(b.data);curl_global_cleanup();erase(password,sizeof password);return rc;
}

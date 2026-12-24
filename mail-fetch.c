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
struct mailbox { int read_only,invalid,phase,fetch_count,closed,tagged_ok; uintmax_t uidvalidity,expected_uid; size_t declared; };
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
static int prefix(const char*p,size_t n,const char*s){size_t z=strlen(s);return n>=z&&!memcmp(p,s,z);}
static int readnum(const char*p,size_t n,size_t*i,uintmax_t max,uintmax_t*out){
    size_t start=*i;uintmax_t x=0;
    while(*i<n&&p[*i]>='0'&&p[*i]<='9'){
        unsigned d=(unsigned)(p[*i]-'0');if(x>(max-d)/10)return 0;
        x=x*10+d;(*i)++;
    }
    if(*i==start)return 0;
    *out=x;return 1;
}
static size_t header_readonly(char *p,size_t size,size_t count,void *opaque){
    struct mailbox*m=opaque;if(size&&count>SIZE_MAX/size)return 0;size_t n=size*count;
    if(n<2||p[n-2]!='\r'||p[n-1]!='\n')return n;
    size_t end=n-2,at=0;
    if(m->phase==-1&&p[0]!='*'&&p[0]!='+'&&!memchr(p,' ',end)){m->invalid=1;return 0;}
    while(at<end&&p[at]!=' ')at++;
    int tagged=at>0&&at<end&&p[0]!='*'&&p[0]!='+';
    const char*rest=at<end?p+at+1:p+end;size_t remain=at<end?end-at-1:0;
    if(prefix(rest,remain,"OK ")){
        const char *code=rest+3;size_t z=remain-3;
        if(tagged){
            if(m->phase==0)m->read_only=prefix(code,z,"[READ-ONLY]");
            else m->tagged_ok=1;
        }
        const char uv[]="[UIDVALIDITY ";
        if(prefix(code,z,uv)){
            size_t i=sizeof uv-1;uintmax_t x;
            if(!readnum(code,z,&i,UINT32_MAX,&x)||!x||i>=z||code[i]!=']'||(m->uidvalidity&&m->uidvalidity!=x))m->invalid=1;
            else m->uidvalidity=x;
        }
        if(m->phase&&prefix(code,z,"[READ-WRITE]"))m->invalid=1;
    }
    if(m->phase&&m->invalid)return 0;
    if(m->phase==2&&p[0]=='*'){
        size_t i=2;uintmax_t seq=0,uid=0,len=0;
        if(prefix(p,end,"* ")&&readnum(p,end,&i,UINT32_MAX,&seq)&&prefix(p+i,end-i," FETCH (")){
            m->fetch_count++;
            i+=strlen(" FETCH (");
            /* Fail closed on unfamiliar layout: UID must accompany the literal. */
            if(!prefix(p+i,end-i,"UID ")){m->invalid=1;return 0;}
            i+=4;
            if(!readnum(p,end,&i,UINT32_MAX,&uid)||uid!=m->expected_uid||!prefix(p+i,end-i," BODY[] {")){
                m->invalid=1;return 0;
            }
            i+=strlen(" BODY[] {");
            if(!readnum(p,end,&i,MAX_MESSAGE,&len)||i+1!=end||p[i]!='}'||!len){m->invalid=1;return 0;}
            m->declared=(size_t)len;
        }
    }else if(m->phase==2&&end==1&&p[0]==')')m->closed=1;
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
/* A bounded subset of RFC 6154 LIST: ASCII flags and quoted or atom
 * names, including modified UTF-7. Unsupported literals fail closed;
 * selected name uses a narrower command/URL-safe subset. Discovery is read-only and must identify one selectable \All. */
#define MAX_FOLDER 255
static int ascii_equal(const char *p,size_t n,const char *s){
    if(n!=strlen(s))return 0;
    for(size_t i=0;i<n;i++){
        unsigned a=(unsigned char)p[i],b=(unsigned char)s[i];
        if(a>='A'&&a<='Z')a+='a'-'A';
        if(b>='A'&&b<='Z')b+='a'-'A';
        if(a!=b)return 0;
    }
    return 1;
}
static int safe_folder(const char*s){
    size_t n=strlen(s);
    return n&&n<=MAX_FOLDER&&strcmp(s,".")&&strcmp(s,"..")&&strspn(s,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ._/-&+,[]()=")==n;
}
static int list_line(const char*p,size_t end,char name[MAX_FOLDER+1],int*all,int*noselect){
    size_t i=strlen("* LIST (");
    if(!prefix(p,end,"* LIST ("))return 0;
    *all=*noselect=0;
    while(i<end&&p[i]!=')'){
        size_t start=i;
        while(i<end&&p[i]!=' '&&p[i]!=')'){
            if((unsigned char)p[i]<33||(unsigned char)p[i]>126||p[i]=='('||p[i]=='"')return 0;
            i++;
        }
        if(start==i)return 0;
        if(ascii_equal(p+start,i-start,"\\All")){if(*all)return 0;*all=1;}
        if(ascii_equal(p+start,i-start,"\\Noselect")||ascii_equal(p+start,i-start,"\\NonExistent"))*noselect=1;
        if(i<end&&p[i]==' '){i++;if(i==end||p[i]==')')return 0;}
    }
    if(i>=end||p[i++]!=')'||i>=end||p[i++]!=' ')return 0;
    if(prefix(p+i,end-i,"NIL "))i+=4;
    else{
        if(i>=end||p[i++]!='"'||i>=end)return 0;
        unsigned char d=(unsigned char)p[i++];
        if(d=='\\'){if(i>=end||(p[i]!='"'&&p[i]!='\\'))return 0;d=(unsigned char)p[i++];}
        else if(d=='"')return 0;
        if(d<32||d>126||end-i<2||p[i++]!='"'||p[i++]!=' ')return 0;
    }
    size_t used=0;
    int quoted=i<end&&p[i]=='"';
    if(quoted)i++;
    while(i<end){
        unsigned char c=(unsigned char)p[i++];
        if(quoted&&c=='"'){if(i!=end)return 0;name[used]=0;return used!=0;}
        if(quoted&&c=='\\'){if(i>=end||(p[i]!='"'&&p[i]!='\\'))return 0;c=(unsigned char)p[i++];}
        else if(!quoted&&(strchr("(){ %*\"\\",c)||c==0))return 0;
        if(c<32||c>126||used>=MAX_FOLDER)return 0;
        name[used++]=(char)c;
    }
    name[used]=0;return !quoted&&used!=0;
}
static int discover_all(const struct buffer*b,char out[MAX_FOLDER+1]){
    int found=0;
    for(int pass=0;pass<2;pass++){
        size_t offset=0,matching=0;
        while(offset<b->bytes){
            const char*p=(const char*)b->data+offset;
            const char*nl=memchr(p,'\n',b->bytes-offset);
            if(!nl||nl==p||nl[-1]!='\r')return 0;
            size_t end=(size_t)(nl-p)-1;
            offset+=(size_t)(nl-p)+1;
            char name[MAX_FOLDER+1];int all,noselect;
            if(!list_line(p,end,name,&all,&noselect))return 0;
            if(!pass&&all){
                if(noselect||found||!safe_folder(name)||ascii_equal(name,strlen(name),"INBOX"))return 0;
                memcpy(out,name,strlen(name)+1);found=1;
            }
            if(pass&&!strcmp(out,name))matching++;
        }
        if(!found||(pass&&matching!=1))return 0;
    }
    return 1;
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
/* Strict single metadata response. INTERNALDATE is server mailbox metadata,
 * not the RFC5322 Date header or proof of sender authenticity. */
static int digits_at(const char*p,size_t n){for(size_t j=0;j<n;j++)if(p[j]<'0'||p[j]>'9')return 0;return 1;}
static int pair(const char*p){return 10*(p[0]-'0')+(p[1]-'0');}
static int metadata_parse(const struct buffer*b,uintmax_t expected_uid,intmax_t*out){
    const char *p=(const char*)b->data;size_t z=b->bytes,i=2;uintmax_t seq,uid;
    if(z<2||!prefix(p,z,"* ")||!readnum(p,z,&i,UINT32_MAX,&seq)||!seq||
       !prefix(p+i,z-i," FETCH (UID "))return 0;
    i+=strlen(" FETCH (UID ");
    if(!readnum(p,z,&i,UINT32_MAX,&uid)||uid!=expected_uid||!prefix(p+i,z-i," INTERNALDATE \""))return 0;
    i+=strlen(" INTERNALDATE \"");
    if(z-i!=30||memcmp(p+i+26,"\")\r\n",4))return 0;
    char date[12],stamp[27];memcpy(stamp,p+i,26);stamp[26]=0;
    memcpy(date,stamp,11);date[11]=0;if(date[0]==' ')date[0]='0';
    if(!date_ok(date)||stamp[11]!=' '||stamp[14]!=':'||stamp[17]!=':'||stamp[20]!=' '||
       (stamp[21]!='+'&&stamp[21]!='-')||!digits_at(stamp+12,2)||!digits_at(stamp+15,2)||
       !digits_at(stamp+18,2)||!digits_at(stamp+22,4)||pair(stamp+12)>23||
       pair(stamp+15)>59||pair(stamp+18)>59||pair(stamp+22)>23||pair(stamp+24)>59)return 0;
    stamp[0]=date[0];stamp[2]=' ';stamp[6]=' ';
    time_t received=curl_getdate(stamp,NULL);if(received<0)return 0;
    *out=(intmax_t)received;return 1;
}
static int password_read(char*p){
    char line[128]={0};if(!fgets(line,sizeof line,stdin))return 0;
    char*nl=strchr(line,'\n');size_t n=0;int ok=nl!=NULL;
    if(ok){*nl=0;for(char*s=line;*s;s++){if(*s==' '||*s=='\t')continue;if(n>=16||strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",*s)==NULL){ok=0;break;}p[n++]=*s;}}
    erase(line,sizeof line);return ok&&n==16;
}
int main(int argc,char**argv){
    const char *user=NULL,*op=NULL,*arg=NULL,*ca=NULL;
    char host[80]="imaps://imap.gmail.com:993",password[17]={0},url[1024],cmd[320],folder[MAX_FOLDER+1]="INBOX";
    const char *expected_folder=NULL;char *encoded=NULL;int k=1;
    uintmax_t uid=0,port=0,expected_epoch=0;int fixture=0;
    if(argc>1&&!strcmp(argv[1],"--all-mail")){
        if(argc<4||!safe_folder(argv[2]))return 2;
        expected_folder=argv[2];k=3;
    }
    if(argc>k&&!strcmp(argv[k],"--fixture")){
        if(argc-k<4||!number(argv[k+1],1024,65535,&port))return 2;
        fixture=1;
        int n=snprintf(host,sizeof host,"imaps://127.0.0.1:%" PRIuMAX,port);if(n<0||(size_t)n>=sizeof host)return 2;
        ca=argv[k+2];user="mock@example.invalid";k+=3;
    }else{
        if(argc<=k||!email_ok(argv[k]))return 2;
        user=argv[k++];
    }
    if(argc<=k){fputs("usage: mail-fetch [--all-mail NAME] ACCOUNT search DATE | fetch|metadata|read UIDVALIDITY UID; ACCOUNT discover-all < app-password\n",stderr);return 2;}
    op=argv[k++];
    int searching=!strcmp(op,"search"),metadata=!strcmp(op,"metadata"),combined=!strcmp(op,"read"),discovery=!strcmp(op,"discover-all");
    intmax_t received=0;
    if(discovery){if(expected_folder||argc!=k)return 2;}
    else if(searching){if(argc!=k+1||!date_ok(argv[k]))return 2;arg=argv[k];}
    else{if((strcmp(op,"fetch")&&!metadata&&!combined)||argc!=k+2||
        !number(argv[k],1,UINT32_MAX,&expected_epoch)||!number(argv[k+1],1,UINT32_MAX,&uid))return 2;}
    if(!password_read(password)){erase(password,sizeof password);return 2;}
    if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK){erase(password,sizeof password);return 3;}
    CURL*c=curl_easy_init();struct buffer b={.limit=MAX_MESSAGE};struct mailbox m={0};int rc=3;
    if(!c)goto done;
#define SET(opt,val) do{if(curl_easy_setopt(c,opt,val)!=CURLE_OK)goto done;}while(0)
    int n=snprintf(url,sizeof url,"%s/",host);
    if(n<0||(size_t)n>=sizeof url)goto done;
    SET(CURLOPT_URL,url);SET(CURLOPT_USERNAME,user);SET(CURLOPT_PASSWORD,password);
    SET(CURLOPT_LOGIN_OPTIONS,"AUTH=PLAIN");SET(CURLOPT_SSL_VERIFYPEER,1L);SET(CURLOPT_SSL_VERIFYHOST,2L);
    SET(CURLOPT_SSLVERSION,CURL_SSLVERSION_TLSv1_2);SET(CURLOPT_PROTOCOLS_STR,"imaps");
    SET(CURLOPT_PATH_AS_IS,1L);SET(CURLOPT_FOLLOWLOCATION,0L);SET(CURLOPT_NOPROXY,"*");SET(CURLOPT_NOSIGNAL,1L);
    SET(CURLOPT_CONNECTTIMEOUT,5L);SET(CURLOPT_TIMEOUT,20L);
    if(fixture)SET(CURLOPT_CAINFO,ca);
    SET(CURLOPT_WRITEFUNCTION,receive);SET(CURLOPT_WRITEDATA,&b);
    SET(CURLOPT_HEADERFUNCTION,header_readonly);SET(CURLOPT_HEADERDATA,&m);
    if(discovery||expected_folder){
        b.limit=65536;m.phase=-1;
        SET(CURLOPT_CUSTOMREQUEST,"LIST \"\" \"*\"");
        if(curl_easy_perform(c)!=CURLE_OK||m.invalid||!discover_all(&b,folder)||
           (expected_folder&&strcmp(expected_folder,folder))){fputs("All Mail discovery unsuccessful\n",stderr);rc=4;goto done;}
        if(discovery){rc=printf("%s\n",folder)<0||fflush(stdout)==EOF||ferror(stdout)?4:0;goto done;}
        b.bytes=0;b.limit=MAX_MESSAGE;m=(struct mailbox){0};
        SET(CURLOPT_OPENSOCKETFUNCTION,no_reconnect);
    }
    encoded=curl_easy_escape(c,folder,0);if(!encoded)goto done;
    n=snprintf(url,sizeof url,"%s/%s",host,encoded);if(n<0||(size_t)n>=sizeof url)goto done;
    n=snprintf(cmd,sizeof cmd,"EXAMINE \"%s\"",folder);if(n<0||(size_t)n>=sizeof cmd)goto done;
    SET(CURLOPT_URL,url);SET(CURLOPT_CUSTOMREQUEST,cmd);
    if(curl_easy_perform(c)!=CURLE_OK||!m.read_only||m.invalid||!m.uidvalidity||(expected_epoch&&m.uidvalidity!=expected_epoch)){fputs("read-only access failed\n",stderr);rc=4;goto done;}
    b.bytes=0;m.phase=(searching||metadata||combined)?1:2;m.expected_uid=uid;SET(CURLOPT_OPENSOCKETFUNCTION,no_reconnect);
    if(searching){
        b.limit=16384;
        n=snprintf(cmd,sizeof cmd,"UID SEARCH SINCE %s",arg);
        if(n<0||(size_t)n>=sizeof cmd)goto done;
        SET(CURLOPT_CUSTOMREQUEST,cmd);
    }else if(metadata||combined){
        b.limit=4096;
        n=snprintf(cmd,sizeof cmd,"UID FETCH %" PRIuMAX " (UID INTERNALDATE)",uid);
        if(n<0||(size_t)n>=sizeof cmd)goto done;
        SET(CURLOPT_CUSTOMREQUEST,cmd);
    }else{
        n=snprintf(url,sizeof url,"%s/%s/;UID=%" PRIuMAX,host,encoded,uid);
        if(n<0||(size_t)n>=sizeof url)goto done;
        SET(CURLOPT_URL,url);SET(CURLOPT_CUSTOMREQUEST,NULL);SET(CURLOPT_MAXFILESIZE_LARGE,(curl_off_t)MAX_MESSAGE);
    }
    if(curl_easy_perform(c)!=CURLE_OK||m.invalid||!m.tagged_ok){fputs("read-only operation unsuccessful, ambiguous or oversized\n",stderr);rc=4;goto done;}
    if(searching){rc=search_output(&b,m.uidvalidity)?0:4;goto done;}
    if(metadata||combined){
        if(!metadata_parse(&b,uid,&received)){fputs("invalid metadata response\n",stderr);rc=4;goto done;}
        if(metadata){
            rc=printf("{\"uidvalidity\":%" PRIuMAX ",\"uid\":%" PRIuMAX ",\"received_epoch\":%" PRIdMAX "}\n",m.uidvalidity,uid,received)<0||fflush(stdout)==EOF||ferror(stdout)?4:0;
            goto done;
        }
        /* Preserve the same read-only socket and mailbox generation for the body. */
        b.bytes=0;b.limit=MAX_MESSAGE;m.phase=2;m.tagged_ok=0;
        n=snprintf(url,sizeof url,"%s/%s/;UID=%" PRIuMAX,host,encoded,uid);
        if(n<0||(size_t)n>=sizeof url)goto done;
        SET(CURLOPT_URL,url);SET(CURLOPT_CUSTOMREQUEST,NULL);SET(CURLOPT_MAXFILESIZE_LARGE,(curl_off_t)MAX_MESSAGE);
        if(curl_easy_perform(c)!=CURLE_OK||m.invalid||!m.tagged_ok){fputs("combined body operation failed\n",stderr);rc=4;goto done;}
    }
    if(!b.bytes||m.fetch_count!=1||!m.closed||b.bytes!=m.declared){fputs("incomplete or mismatched message response\n",stderr);rc=4;goto done;}
    if(combined&&printf("{\"uidvalidity\":%" PRIuMAX ",\"uid\":%" PRIuMAX ",\"received_epoch\":%" PRIdMAX ",\"bytes\":%zu}\n",m.uidvalidity,uid,received,b.bytes)<0){rc=4;goto done;}
    if(b.bytes&&fwrite(b.data,1,b.bytes,stdout)!=b.bytes){rc=4;goto done;}
    rc=fflush(stdout)==EOF||ferror(stdout)?4:0;
done:
    if(encoded)curl_free(encoded);
    if(c)curl_easy_cleanup(c);
    free(b.data);curl_global_cleanup();erase(password,sizeof password);return rc;
}

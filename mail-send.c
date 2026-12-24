/* Explicit single-recipient SMTPS submitter. No scheduling or automatic invocation.
 * Fixture mode is loopback only. Caller must verify attachment origin and authorize send.
 * A 250 receipt means acceptance by the SMTP server, not delivery to the recipient.
 */
#define _POSIX_C_SOURCE 200809L
#include <curl/curl.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define TEXT_CAP (64U*1024U)
#define PHOTO_CAP (1024U*1024U)
struct content{unsigned char *bytes;size_t len;};
static int load(const char*path,size_t limit,struct content*c){
    int fd=open(path,O_RDONLY|O_NONBLOCK|O_NOFOLLOW|O_CLOEXEC);if(fd<0)return 0;
    struct stat st;
    if(fstat(fd,&st)<0||!S_ISREG(st.st_mode)||st.st_size<=0||(uintmax_t)st.st_size>limit){close(fd);return 0;}
    FILE*f=fdopen(fd,"rb");if(!f){close(fd);return 0;}
    c->bytes=malloc(limit+1);if(!c->bytes){fclose(f);return 0;}
    c->len=fread(c->bytes,1,limit+1,f);int ok=!ferror(f)&&c->len<=limit&&c->len>0;
    if(fclose(f)==EOF)ok=0;
    if(!ok){free(c->bytes);c->bytes=NULL;c->len=0;}
    return ok;
}
static int email_ok(const char*s){
    size_t n=strlen(s);const char*a=strchr(s,'@');
    return n>=3&&n<=254&&a&&a!=s&&a[1]&&!strchr(a+1,'@')&&strspn(s,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+._-@")==n;
}
static int subject_ok(const char*s){
    size_t n=strlen(s);if(!n||n>78)return 0;
    for(;*s;s++)if((unsigned char)*s<32||(unsigned char)*s>126)return 0;
    return 1;
}
static int text_ok(const struct content*c){
    for(size_t i=0;i<c->len;){
        unsigned char v=c->bytes[i++];
        if(v<128){if(v==0||v==127||(v<32&&v!='\r'&&v!='\n'&&v!='\t'))return 0;continue;}
        size_t n;unsigned char low=0x80,high=0xbf;
        if(v>=0xc2&&v<=0xdf)n=1;
        else if(v>=0xe0&&v<=0xef){n=2;if(v==0xe0)low=0xa0;if(v==0xed)high=0x9f;}
        else if(v>=0xf0&&v<=0xf4){n=3;if(v==0xf0)low=0x90;if(v==0xf4)high=0x8f;}
        else return 0;
        if(n>c->len-i||c->bytes[i]<low||c->bytes[i]>high)return 0;
        i++;
        for(size_t j=1;j<n;j++,i++)if(c->bytes[i]<0x80||c->bytes[i]>0xbf)return 0;
    }
    return 1;
}
static void erase(char*s,size_t n){volatile char*p=s;while(n--)*p++=0;}
static int password_read(char*p){
    char line[128]={0};if(!fgets(line,sizeof line,stdin))return 0;
    char*nl=strchr(line,'\n');size_t n=0;int ok=nl!=NULL;
    if(ok){*nl=0;for(char*s=line;*s;s++){if(*s==' '||*s=='\t')continue;if(n>=16||strchr("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",*s)==NULL){ok=0;break;}p[n++]=*s;}}
    erase(line,sizeof line);return ok&&n==16;
}
static int header(struct curl_slist**list,const char*key,const char*value){
    char buf[512];int n=snprintf(buf,sizeof buf,"%s: %s",key,value);
    if(n<0||(size_t)n>=sizeof buf)return 0;
    struct curl_slist*r=curl_slist_append(*list,buf);if(!r)return 0;*list=r;return 1;
}
static int port_ok(const char*s,uintmax_t*p){
    if(!*s||strlen(s)>5||strspn(s,"0123456789")!=strlen(s))return 0;
    char*end;errno=0;uintmax_t v=strtoumax(s,&end,10);
    if(errno||*end||v<1024||v>65535)return 0;
    *p=v;return 1;
}
int main(int argc,char**argv){
    const char *sender=NULL,*receiver=NULL,*subject=NULL,*job=NULL,*bodyfile=NULL,*htmlfile=NULL,*photofile=NULL,*ca=NULL;
    char host[80]="smtps://smtp.gmail.com:465",password[17]={0};
    uintmax_t port;int fixture=0,rc=2,initialized=0;
    struct content body={0},html={0},photo={0};CURL*c=NULL;curl_mime*mime=NULL,*alt=NULL;struct curl_slist*headers=NULL,*rcpt=NULL;
    if((argc>=7&&argc<=9)&&!strcmp(argv[1],"--fixture")){
        if(!port_ok(argv[2],&port))goto done;
        int n=snprintf(host,sizeof host,"smtps://127.0.0.1:%" PRIuMAX,port);if(n<0||(size_t)n>=sizeof host)goto done;
        fixture=1;ca=argv[3];sender="mock@example.invalid";receiver="receiver@example.invalid";subject=argv[4];job=argv[5];bodyfile=argv[6];if(argc>=8&&strcmp(argv[7],"-"))htmlfile=argv[7];if(argc==9)photofile=argv[8];
    }else if((argc>=7&&argc<=9)&&!strcmp(argv[1],"--send")){
        sender=argv[2];receiver=argv[3];subject=argv[4];job=argv[5];bodyfile=argv[6];if(argc>=8&&strcmp(argv[7],"-"))htmlfile=argv[7];if(argc==9)photofile=argv[8];
    }else{fputs("usage: mail-send --send FROM ONE_RECIPIENT SUBJECT JOB_HEX_ID TEXTFILE [HTMLFILE|-] [VERIFIED_JPEG] < app-password\n",stderr);goto done;}
    if(!email_ok(sender)||!email_ok(receiver)||!subject_ok(subject)||strlen(job)<32||strlen(job)>64||strspn(job,"0123456789abcdef")!=strlen(job)||!load(bodyfile,TEXT_CAP,&body)||!text_ok(&body))goto done;
    if(htmlfile&&(!load(htmlfile,TEXT_CAP,&html)||!text_ok(&html)))goto done;
    if(photofile&&(!load(photofile,PHOTO_CAP,&photo)||photo.len<4||photo.bytes[0]!=0xff||photo.bytes[1]!=0xd8||photo.bytes[photo.len-2]!=0xff||photo.bytes[photo.len-1]!=0xd9))goto done;
    if(!password_read(password))goto done;
    rc=3;if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK)goto done;initialized=1;
    c=curl_easy_init();if(!c)goto done;
    mime=curl_mime_init(c);if(!mime)goto done;
    curl_mimepart*part=NULL;curl_mime*text_parent=mime;
    if(htmlfile){
        part=curl_mime_addpart(mime);alt=curl_mime_init(c);
        if(!part||!alt||curl_mime_type(part,"multipart/alternative")!=CURLE_OK||curl_mime_subparts(part,alt)!=CURLE_OK)goto done;
        text_parent=alt;alt=NULL; /* owned by parent after successful subparts call */
    }
    part=curl_mime_addpart(text_parent);
    if(!part||curl_mime_data(part,(const char*)body.bytes,body.len)!=CURLE_OK||
       curl_mime_type(part,"text/plain; charset=utf-8")!=CURLE_OK||curl_mime_encoder(part,"quoted-printable")!=CURLE_OK)goto done;
    if(htmlfile){
        part=curl_mime_addpart(text_parent);
        if(!part||curl_mime_data(part,(const char*)html.bytes,html.len)!=CURLE_OK||
           curl_mime_type(part,"text/html; charset=utf-8")!=CURLE_OK||curl_mime_encoder(part,"quoted-printable")!=CURLE_OK)goto done;
    }
    if(photofile){
        part=curl_mime_addpart(mime);
        if(!part||curl_mime_data(part,(const char*)photo.bytes,photo.len)!=CURLE_OK||
           curl_mime_type(part,"image/jpeg")!=CURLE_OK||curl_mime_filename(part,"delivery-photo.jpg")!=CURLE_OK||
           curl_mime_encoder(part,"base64")!=CURLE_OK)goto done;
    }
    char msgid[128];int midlen=snprintf(msgid,sizeof msgid,"<%s@wandering-sparrow.invalid>",job);
    if(midlen<0||(size_t)midlen>=sizeof msgid||!header(&headers,"From",sender)||!header(&headers,"To",receiver)||!header(&headers,"Subject",subject)||!header(&headers,"Message-ID",msgid))goto done;
    rcpt=curl_slist_append(NULL,receiver);if(!rcpt)goto done;
#define SET(opt,val) do{if(curl_easy_setopt(c,opt,val)!=CURLE_OK)goto done;}while(0)
    SET(CURLOPT_URL,host);SET(CURLOPT_PROTOCOLS_STR,"smtps");SET(CURLOPT_USERNAME,sender);SET(CURLOPT_PASSWORD,password);
    SET(CURLOPT_LOGIN_OPTIONS,"AUTH=PLAIN");SET(CURLOPT_SSL_VERIFYPEER,1L);SET(CURLOPT_SSL_VERIFYHOST,2L);SET(CURLOPT_SSLVERSION,CURL_SSLVERSION_TLSv1_2);
    SET(CURLOPT_FOLLOWLOCATION,0L);SET(CURLOPT_NOPROXY,"*");SET(CURLOPT_NOSIGNAL,1L);
    SET(CURLOPT_CONNECTTIMEOUT,5L);SET(CURLOPT_TIMEOUT,20L);
    if(fixture)SET(CURLOPT_CAINFO,ca);
    SET(CURLOPT_MAIL_FROM,sender);SET(CURLOPT_MAIL_RCPT,rcpt);SET(CURLOPT_HTTPHEADER,headers);SET(CURLOPT_MIMEPOST,mime);
    CURLcode res=curl_easy_perform(c);long status=0;
    if(curl_easy_getinfo(c,CURLINFO_RESPONSE_CODE,&status)!=CURLE_OK)goto done;
    if(res!=CURLE_OK||status!=250){fputs("SMTP acceptance not confirmed; do not blindly retry\n",stderr);rc=4;}
    else{
        /* Accepted upstream, even if reporting failed. Never return a retryable ambiguity code. */
        (void)signal(SIGPIPE,SIG_IGN);
        if(printf("SMTP accepted id=%s (not recipient delivery confirmation)\n",job)<0||fflush(stdout)==EOF||ferror(stdout)){
            fputs("SMTP accepted, local receipt write failed; do not retry\n",stderr);rc=5;
        }else rc=0;
    }
done:
    if(c)curl_easy_cleanup(c);
    curl_mime_free(alt);curl_mime_free(mime);curl_slist_free_all(headers);curl_slist_free_all(rcpt);
    if(initialized)curl_global_cleanup();
    free(body.bytes);free(html.bytes);free(photo.bytes);erase(password,sizeof password);return rc;
}

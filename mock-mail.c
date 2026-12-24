/* Local-only IMAPS/SMTPS fixture probe. No real mailbox or recipient. */
#include <curl/curl.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char user[] = "mock@example.invalid";
static const char message[] = "From: mock@example.invalid\r\nTo: receiver@example.invalid\r\nSubject: Synthetic delivery test\r\n\r\nMock message only.\r\n";
struct buffer { size_t bytes; };
struct upload { size_t offset; };
static size_t receive(char *p, size_t size, size_t count, void *opaque) {
    struct buffer *b = opaque;
    if (size && count > SIZE_MAX / size) return 0;
    size_t n = size * count;
    if (n > 65536U - b->bytes || fwrite(p, 1, n, stdout) != n) return 0;
    b->bytes += n;
    return n;
}
static size_t send_body(char *p, size_t size, size_t count, void *opaque) {
    struct upload *u = opaque;
    if (size && count > SIZE_MAX / size) return CURL_READFUNC_ABORT;
    size_t n = size * count, remaining = sizeof(message)-1-u->offset;
    if (n > remaining) n = remaining;
    memcpy(p, message+u->offset, n); u->offset += n; return n;
}
static void clear(char *s, size_t n) {
    volatile char *p = s; while (n--) *p++ = 0;
}
int main(int argc, char **argv) {
    if (argc != 4 || (strcmp(argv[1], "imap") && strcmp(argv[1], "smtp"))) {
        fputs("usage: mock-mail imap|smtp LOOPBACK_PORT TEST_CA_FILE < mock-password\n", stderr); return 2;
    }
    if (!argv[2][0] || strspn(argv[2], "0123456789") != strlen(argv[2])) return 2;
    errno=0; char *end; unsigned long port=strtoul(argv[2], &end, 10);
    if (errno || *end || port < 1024 || port > 65535) return 2;
    char password[128] = {0}, url[128];
    if (!fgets(password, sizeof password, stdin)) return 2;
    char *nl = strchr(password, '\n');
    if (!nl || nl == password) { clear(password,sizeof password); return 2; }
    *nl=0;
    int smtp=!strcmp(argv[1],"smtp");
    int len=snprintf(url,sizeof url,smtp?"smtps://127.0.0.1:%lu/":"imaps://127.0.0.1:%lu/INBOX/;UID=1",port);
    if (len < 0 || (size_t)len >= sizeof url || curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) { clear(password,sizeof password); return 3; }
    CURL *c=curl_easy_init(); struct curl_slist *recipients=NULL;
    struct buffer b={0}; struct upload u={0}; int rc=3;
    if (!c) goto done;
#define SET(opt,val) do { if (curl_easy_setopt(c,opt,val)!=CURLE_OK) goto done; } while (0)
    SET(CURLOPT_URL,url); SET(CURLOPT_USERNAME,user); SET(CURLOPT_PASSWORD,password);
    SET(CURLOPT_LOGIN_OPTIONS,"AUTH=PLAIN"); SET(CURLOPT_NOPROXY,"*");
    SET(CURLOPT_SSL_VERIFYPEER,1L); SET(CURLOPT_SSL_VERIFYHOST,2L); SET(CURLOPT_CAINFO,argv[3]);
    SET(CURLOPT_CONNECTTIMEOUT,3L); SET(CURLOPT_TIMEOUT,10L); SET(CURLOPT_FOLLOWLOCATION,0L);
    SET(CURLOPT_WRITEFUNCTION,receive); SET(CURLOPT_WRITEDATA,&b);
    if (smtp) {
        recipients=curl_slist_append(NULL,"<receiver@example.invalid>"); if (!recipients) goto done;
        SET(CURLOPT_MAIL_FROM,"<mock@example.invalid>"); SET(CURLOPT_MAIL_RCPT,recipients);
        SET(CURLOPT_READFUNCTION,send_body); SET(CURLOPT_READDATA,&u); SET(CURLOPT_UPLOAD,1L);
        SET(CURLOPT_INFILESIZE_LARGE,(curl_off_t)(sizeof message-1));
    }
    CURLcode result=curl_easy_perform(c); long status=0;
    if (curl_easy_getinfo(c,CURLINFO_RESPONSE_CODE,&status)!=CURLE_OK) goto done;
    if (result!=CURLE_OK || (smtp?status!=250:b.bytes==0)) {
        fprintf(stderr,"mock %s failed: code=%d server=%ld\n",argv[1],(int)result,status); rc=4;
    } else { fprintf(stderr,"mock %s passed\n",argv[1]); rc=0; }
done:
    if (c) curl_easy_cleanup(c);
    curl_slist_free_all(recipients); curl_global_cleanup(); clear(password,sizeof password);
    return rc;
}

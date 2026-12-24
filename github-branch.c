/* Read-only GitHub branch API probe. No credentials, no shell, no writes. */
#include <curl/curl.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <stdint.h>

#define OUTPUT_LIMIT (1024U * 1024U)
struct output { size_t bytes; };
static size_t write_body(char *data, size_t size, size_t count, void *ctx) {
    struct output *out = ctx;
    if (size && count > SIZE_MAX / size) return 0;
    size_t n = size * count;
    if (n > OUTPUT_LIMIT - out->bytes) return 0;
    if (fwrite(data, 1, n, stdout) != n) return 0;
    out->bytes += n;
    return n;
}
static int segment_ok(const char *s) {
    size_t n = strlen(s);
    return n && n <= 100 && strcmp(s, ".") && strcmp(s, "..") &&
        strspn(s, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.") == n;
}
int main(int argc, char **argv) {
    if (argc < 3 || argc > 4 || !segment_ok(argv[1]) || !segment_ok(argv[2]) ||
        (argc == 4 && (!argv[3][0] || strlen(argv[3]) > 255))) {
        fputs("usage: github-branch OWNER REPO [BRANCH\u2014default ops]\n", stderr);
        return 2;
    }
    if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) return 3;
    CURL *c = curl_easy_init();
    char *branch = NULL;
    struct curl_slist *headers = NULL, *next;
    long status = 0;
    int rc = 3;
    char url[1200];
    struct output out = {0};
    if (!c) goto done;
    branch = curl_easy_escape(c, argc == 4 ? argv[3] : "ops", 0);
    if (!branch) goto done;
    int len = snprintf(url, sizeof(url), "https://api.github.com/repos/%s/%s/branches/%s", argv[1], argv[2], branch);
    if (len < 0 || (size_t)len >= sizeof(url)) goto done;
    next = curl_slist_append(headers, "Accept: application/vnd.github+json");
    if (!next) goto done;
    headers = next;
    next = curl_slist_append(headers, "X-GitHub-Api-Version: 2026-03-10");
    if (!next) goto done;
    headers = next;
#define SET(opt, val) do { if (curl_easy_setopt(c, opt, val) != CURLE_OK) goto done; } while (0)
    SET(CURLOPT_URL, url);
    SET(CURLOPT_HTTPHEADER, headers);
    SET(CURLOPT_USERAGENT, "github-branch-probe/0.1");
    SET(CURLOPT_CONNECTTIMEOUT, 10L);
    SET(CURLOPT_TIMEOUT, 20L);
    SET(CURLOPT_FOLLOWLOCATION, 0L);
    SET(CURLOPT_SSL_VERIFYPEER, 1L);
    SET(CURLOPT_SSL_VERIFYHOST, 2L);
    SET(CURLOPT_FAILONERROR, 1L);
    SET(CURLOPT_WRITEFUNCTION, write_body);
    SET(CURLOPT_WRITEDATA, &out);
    CURLcode res = curl_easy_perform(c);
    if (curl_easy_getinfo(c, CURLINFO_RESPONSE_CODE, &status) != CURLE_OK) goto done;
    if (res != CURLE_OK || status != 200) {
        fprintf(stderr, "request failed: HTTP %ld (%s)\n", status, curl_easy_strerror(res));
        rc = 4;
    } else if (out.bytes && fflush(stdout) == 0) {
        fprintf(stderr, "HTTP %ld, %zu response bytes\n", status, out.bytes);
        rc = 0;
    }
done:
    curl_slist_free_all(headers);
    curl_free(branch);
    if (c) curl_easy_cleanup(c);
    curl_global_cleanup();
    return rc;
}

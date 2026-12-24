/* Input must already be sanitized, allowlisted ASCII metadata. Not a redactor. */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_CHARS 4096U
#define MAX_INPUT 1048576U
int main(int argc, char **argv) {
    char *end = NULL;
    if (argc != 2 || !argv[1][0] || strspn(argv[1], "0123456789") != strlen(argv[1])) return 2;
    errno = 0;
    unsigned long limit = strtoul(argv[1], &end, 10);
    if (errno || *end || limit < 64 || limit > MAX_CHARS) {
        fputs("usage: heartbeat-summary MAX_CHARS (64-4096)\n", stderr); return 2;
    }
    char body[MAX_CHARS];
    size_t chars = 0, words = 0, bytes = 0;
    int c, pending_space = 0;
    while ((c = getchar()) != EOF) {
        if (++bytes > MAX_INPUT) { fputs("input too large\n", stderr); return 2; }
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
            if (chars) pending_space = 1;
            continue;
        }
        if (c < 32 || c > 126) { fputs("non-ASCII metadata rejected\n", stderr); return 2; }
        if (!chars || pending_space) ++words;
        if (pending_space) { if (chars < MAX_CHARS) body[chars] = ' '; ++chars; pending_space = 0; }
        if (chars < MAX_CHARS) body[chars] = (char)c;
        ++chars;
    }
    if (ferror(stdin)) return 2;
    char header[64];
    int n = snprintf(header, sizeof header, "chars=%zu words=%zu\n", chars, words);
    if (n < 0 || (size_t)n >= sizeof header) return 2;
    size_t header_len = (size_t)n, budget = (size_t)limit;
    const char *marker = " [truncated]\n";
    size_t marker_len = strlen(marker), kept = chars;
    int truncated = header_len + chars + 1 > budget;
    if (truncated) {
        if (header_len + marker_len > budget) return 2;
        kept = budget - header_len - marker_len;
    }
    if (fwrite(header, 1, header_len, stdout) != header_len ||
        fwrite(body, 1, kept, stdout) != kept ||
        fputs(truncated ? marker : "\n", stdout) == EOF || fflush(stdout) == EOF) return 2;
    return 0;
}

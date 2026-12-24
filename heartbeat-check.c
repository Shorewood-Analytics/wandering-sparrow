/* Check descending integer UTC epoch timestamps, one per line. No database. */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define MAX_ROWS 4096U
struct gap { uintmax_t older, newer; };

static int number(const char *p, uintmax_t *out) {
    if (!*p || strspn(p, "0123456789") != strlen(p)) return 0;
    char *end;
    errno = 0;
    *out = strtoumax(p, &end, 10);
    return !errno && !*end;
}

int main(int argc, char **argv) {
    uintmax_t maxgap, lookback, now;
    if (argc < 3 || argc > 4 || !number(argv[1], &maxgap) ||
        !number(argv[2], &lookback) || maxgap == 0 || lookback < maxgap) {
        fputs("usage: heartbeat-check MAX_GAP_S LOOKBACK_S [NOW_EPOCH]\n", stderr);
        return 2;
    }
    if (argc == 4) {
        if (!number(argv[3], &now)) return 2;
    } else {
        time_t t = time(NULL);
        if (t < 0) return 2;
        now = (uintmax_t)t;
    }
    if (now < lookback) { fputs("invalid time window\n", stderr); return 2; }
    uintmax_t floor = now - lookback, prev = now, seen = now, count = 0;
    size_t rows = 0, gaps = 0;
    /* Delay all status output until the entire bounded input is validated.
     * One extra gap is possible at the left edge of the window. */
    struct gap *missing = calloc(MAX_ROWS + 1U, sizeof *missing);
    if (!missing) return 2;
    char buf[64];
    size_t used = 0;
    int ch, rc = 2;
    while ((ch = fgetc(stdin)) != EOF) {
        if (ch != '\n') {
            if (used >= sizeof buf - 1 || ch < '0' || ch > '9') {
                fputs("invalid or overlong heartbeat time\n", stderr); goto done;
            }
            buf[used++] = (char)ch;
            continue;
        }
        buf[used] = 0;
        uintmax_t ts;
        if (rows >= MAX_ROWS || !number(buf, &ts) || ts > seen || (rows && ts == seen)) {
            fputs("invalid, excessive or non-descending heartbeat time\n", stderr); goto done;
        }
        ++rows;
        seen = ts;
        used = 0;
        /* Older rows do not enter the check but must still validate. */
        if (ts < floor) continue;
        if (prev - ts > maxgap) missing[gaps++] = (struct gap){ts, prev};
        prev = ts;
        ++count;
    }
    if (used || ferror(stdin)) { fputs("unterminated input or read error\n", stderr); goto done; }
    if (count == 0 || prev - floor > maxgap) missing[gaps++] = (struct gap){floor, prev};
    for (size_t i = 0; i < gaps; ++i) {
        if (printf("GAP older=%" PRIuMAX " newer=%" PRIuMAX " seconds=%" PRIuMAX "\n",
                   missing[i].older, missing[i].newer, missing[i].newer - missing[i].older) < 0) goto done;
    }
    if (printf("%s heartbeats=%" PRIuMAX " gaps=%zu\n", gaps ? "FAIL" : "OK", count, gaps) < 0 ||
        fflush(stdout)==EOF || ferror(stdout)) goto done;
    rc = gaps ? 1 : 0;
done:
    free(missing);
    return rc;
}

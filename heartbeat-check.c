/* Check descending integer UTC epoch timestamps, one per line. No database. */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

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
    uintmax_t floor = now - lookback, prev = now, count = 0, gaps = 0;
    char buf[64];
    while (fgets(buf, sizeof buf, stdin)) {
        char *nl = strchr(buf, '\n');
        if (!nl) { fputs("unterminated or overlong timestamp\n", stderr); return 2; }
        *nl = 0;
        uintmax_t ts;
        if (!number(buf, &ts) || ts > prev || (count && ts == prev)) {
            fputs("invalid or non-descending heartbeat time\n", stderr); return 2;
        }
        /* A supplied pre-window heartbeat is not needed to check the window. */
        if (ts < floor) break;
        if (prev - ts > maxgap) {
            printf("GAP older=%" PRIuMAX " newer=%" PRIuMAX " seconds=%" PRIuMAX "\n", ts, prev, prev-ts);
            ++gaps;
        }
        prev = ts;
        ++count;
    }
    if (ferror(stdin)) { fputs("read error\n", stderr); return 2; }
    if (count == 0 || prev - floor > maxgap) {
        printf("GAP older=%" PRIuMAX " newer=%" PRIuMAX " seconds=%" PRIuMAX "\n", floor, prev, prev-floor);
        ++gaps;
    }
    printf("%s heartbeats=%" PRIuMAX " gaps=%" PRIuMAX "\n",
           gaps ? "FAIL" : "OK", count, gaps);
    if (fflush(stdout)==EOF || ferror(stdout)) return 2;
    return gaps ? 1 : 0;
}

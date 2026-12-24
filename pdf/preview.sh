#!/bin/sh
# Bounded read-only text preview using existing compiled Poppler tools (Debian/Linux).
set -eu
usage(){ echo 'usage: preview.sh PDF [PAGE_LIMIT 1–20] [BYTE_LIMIT 1024–262144]' >&2; exit 2; }
[ "$#" -ge 1 ] && [ "$#" -le 3 ] || usage
pages=${2:-3}; bytes=${3:-65536}
case "$pages" in ''|0*|*[!0-9]*) usage;; esac
case "$bytes" in ''|0*|*[!0-9]*) usage;; esac
[ "${#pages}" -le 2 ] && [ "$pages" -ge 1 ] && [ "$pages" -le 20 ] || usage
[ "${#bytes}" -le 6 ] && [ "$bytes" -ge 1024 ] && [ "$bytes" -le 262144 ] || usage
for tool in pdfinfo pdftotext timeout realpath stat; do command -v "$tool" >/dev/null || { echo "PDF dependency missing: $tool" >&2; exit 2; }; done
file=$(realpath -e -- "$1") || exit 2
[ -f "$file" ] && [ -r "$file" ] || { echo 'Expected readable regular file' >&2; exit 2; }
# Explicit upper bound for a small Pi; larger sources require another workflow.
[ "$(stat -c %s -- "$file")" -le 536870912 ] || { echo 'PDF exceeds 512 MiB preview limit' >&2; exit 2; }
umask 077
base="${TMPDIR:-/tmp}"
if [ -d /dev/shm ] && [ -w /dev/shm ]; then base=/dev/shm; fi
tmp=$(mktemp -d "$base/wsp-pdf.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 2' HUP INT TERM
bounded(){ (ulimit -v 393216; ulimit -f 1024; LC_ALL=C timeout -k 2s 15s "$@"); }
if ! bounded pdfinfo "$file" > "$tmp/info" 2>/dev/null; then
  echo 'PDF metadata unavailable or resource limit reached' >&2; exit 2
fi
total=$(awk '/^Pages:[ \t]+[0-9]+[ \t]*$/ { if (++n>1) exit 2; print $2 } END { if(n!=1) exit 2 }' "$tmp/info") || exit 2
case "$total" in ''|*[!0-9]*) exit 2;; esac
[ "${#total}" -le 7 ] && [ "$total" -ge 1 ] || exit 2
if grep -Eq '^Encrypted:[[:space:]]+yes' "$tmp/info"; then echo 'Encrypted PDF not previewed' >&2; exit 2; fi
if [ "$pages" -gt "$total" ]; then pages=$total; fi
if ! (ulimit -v 393216; ulimit -f $(((bytes+511)/512)); LC_ALL=C timeout -k 2s 20s pdftotext -f 1 -l "$pages" -layout -enc UTF-8 -nopgbrk "$file" "$tmp/text") 2>/dev/null; then
  echo 'PDF extraction failed or hit resource cap (no partial output)' >&2; exit 2
fi
[ "$(wc -c < "$tmp/text")" -le "$bytes" ] || { echo 'Text preview too large (no partial output)' >&2; exit 2; }
if ! LC_ALL=C grep -q '[^[:space:]]' "$tmp/text"; then
  echo "No extractable text in first $pages of $total pages; OCR candidate, not proof entire file is scanned" >&2; exit 1
fi
# Do not pass terminal control bytes from PDF text to downstream readers.
LC_ALL=C tr -d '\000-\010\013-\037\177' < "$tmp/text" > "$tmp/safe"
cmp -s "$tmp/text" "$tmp/safe" || { echo 'Unsafe control bytes in PDF text' >&2; exit 2; }
printf 'PDF preview: %s of %s pages\n' "$pages" "$total" >&2
cat "$tmp/text"

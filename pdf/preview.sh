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
for tool in pdfinfo pdftotext timeout realpath stat iconv; do command -v "$tool" >/dev/null || { echo "PDF dependency missing: $tool" >&2; exit 2; }; done
# Preserve canonical trailing LF via sentinel; refuse CR/LF paths explicitly.
nl='
'
cr=$(printf '\r')
case "$1" in *"$nl"*|*"$cr"*) echo 'Unsupported newline in PDF pathname' >&2; exit 2;; esac
file=$(realpath -e -- "$1" && printf '.') || exit 2
file=${file%.}
file=${file%"$nl"}
case "$file" in *"$nl"*|*"$cr"*) echo 'Unsupported newline in canonical PDF pathname' >&2; exit 2;; esac
[ -f "$file" ] && [ -r "$file" ] || { echo 'Expected readable regular file' >&2; exit 2; }
# Linux: pin the open source across both Poppler reads. Reject observed in-place changes.
exec 3< "$file"
source=/proc/self/fd/3
[ -f "$source" ] && [ -r "$source" ] || { echo 'Expected readable regular source' >&2; exit 2; }
snapshot(){ LC_ALL=C stat -L -c '%d:%i:%s:%y:%z' -- "$source"; }
before=$(snapshot) || exit 2
[ "$(stat -L -c %s -- "$source")" -le 536870912 ] || { echo 'PDF exceeds 512 MiB preview limit' >&2; exit 2; }
umask 077
base="${TMPDIR:-/tmp}"
if [ -d /dev/shm ] && [ -w /dev/shm ]; then base=/dev/shm; fi
tmp=$(mktemp -d "$base/wsp-pdf.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
trap 'exit 2' HUP INT TERM
bounded(){ (ulimit -v 393216; ulimit -f 1024; LC_ALL=C timeout -k 2s 15s "$@"); }
if ! bounded pdfinfo "$source" > "$tmp/info" 2>/dev/null; then
  echo 'PDF metadata unavailable or resource limit reached' >&2; exit 2
fi
total=$(awk '/^Pages:[ \t]+[0-9]+[ \t]*$/ { if (++n>1) exit 2; print $2 } END { if(n!=1) exit 2 }' "$tmp/info") || exit 2
case "$total" in ''|*[!0-9]*) exit 2;; esac
[ "${#total}" -le 7 ] && [ "$total" -ge 1 ] || exit 2
if grep -Eq '^Encrypted:[[:space:]]+yes' "$tmp/info"; then echo 'Encrypted PDF not previewed' >&2; exit 2; fi
if [ "$pages" -gt "$total" ]; then pages=$total; fi
if ! (ulimit -v 393216; ulimit -f $(((bytes+511)/512)); LC_ALL=C timeout -k 2s 20s pdftotext -f 1 -l "$pages" -layout -enc UTF-8 -nopgbrk "$source" "$tmp/text") 2>/dev/null; then
  echo 'PDF extraction failed or hit resource cap (no partial output)' >&2; exit 2
fi
[ "$(snapshot)" = "$before" ] || { echo 'PDF source changed during preview' >&2; exit 2; }
[ "$(wc -c < "$tmp/text")" -le "$bytes" ] || { echo 'Text preview too large (no partial output)' >&2; exit 2; }
if ! LC_ALL=C grep -q '[^[:space:]]' "$tmp/text"; then
  echo "No extractable text in first $pages of $total pages; OCR candidate, not proof entire file is scanned" >&2; exit 1
fi
# Do not pass terminal control bytes from PDF text to downstream readers.
LC_ALL=C tr -d '\000-\010\013-\037\177' < "$tmp/text" > "$tmp/safe"
cmp -s "$tmp/text" "$tmp/safe" || { echo 'Unsafe control bytes in PDF text' >&2; exit 2; }
iconv -f UTF-8 -t UTF-8 "$tmp/text" >/dev/null 2>&1 || { echo 'Invalid UTF-8 in PDF text' >&2; exit 2; }
# Strict UTF-8 followed by byte-pattern checks: C1, bidi embeddings/overrides,
# isolates, direction marks, Arabic Letter Mark. Fail closed, never strip.
controls=$(printf '\302[\200-\237]|\342\200[\216\217\252-\256]|\342\201[\246-\251]|\330\234')
if LC_ALL=C grep -aEq "$controls" "$tmp/text"; then
  echo 'Unsafe Unicode controls in PDF text' >&2; exit 2
fi
printf 'PDF preview: %s of %s pages\n' "$pages" "$total" >&2
cat "$tmp/text"

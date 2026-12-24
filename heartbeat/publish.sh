#!/bin/sh
# One bounded private heartbeat via GitHub Contents API. No raw logs, no local DB.
set +x
set -eu
usage(){ echo 'usage: publish.sh OWNER REPO BRANCH 5|10 TOKEN_FILE OK|DEGRADED|FAIL OK_COUNT FAILED_COUNT' >&2; exit 2; }
[ "$#" -eq 8 ] || usage
owner=$1 repo=$2 branch=$3 cadence=$4 key=$5 state=$6 good=$7 bad=$8
for s in "$owner" "$repo" "$branch"; do
  case "$s" in ''|.|..|*[!A-Za-z0-9_.-]*) usage;; esac
  [ "${#s}" -le 100 ] || usage
done
case "$cadence" in 5|10) ;; *) usage;; esac
case "$state" in OK|DEGRADED|FAIL) ;; *) usage;; esac
for v in "$good" "$bad"; do case "$v" in ''|*[!0-9]*) usage;; esac; [ "${#v}" -le 6 ] || usage; done
# Linux target. A token never appears in argv, response output or a log.
[ -f "$key" ] && [ ! -L "$key" ] && [ "$(stat -c %u -- "$key")" = "$(id -u)" ] || { echo 'Unsafe token file' >&2; exit 2; }
case "$(stat -c %a -- "$key")" in 400|600) ;; *) echo 'Token file must be 0400 or 0600' >&2; exit 2;; esac
[ "$(wc -c < "$key")" -le 256 ] || exit 2
token=$(cat -- "$key"); case "$token" in github_pat_*) ;; *) echo 'Fine-grained GitHub token required' >&2; exit 2;; esac
case "$token" in *[!A-Za-z0-9_]*) exit 2;; esac
[ "${#token}" -ge 20 ] || exit 2
umask 077
base="${TMPDIR:-/tmp}"
if [ -d /dev/shm ] && [ -w /dev/shm ]; then base=/dev/shm; fi
tmp=$(mktemp -d "$base/wsp-heartbeat.XXXXXX")
trap 'unset token; rm -rf -- "$tmp"' EXIT
trap 'exit 2' HUP INT TERM
api="https://api.github.com/repos/$owner/$repo"
request(){
  # Disable ~/.curlrc; never follow redirects, even to another GitHub host.
  printf 'header = "Authorization: Bearer %s"\n' "$token" |
    curl -q --config - -sS --proto '=https' --connect-timeout 5 --max-time 15 --max-filesize 1048576 \
      --noproxy '*' --header 'Accept: application/vnd.github+json' --header 'X-GitHub-Api-Version: 2026-03-10' \
      --header 'User-Agent: wandering-sparrow-heartbeat/1' -o "$tmp/response" -w '%{http_code}' "$@"
}
http=$(request "$api") || { echo 'Repository verification failed' >&2; exit 3; }
[ "$http" = 200 ] || { echo 'Repository verification failed' >&2; exit 3; }
jq -se --arg name "$owner/$repo" 'length==1 and (.[0].private==true and (.[0].full_name|ascii_downcase)==($name|ascii_downcase))' "$tmp/response" >/dev/null ||
 { echo 'Refusing nonprivate or mismatched repository' >&2; exit 3; }
http=$(request "$api/branches/$branch") || exit 3
[ "$http" = 200 ] && jq -se --arg branch "$branch" 'length==1 and .[0].name==$branch' "$tmp/response" >/dev/null || { echo 'Branch unavailable' >&2; exit 3; }
now=$(date +%s); case "$now" in ''|*[!0-9]*) exit 3;; esac
# UTC slot makes repeating the same job idempotent. Job counts are bounded allowlisted data.
slot=$((now / (cadence*60) * cadence*60))
jq -cn --argjson slot "$slot" --arg state "$state" --arg good "$good" --arg bad "$bad" \
 '{slot:$slot,status:$state,ok:($good|tonumber),failed:($bad|tonumber)}' > "$tmp/body"
sha=''
http=$(request "$api/contents/heartbeat.json?ref=$branch") || exit 3
case "$http" in
  200)
    sha=$(jq -ser 'select(length==1)|.[0].sha|select(type=="string" and test("^[0-9a-f]{40}$"))' "$tmp/response") || exit 3
    jq -ser 'select(length==1 and .[0].encoding=="base64")|.[0].content|select(type=="string" and length<=16384)' "$tmp/response" | base64 -d > "$tmp/previous" || exit 3
    prev=$(jq -ser 'select(length==1)|.[0]|select(type=="object" and (keys==["failed","ok","slot","status"]) and (.status|IN("OK","DEGRADED","FAIL")) and all(.ok,.failed;type=="number" and floor==. and .>=0 and .<=999999))|.slot|select(type=="number" and floor==. and .>=0 and .<=253402300799 and .%300==0)' "$tmp/previous") || exit 3
    if [ "$prev" -gt "$slot" ]; then echo 'Stale heartbeat refused' >&2; exit 3; fi
    if [ "$prev" -eq "$slot" ]; then
      if cmp -s "$tmp/previous" "$tmp/body"; then echo "OK heartbeat already published for slot $slot"; exit 0; fi
      echo 'Conflicting same-slot heartbeat refused' >&2; exit 3
    fi
    ;;
  404) ;;
  *) echo 'Current heartbeat unreadable' >&2; exit 3;;
esac
base64 -w0 "$tmp/body" > "$tmp/encoded"
jq -cn --arg branch "$branch" --arg sha "$sha" --rawfile content "$tmp/encoded" --argjson slot "$slot" \
  '{branch:$branch,message:("heartbeat "+($slot|tostring)),content:$content} + (if $sha=="" then {} else {sha:$sha} end)' > "$tmp/request"
http=$(request --request PUT --header 'Content-Type: application/json' --data-binary "@$tmp/request" "$api/contents/heartbeat.json") ||
  { echo 'Heartbeat commit uncertain; reconcile on next run, no blind retry' >&2; exit 4; }
case "$http" in 200|201) ;; *) echo "Heartbeat not confirmed (HTTP $http)" >&2; exit 4;; esac
commit=$(jq -ser 'select(length==1)|.[0].commit.sha|select(type=="string" and test("^[0-9a-f]{40}$"))' "$tmp/response") ||
  { echo 'Heartbeat commit uncertain: missing receipt' >&2; exit 4; }
printf 'OK heartbeat slot=%s commit=%s\n' "$slot" "$commit"

#!/bin/sh
set -eu
check_bad() {
    rc=0
    ./github-branch "$@" >/dev/null 2>&1 || rc=$?
    [ "$rc" -eq 2 ]
}
check_bad
check_bad '../bad' repo
check_bad owner 'bad/repo'
check_bad owner repo ''
echo 'PASS github-branch rejects invalid arguments offline'

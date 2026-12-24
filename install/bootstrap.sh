#!/bin/sh
# Native Debian package provisioning is explicit; no automatic root actions otherwise.
set -eu
cd -- "$(dirname -- "$0")/.."
case "${1:-}" in
 ""|--with-deps) ;;
 *) echo "usage: sh install/bootstrap.sh [--with-deps]" >&2; exit 2;;
esac
[ "$#" -le 1 ] || exit 2
if [ "${1:-}" = --with-deps ]; then
    command -v apt-get >/dev/null || { echo 'Not a Debian apt environment' >&2; exit 2; }
    # No distro upgrade, no repositories beyond those already configured.
    if [ "$(id -u)" -eq 0 ]; then
        echo 'Run as your normal user, not root. Installer invokes sudo only for dependencies.' >&2; exit 2
    fi
    sudo apt-get update
    sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends build-essential pkg-config libcurl4-openssl-dev curl jq python3 openssl ca-certificates tzdata
fi
make install PREFIX="${PREFIX:-$HOME/.local}" CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"

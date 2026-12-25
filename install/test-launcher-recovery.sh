#!/bin/sh
# Run after building. All publication faults are confined to temporary prefixes.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
use_prefix(){
    prefix="$tmp/$1"
    root="$prefix/libexec/wandering-sparrow"
    wsp="$prefix/bin/wsp"
    export WSP_TEST_DEST="$wsp" WSP_TEST_CURRENT="$root/current"
}
config="$tmp/private config"
rules="$config/wandering-sparrow/rules.json"
mkdir -p "$config/wandering-sparrow" "$tmp/fault" "$tmp/tools"
printf '%s\n' '{"healthcare":["@example.invalid"],"priority":[]}' > "$rules"
cp "$rules" "$tmp/original"
for util in mv ln cmp readlink mkdir rm cat install mktemp; do
    ln -s "$(command -v "$util")" "$tmp/tools/$util"
done

# Inject failures on either side of the launcher rename or immediately
# after a successful pointer rename. No production fault switches.
export WSP_TEST_MV="$tmp/tools/mv"
cat > "$tmp/fault/mv" <<'EOF'
#!/bin/sh
set -eu
for dest do :; done
if [ "$dest" = "$WSP_TEST_CURRENT" ] && [ "$WSP_TEST_FAULT" = pointer ]; then
    "$WSP_TEST_MV" "$@"
    exit 9
fi
if [ "$dest" = "$WSP_TEST_DEST" ] && [ -L "$WSP_TEST_CURRENT" ]; then
    case "$WSP_TEST_FAULT" in
        before) exit 9 ;;
        conflict) printf 'unrelated\n' > "$dest" ;;
        after) "$WSP_TEST_MV" "$@"; exit 9 ;;
    esac
fi
exec "$WSP_TEST_MV" "$@"
EOF
chmod +x "$tmp/fault/mv"
repair(){
    PATH="$tmp/tools" /bin/sh install/install.sh --repair-launcher "$prefix"
}
unchanged(){
    [ "$(readlink "$root/current")" = "$selected" ]
    [ -f "$root/current/.wsp-release-v1" ]
    [ ! -e "$root/current/previous-release" ]
    [ "$(find "$root/releases" -mindepth 1 -maxdepth 1 | wc -l)" -eq 1 ]
    [ ! -e "$root/install.lock" ]
    [ -z "$(find "$prefix/bin" -name '.wsp.*')" ]
    cmp "$rules" "$tmp/original"
}
missing(){
    [ ! -e "$wsp" ]
    [ ! -L "$wsp" ]
}
working(){
    [ -f "$wsp" ]
    [ ! -L "$wsp" ]
    [ -x "$wsp" ]
    cmp "$root/current/launcher" "$wsp"
    output=$(printf '2800\n2200\n1600\n1000\n' | "$wsp" heartbeat-check 720 1800 2800)
    [ "$output" = 'OK heartbeats=4 gaps=0' ]
}
expect_failure(){
    expected=$1; shift
    rc=0
    "$@" > "$tmp/out" 2> "$tmp/err" || rc=$?
    [ "$rc" -eq "$expected" ]
    [ ! -s "$tmp/out" ]
}
refuses(){ expect_failure 2 "$@"; }
fail_install(){
    expect_failure 9 env WSP_TEST_FAULT="$1" PATH="$tmp/fault:$PATH" sh install/install.sh "$prefix" "$config"
    selected=$(readlink "$root/current")
    unchanged
}

use_prefix 'first install'
refuses repair
[ ! -e "$prefix" ]
fail_install before
grep -q -- '--repair-launcher' "$tmp/err"
missing
echo 'PASS failed first launcher publication retains exactly one selected release and cleans up'

sh install/install.sh "$prefix" "$config" >/dev/null
unchanged
working
echo 'PASS install retry restores working launcher without rotating releases or rewriting rules'

rm "$wsp"
mkdir "$root/install.lock"
refuses repair
missing
rmdir "$root/install.lock"
mv "$root/current/.wsp-release-v1" "$tmp/marker"
refuses repair
missing
mv "$tmp/marker" "$root/current/.wsp-release-v1"
chmod -x "$root/current/dispatch"
refuses repair
missing
chmod +x "$root/current/dispatch"
mv "$root/current/launcher" "$tmp/loader"
ln -s "$tmp/loader" "$root/current/launcher"
refuses repair
rm "$root/current/launcher"
printf 'wrong\n' > "$root/current/launcher"
chmod +x "$root/current/launcher"
refuses repair
refuses sh install/install.sh "$prefix" "$config"
mv -f "$tmp/loader" "$root/current/launcher"
unchanged
missing
echo 'PASS repair refuses held lock, missing marker, unusable dispatch and untrusted release launchers'

ln -s "$tmp/missing" "$wsp"
refuses repair
[ "$(readlink "$wsp")" = "$tmp/missing" ]
rm "$wsp"
expect_failure 1 env WSP_TEST_FAULT=conflict PATH="$tmp/fault:$PATH" sh install/install.sh --repair-launcher "$prefix"
grep -qx unrelated "$wsp"
refuses repair
grep -qx unrelated "$wsp"
rm "$wsp"
unchanged
echo 'PASS repair never replaces dangling links or conflicting files, including at publication'

repair >/dev/null
unchanged
working
ln "$wsp" "$tmp/hardlink"
repair >/dev/null
[ "$wsp" -ef "$tmp/hardlink" ]
unchanged
echo 'PASS filesystem-only repair works and repeated repair leaves the launcher intact'

use_prefix 'pointer receipt'
fail_install pointer
missing
repair >/dev/null
unchanged
working
echo 'PASS repair after lost pointer receipt retains the committed release'

use_prefix 'launcher receipt'
fail_install after
working
repair >/dev/null
unchanged
working
echo 'PASS retry after lost launcher receipt keeps the working release'

sh install/install.sh "$prefix" "$config" >/dev/null
[ "$(cat "$root/current/previous-release")" = "$selected" ]
sh install/install.sh --rollback "$prefix" "$selected" >/dev/null
[ "$(readlink "$root/current")" = "$selected" ]
cmp "$rules" "$tmp/original"
working
echo 'PASS upgrade and pinned rollback work after launcher recovery'

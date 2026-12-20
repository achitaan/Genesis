#!/bin/sh
# Run runtime checks in isolation, preserving the release runtime and compiler.
set -eu
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
make -C "$dir" all
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/v15"
ln -s "$dir/../applications" "$tmp/applications"
cp "$dir/genesis" "$dir/test.py" "$dir/apps.py" "$tmp/v15/"
cat >"$tmp/cc" <<'DRIVER'
#!/bin/sh
exec /usr/bin/cc -no-pie -fsanitize=address,undefined "$@"
DRIVER
chmod +x "$tmp/cc"
g++ -std=c++20 -O1 -g -fPIC -ffunction-sections -fdata-sections \
    -fsanitize=address,undefined -fno-omit-frame-pointer -c "$dir/runtime.cpp" -o "$tmp/v15/runtime.o"
export GENESIS_DYNAMIC_LIBC=1
export PATH="$tmp:$PATH"
export UBSAN_OPTIONS=halt_on_error=1
python3 -B "$tmp/v15/test.py"
python3 -B "$tmp/v15/apps.py"

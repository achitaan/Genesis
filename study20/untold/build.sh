#!/bin/sh
# Build every program: build.sh COMPILER_FOLDER OUT [options of build]. Prints the refusals; OUT gets WHO.TASK for compare.py.
here=$(cd "$(dirname "$0")" && pwd); compiler=$1; out=$2; shift 2; mkdir -p "$out"
for p in "$here"/plain/*/*.py "$here"/plain/*/*/main.py; do
  name=${p#"$here"/plain/}; name=${name%/main.py}; name=$(echo "${name%.py}" | tr / .)
  python3 "$compiler/genesis.py" build --no-check --no-fallback "$@" "$p" -o "$out/$name" 2>&1 | head -3
done

#!/usr/bin/env bash
# Build the encrypted game-data parts consumed by .github/workflows/tvos.yml.
# Usage: encrypt-game-data.sh STAGING_DIR OUT_DIR KEY_FILE
# STAGING_DIR contains DATA/ (the extracted disc), game/ (translation inputs),
# MAP.txt and assets/ (runtime assets). Passing STAGING_DIR/DATA also works.
# Keep all three paths outside git. Reuse the key matching MKW_DATA_KEY on refresh.
set -euo pipefail
umask 077

fail() { printf 'encrypt-game-data.sh: error: %s\n' "$*" >&2; exit 1; }
(( $# == 3 )) || fail 'usage: encrypt-game-data.sh STAGING_DIR OUT_DIR KEY_FILE'
stage=$(cd "$1" && pwd -P) || fail "staging directory missing: $1"
if [[ ${stage##*/} == DATA ]]; then stage=$(dirname "$stage"); fi
out_dir=$2
key_file=$3
for tool in tar openssl split; do command -v "$tool" >/dev/null || fail "required tool not found: $tool"; done
for dir in DATA DATA/files DATA/sys game assets; do
    [[ -d "$stage/$dir" && ! -L "$stage/$dir" ]] || fail "expected a directory at $stage/$dir"
done
for file in DATA/sys/boot.bin DATA/sys/fst.bin DATA/sys/main.dol game/main_patched.dol game/nsmbw_linked.rel MAP.txt; do
    [[ -f "$stage/$file" && -s "$stage/$file" && ! -L "$stage/$file" ]] || fail "missing or empty input: $stage/$file"
done

mkdir -p "$out_dir" "$(dirname "$key_file")"
for path in "$(cd "$out_dir" && pwd -P)" "$(cd "$(dirname "$key_file")" && pwd -P)"; do
    case "$path/" in
        "$stage/DATA/"*|"$stage/game/"*|"$stage/assets/"*) fail 'keep the output and key outside the archived directories' ;;
    esac
done
if [[ ! -e "$key_file" ]]; then
    openssl rand -hex 32 > "$key_file"
    printf 'Created a new key. Check that it matches MKW_DATA_KEY before publishing.\n'
fi
[[ $(head -n 1 "$key_file") =~ ^[0-9a-f]{64}$ ]] || fail 'expected a 64-character hex key with LF line endings'

# Keep the last complete set until the entire tar -> encryption -> split pipeline succeeds.
work=$(mktemp -d "$out_dir/.packing.XXXXXX")
trap 'rm -rf "$work"' EXIT
prefix=nsmbw-data.tar.enc.part-
tar -C "$stage" -cf - DATA game MAP.txt assets \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 -salt -pass "file:$key_file" \
    | split -b 1900m - "$work/$prefix"
rm -f "$out_dir/$prefix"*
mv "$work/$prefix"* "$out_dir/"
printf 'Encrypted parts for the game-data release:\n'
ls -l "$out_dir/$prefix"*

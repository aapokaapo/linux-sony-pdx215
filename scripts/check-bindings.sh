#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Validate the actual compiled DTB against the upstream and local schemas.
set -euo pipefail
cd "$(dirname "$0")/.."
scripts=${LINUX_SRC:-linux-next}
bindings=Documentation/devicetree/bindings
stage=$(mktemp -d out/bindings.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
cp -a "$scripts/$bindings" "$stage/tree"
cp bindings/sony,*.yaml "$stage/tree/display/panel/"
cp bindings/cirrus,*.yaml "$stage/tree/input/"
# scripts/build-kernel.sh restores the source tree after compilation.
check_binding() {
    local target=$1 patch=$2
    git apply -p4 --directory="$stage/tree" --include="$stage/tree/$target" "$patch"
    dt-doc-validate "$stage/tree/$target"
}
check_binding media/qcom,sm8250-venus.yaml patches/media/venus.patch
check_binding usb/gpio-sbu-mux.yaml patches/usb/sbu.patch
grep -q '^  non-pixel:' "$stage/tree/media/qcom,sm8250-venus.yaml"
grep -q 'sony,sagami-sbu-mux' "$stage/tree/usb/gpio-sbu-mux.yaml"
dt-mk-schema -j "$stage/tree" > "$stage/schema.json"
dt-validate -s "$stage/schema.json" out/standalone/pdx215.dtb >"$stage/check.log" 2>&1
cat "$stage/check.log"
test ! -s "$stage/check.log"

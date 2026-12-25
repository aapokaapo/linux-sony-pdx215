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
check_binding mfd/qcom,pm8008.yaml patches/power/pm8008-binding.patch
check_binding i2c/qcom,i2c-cci.yaml patches/media/cci.patch
check_binding media/qcom,sm8250-venus.yaml patches/media/venus.patch
check_binding usb/gpio-sbu-mux.yaml patches/usb/sbu.patch
check_binding watchdog/qcom-wdt.yaml patches/power/watchdog.patch
grep -q '^  non-pixel:' "$stage/tree/media/qcom,sm8250-venus.yaml"
grep -q 'sony,sagami-sbu-mux' "$stage/tree/usb/gpio-sbu-mux.yaml"
grep -q 'qcom,apss-wdt-sm8350' "$stage/tree/watchdog/qcom-wdt.yaml"
dtb=out/standalone/pdx215.dtb
wdt=/soc@0/watchdog@17c10000
[[ $(fdtget -ts "$dtb" "$wdt" status) == disabled ]]
[[ $(fdtget -ts "$dtb" "$wdt" compatible) == 'qcom,apss-wdt-sm8350 qcom,kpss-wdt' ]]
[[ $(fdtget -tx "$dtb" "$wdt" reg) == '0 17c10000 0 1000' ]]
[[ $(fdtget -tx "$dtb" "$wdt" interrupts) == '0 0 4' ]]
[[ $(fdtget -tx "$dtb" "$wdt" clocks) == "$(fdtget -tx "$dtb" /clocks/sleep-clk phandle)" ]]
dt-mk-schema -j "$stage/tree" > "$stage/schema.json"
dt-validate -s "$stage/schema.json" "$dtb" >"$stage/check.log" 2>&1
cat "$stage/check.log"
test ! -s "$stage/check.log"

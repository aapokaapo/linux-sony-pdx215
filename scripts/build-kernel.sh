#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Standalone ARM64 build. No initramfs, firmware, Fedora, or boot partition.
set -euo pipefail
umask 077
export LC_ALL=C
here=$(cd "$(dirname "$0")" && pwd -P)
root=$(dirname "$here")
src=$(realpath -m "${LINUX_SRC:-$root/linux-next}")
config=$(realpath -m "${PDX_CONFIG:-$root/configs/pdx215.config}")
cd "$root"
die() { echo "kernel: $*" >&2; exit 1; }
case "${1:-}" in
    --help) echo 'Usage: scripts/build-kernel.sh [--check|--configure|--modules|--distro]    Environment: LINUX_SRC JOBS PDX_CONFIG'; exit 0 ;;
    --check|--configure|--modules|--distro|'') ;;
    *) die 'unknown build option (try --help)' ;;
esac
(( $# <= 1 )) || die 'too many arguments'
pin=$(cat kernel.version)
[[ $pin =~ ^[0-9a-f]{40}$ ]] || die 'invalid kernel.version'
cmp -s "$config" configs/pdx215.config || die 'PDX_CONFIG does not match the reviewed PDX215 configuration'
if [[ ! -e $src && -z ${LINUX_SRC:-} ]]; then
    "$here/fetch-kernel.sh" linux
fi
[[ -f $src/Makefile && -d $src/arch/arm64 ]] || die 'run scripts/fetch-kernel.sh or set LINUX_SRC'
[[ $(git -C "$src" rev-parse HEAD) == "$pin" ]] || die "expected linux-next at $pin"
[[ -z $(git -C "$src" status --porcelain) ]] || die 'linux-next checkout must be clean'
# Kconfig otherwise accepts a later assignment over an earlier one.
awk '
    /^CONFIG_[A-Za-z0-9_]+=/ || /^# CONFIG_[A-Za-z0-9_]+ is not set$/ {
        key=$0
        sub(/^# /, "", key)
        sub(/[= ].*$/, "", key)
        if (key in first) {
            print "Duplicate " key " at lines " first[key] " and " NR > "/dev/stderr"
            exit 1
        }
        first[key]=NR
    }
' configs/pdx215.config
"$here/apply-patches.sh" --check "$src"
[[ ${1:-} != --check ]] || exit 0
if [[ ${1:-} == --modules || ${1:-} == --distro ]]; then
    "$here/fetch-kernel.sh" modules
fi
jobs=${JOBS:-$(nproc)}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || die 'JOBS must be a positive integer'
out=$root/out/standalone
tree=$out/src
obj=$out/build
mkdir -p "$obj"
exec 9>"$out/lock"
flock -n 9 || die 'another standalone build is running'
if [[ ! -e $tree ]]; then
    git clone --quiet --no-checkout --no-hardlinks --single-branch "$src" "$tree"
    git -C "$tree" checkout --quiet --detach "$pin"
fi
[[ -d $tree/.git && $(git -C "$tree" rev-parse HEAD) == "$pin" ]] || die 'unexpected build checkout'
[[ -z $(git -C "$tree" status --porcelain) ]] || die "inspect changes in $tree"
rm -f "$out/SHA256SUMS"
mapfile -t series < <(cut -c67- patches/series.sha256)
series=("${series[@]/#/$root/}")
"$here/apply-patches.sh" --apply "$tree" > "$out/patches.log"
trap 'git -C "$tree" apply --reverse "${series[@]}"' EXIT
git -C "$tree" diff --check
git -C "$tree" apply --reverse --check "${series[@]}"
make_cmd=(make -C "$tree" ARCH=arm64 LLVM=1 O="$obj" -j"$jobs")
cp "$config" "$obj/.config"
"${make_cmd[@]}" olddefconfig
bash "$here/check-config.sh" "$tree" "$obj/.config" > "$out/config.diff"
qcom=$tree/arch/arm64/boot/dts/qcom
inc=$tree/scripts/dtc/include-prefixes
clang -E -nostdinc -I "$qcom" -I "$inc" -undef -D__DTS__ -I dts \
    -x assembler-with-cpp dts/pdx215.dts -o "$out/pdx215.pp"
dtc -q -I dts -O dtb -b 0 -i "$qcom" -i "$inc" -o "$out/pdx215.dtb" "$out/pdx215.pp"
[[ $(fdtget "$out/pdx215.dtb" / compatible) == sony,pdx215* ]] || die 'unexpected DTB'
[[ $(fdtget "$out/pdx215.dtb" /soc@0/usb@a600000 dr_mode) == otg ]] || die 'unexpected USB mode'
# WDT_EN reads abort on retail firmware. Missing status would enable probing.
[[ $(fdtget -ts "$out/pdx215.dtb" /soc@0/watchdog@17c10000 status) == disabled ]] ||
    die 'APSS watchdog must remain disabled on PDX215'
[[ $(fdtget -ts "$out/pdx215.dtb" /psci method) == smc ]] ||
    die 'unexpected PSCI method for Haven watchdog discovery'
# The handover module owns activation after the bootloader display is ready.
for host in ae94000 ae96000; do
    node=/soc@0/display-subsystem@ae00000/dsi@$host
    [[ $(fdtget -ts "$out/pdx215.dtb" "$node" status) == disabled ]] || die "unexpected initial state of $node"
done
for node in remoteproc@a300000 remoteproc@5c00000 remoteproc@4080000 ipa@1e40000; do
    [[ $(fdtget -ts "$out/pdx215.dtb" "/soc@0/$node" status) == okay ]] || die "unexpected Sagami state of $node"
done
python3 -B scripts/check-graph.py
[[ ${1:-} != --configure ]] || exit 0
"${make_cmd[@]}" Image.gz modules_prepare
grep -Fxq 'kernel/drivers/watchdog/gunyah_wdt.ko' "$obj/modules.builtin" ||
    die 'missing Gunyah watchdog driver'
boot=$obj/arch/arm64/boot
gzip -dc "$boot/Image.gz" | cmp - "$boot/Image"
cp kernel.version "$out/"
files=(build/arch/arm64/boot/Image{,.gz} pdx215.dtb build/.config kernel.version)
if [[ ${1:-} == --modules || ${1:-} == --distro ]]; then
    bash modules/build.sh
    if [[ $1 == --distro ]]; then bash scripts/stage-modules.sh; fi
    files+=(build/signed/{cirrus_cs40l2x,pdx-display-boot,qcom-refgen-regulator}.ko)
fi
(cd "$out" && sha256sum "${files[@]}" > SHA256SUMS.tmp && mv SHA256SUMS.tmp SHA256SUMS)
(cd "$out" && sha256sum --quiet -c SHA256SUMS)
echo "Kernel: $boot/Image.gz"
echo "DTB:    $out/pdx215.dtb"

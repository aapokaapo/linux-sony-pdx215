#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Run with the patches still applied. Never install to the build host.
set -euo pipefail
out=$PWD/out/standalone
obj=$out/build
release=$(cat "$obj/include/config/kernel.release")
[[ $release =~ ^[0-9][0-9A-Za-z._+-]*$ ]]
stage=$(mktemp -d "$PWD/out/.rootfs.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
base=$stage/usr/lib/modules/$release
build=(make -s -C "$out/src" ARCH=arm64 LLVM=1 O="$obj" -j"${JOBS:-$(nproc)}")
"${build[@]}" modules
# Enforce signing at installation time even when CONFIG_MODULE_SIG_ALL is off.
"${build[@]}" INSTALL_MOD_PATH="$stage/usr" INSTALL_MOD_STRIP=1 CONFIG_MODULE_SIG_ALL=y modules_install
[[ ! -L $base/build ]] || unlink "$base/build"
test -s "$base/kernel/drivers/regulator/qcom-refgen-regulator.ko"
for driver in nfsd ksmbd; do
    test -n "$(find "$base/kernel/fs" -name "$driver.ko" -print -quit)"
done
mkdir -p "$base/extra"
install -m644 "$obj"/signed/{cirrus_cs40l2x,pdx-display-boot}.ko "$base/extra/"
install -Dm644 "$obj/arch/arm64/boot/Image.gz" "$base/vmlinuz"
install -Dm644 "$out/pdx215.dtb" "$base/dtb/qcom/pdx215.dtb"
install -m644 "$obj/.config" "$base/config"
depmod -b "$stage/usr" "$release"
test -s "$base/modules.dep"
test -z "$(find "$stage" -type l -print -quit)"
while IFS= read -r -d '' ko; do
    test "$(modinfo -F sig_hashalgo "$ko")" = sha256
    test "$(modinfo -F vermagic "$ko" | cut -d' ' -f1)" = "$release"
done < <(find "$base" -type f -name '*.ko' -print0)
(cd "$stage" && find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS)
chmod -R u+rwX,go+rX "$stage/usr"
if [[ -d out/rootfs ]]; then mv out/rootfs "$stage.old"; fi
mv "$stage" out/rootfs
if [[ -d $stage.old ]]; then rm -rf -- "$stage.old"; fi

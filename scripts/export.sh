#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Export only distribution inputs. Never ship a signing key or the build tree.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
work=$PWD/out/standalone
obj=$work/build
exec 9>"$work/lock"
flock -n 9
(cd "$work" && sha256sum --quiet -c SHA256SUMS)
cmp kernel.version "$work/kernel.version"
for module in cirrus_cs40l2x pdx-display-boot qcom-refgen-regulator; do
    grep -Fqx "$(cd "$work" && sha256sum "build/signed/$module.ko")" "$work/SHA256SUMS"
done
test -z "$(git status --porcelain --untracked-files=normal)"
stage=$(mktemp -d "$PWD/out/.bundle.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
install -m644 "$obj"/arch/arm64/boot/Image{,.gz} "$work/pdx215.dtb" kernel.version "$stage/"
install -m644 "$obj/.config" "$stage/config"
install -m644 "$obj/include/config/kernel.release" "$stage/kernel.release"
git rev-parse HEAD >"$stage/source.commit"
mkdir "$stage/modules" "$stage/nolibc"
install -m644 "$obj"/signed/{cirrus_cs40l2x,pdx-display-boot,qcom-refgen-regulator}.ko "$stage/modules/"
# Cross-build consumers can compile PID 1 without a kernel checkout.
make -s -C "$work/src" ARCH=arm64 LLVM=1 -j"${JOBS:-4}" O="$work/uapi" INSTALL_HDR_PATH="$stage" headers_install
cp -R "$work/src/tools/include/nolibc/." "$stage/nolibc/"
test -f "$stage/nolibc/nolibc.h" && test -f "$stage/include/linux/fb.h" || exit 1
(cd "$stage"
    find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum >../.bundle-checksums
    mv ../.bundle-checksums SHA256SUMS
    sha256sum -c --quiet SHA256SUMS)
if [[ -d out/bundle ]]; then mv out/bundle "$stage.old"; fi
mv "$stage" out/bundle
if [[ -d $stage.old ]]; then rm -rf -- "$stage.old"; fi
echo 'Distribution bundle ready in out/bundle'

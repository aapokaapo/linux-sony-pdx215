#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Repackage the checked bundle without stripping the signed modules.
set -euo pipefail
cd "$(dirname "$0")/.."
bundle=$PWD/out/bundle
(cd "$bundle" && sha256sum -c --quiet SHA256SUMS)
cmp "$bundle/kernel.version" kernel.version
test "$(cat "$bundle/source.commit")" = "$(git rev-parse HEAD)"
release=$(cat "$bundle/kernel.release")
[[ $release =~ ^[0-9][0-9A-Za-z._+-]*$ ]]
stage=$PWD/out/rootfs
(cd "$stage" && sha256sum --quiet -c SHA256SUMS)
cmp "$stage/usr/lib/modules/$release/vmlinuz" "$bundle/Image.gz"
cmp "$stage/usr/lib/modules/$release/dtb/qcom/pdx215.dtb" "$bundle/pdx215.dtb"
mkdir -p out/rpm/tmp
rpmbuild -bb --define "_binary_payload w3.zstdio" --define "source_date_epoch_from_changelog 0" --target aarch64 --define "_topdir $PWD/out/rpm" --define "_tmppath $PWD/out/rpm/tmp" --define "stage $stage" \
    --define "bundle $bundle" --define "krel $release" \
    --define "kver ${release//-/.}" --define "revision $(git rev-parse --short=12 HEAD)" \
    packaging/kernel-pdx215.spec

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")/.."
src=${LINUX_SRC:-linux-next}
cfg=$(mktemp)
trap 'rm -f -- "$cfg"' EXIT
sed -e '/^CONFIG_RUSTC_HAS_/d' -e '/^CONFIG_RUSTC_CLANG_LLVM_COMPATIBLE=/d' \
    -e 's/^\(CONFIG_RUSTC_.*VERSION\)=.*/\1=0/' \
    -e '/^CONFIG_OPENSSL_SUPPORTS_ML_DSA=/d' -e '/^# CONFIG_MODULE_SIG_KEY_TYPE_MLDSA_/d' \
    configs/pdx215.config >"$cfg"
scripts/check-config.sh "$src" "$cfg" >/dev/null
for key in MODULE_SIG_FORCE MODULE_SIG_KEY_TYPE_RSA DRM_MSM USB_DWC3_QCOM; do
    sed -e "s/^CONFIG_$key=y/# CONFIG_$key is not set/" configs/pdx215.config >"$cfg"
    if scripts/check-config.sh "$src" "$cfg" >/dev/null 2>&1; then
        echo "Undetected configuration drift for $key" >&2
        exit 1
    fi
done

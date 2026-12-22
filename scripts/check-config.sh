#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Compare feature choices while allowing Kconfig's compiler metadata to vary.
set -euo pipefail
here=$(dirname "$(realpath "$0")")
delta=$("$1/scripts/diffconfig" "$here/../configs/pdx215.config" "$2")
[[ -n $delta ]] || exit 0
printf '%s\n' "$delta"
# No Rust code is selected. An absent rustc also removes its capability probes.
# With the selected RSA key type, older OpenSSL hosts omit the unused ML-DSA
# choices entirely. Never ignore an enabled key type, signature policy or driver.
while IFS= read -r line; do
    case "$line" in
        ' CC_VERSION_TEXT '*|' CLANG_VERSION '*|' AS_VERSION '*|' LLD_VERSION '*|' PAHOLE_VERSION '*) ;;
        ' RUSTC_VERSION '*|' RUSTC_LLVM_VERSION '*|' RUSTC_LLVM_MAJOR_VERSION '*) ;;
        '-RUSTC_CLANG_LLVM_COMPATIBLE y'|'-RUSTC_HAS_'*' y') ;;
        '-OPENSSL_SUPPORTS_ML_DSA y'|'-MODULE_SIG_KEY_TYPE_MLDSA_'*' n') ;;
        *) echo "Kernel configuration drift: $line" >&2; exit 1 ;;
    esac
done <<<"$delta"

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
for key in MODULE_SIG_FORCE MODULE_SIG_KEY_TYPE_RSA DRM_MSM USB_DWC3_QCOM \
           VIDEO_QCOM_CAMSS VIDEO_V4L2_SUBDEV_API V4L2_FWNODE V4L_PLATFORM_DRIVERS \
           BT_HCIUART_QCA I2C_QCOM_CCI MFD_QCOM_PM8008 REGULATOR_QCOM_PM8008 NFC_NXP_NCI_I2C DRM_MSM_DP TYPEC_MUX_GPIO_SBU \
           SOUNDWIRE_QCOM GPIO_SHARED_PROXY SC_LPASS_CORECC_7280 SND_SOC_WCD938X_SDW SND_SOC_LPASS_TX_MACRO \
           RTC_DRV_PM8XXX SND_SOC_CS35L41_I2C LEDS_QCOM_FLASH TOUCHSCREEN_S6SY761 SM_CAMCC_8350; do
    grep -qx "CONFIG_$key=y" configs/pdx215.config
    sed -e "s/^CONFIG_$key=y/# CONFIG_$key is not set/" configs/pdx215.config >"$cfg"
    if scripts/check-config.sh "$src" "$cfg" >/dev/null 2>&1; then
        echo "Undetected configuration drift for $key" >&2
        exit 1
    fi
done

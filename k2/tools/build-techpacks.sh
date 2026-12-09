#!/bin/bash
# Build every Qualcomm/NXP techpack module onn ships, against a built msm-kernel,
# in dependency order. Options mirror the vendor Android.mk files for bengal/khaje.
# usage: build-techpacks.sh <kp root> [name...]   (default: all)
set -uo pipefail
KP=$(realpath "$1"); shift
B=$(dirname "$(realpath "$0")")/build-ext.sh
V=vendor/qcom/opensource
W=$KP/$V/wlan
cd "$KP"
run() { local n=$1; shift; echo "== $n"; if "$@" > "logs-$n.txt" 2>&1; then echo "ok $n"; else echo "FAIL $n"; grep -E "error:|ERROR:|No rule" "logs-$n.txt" | head -5; fi; }
want() { [ $# -eq 0 ] || [[ " $SEL " == *" $1 "* ]]; }
SEL=" $* "; [ $# -eq 0 ] && SEL=""
sel() { [ -z "$SEL" ] || [[ "$SEL" == *" $1 "* ]]; }

WPLAT=(CONFIG_ICNSS2=m CONFIG_ICNSS2_QMI=y CONFIG_CNSS_QMI_SVC=m CONFIG_CNSS_OUT_OF_TREE=y
       CONFIG_WCNSS_MEM_PRE_ALLOC=m CONFIG_CNSS_UTILS=m CONFIG_CNSS_GENL=m)

sel mmrm  && run mmrm  $B . $V/mmrm-driver MMRM_ROOT=$KP/$V/mmrm-driver
sel sec   && run sec   $B . $V/securemsm-kernel SSG_MODULE_ROOT=$KP/$V/securemsm-kernel CONFIG_DSQB=y
sel gfx   && run gfx   $B . $V/graphics-kernel CONFIG_QCOM_KGSL=m MODNAME=msm_kgsl KGSL_PATH=$KP/$V/graphics-kernel KERNEL_SRC=$KP/msm-kernel
sel disp  && EXTRA_SYMS="$V/mmrm-driver" run disp $B . $V/display-drivers/msm DISPLAY_ROOT=$KP/$V/display-drivers MODNAME=msm_drm CONFIG_DRM_MSM=m
sel vid   && EXTRA_SYMS="$V/mmrm-driver" run vid  $B . $V/video-driver VIDEO_ROOT=$KP/$V/video-driver MODNAME=msm_video CONFIG_MSM_VIDC_V4L2=m
sel cam   && EXTRA_SYMS="$V/mmrm-driver" run cam  $B . $V/camera-kernel CAMERA_KERNEL_ROOT=$KP/$V/camera-kernel KERNEL_ROOT=$KP/msm-kernel MODNAME=camera
sel audio && run audio $B . $V/audio-kernel AUDIO_ROOT=$KP/$V/audio-kernel MODNAME=audio_dlkm CONFIG_SND_SOC_BENGAL=m
sel ipa   && run ipa   $B . $V/dataipa/drivers/platform/msm
sel rmnet && EXTRA_SYMS="$V/dataipa/drivers/platform/msm" run rmnet $B . $V/datarmnet/core RMNET_CORE_ROOT=$KP/$V/datarmnet/core
sel rmnetext && EXTRA_SYMS="$V/datarmnet/core" run rmnetext $B . $V/datarmnet-ext/wlan RMNET_WLAN_ROOT=$KP/$V/datarmnet-ext/wlan RMNET_CORE_INC_DIR=$KP/$V/datarmnet/core
sel wplat && EXTRA_SYMS="$V/securemsm-kernel" run wplat $B . $V/wlan/platform WLAN_PLATFORM_ROOT=$W/platform "${WPLAT[@]}"
sel bt    && EXTRA_SYMS="$V/wlan/platform" run bt $B . $V/bt-kernel BT_ROOT=$KP/$V/bt-kernel CONFIG_MSM_BT_POWER=m CONFIG_BTFM_SLIM=m CONFIG_I2C_RTC6226_QCA=m
sel cld   && EXTRA_SYMS="$V/wlan/platform" J=30 run cld $B . $V/wlan/qcacld-3.0 WLAN_ROOT=$W/qcacld-3.0 WLAN_COMMON_ROOT=cmn \
             WLAN_COMMON_INC=$W/qcacld-3.0/cmn WLAN_FW_API=$W/fw-api WLAN_PROFILE=default MODNAME=wlan DEVNAME=wlan \
             CONFIG_QCA_CLD_WLAN=m "${WPLAT[@]}" \
             KCFLAGS="-DCFG80211_SINGLE_NETDEV_MULTI_LINK_SUPPORT -DCFG80211_LINK_STA_PARAMS_PRESENT -DCFG80211_RU_PUNCT_NOTIFY -DCFG80211_MLD_AP_STA_CONNECT_UPSTREAM_SUPPORT"
# The vendor Android.mk installs wlan.ko (modinfo name "wlan") as qca_cld3_wlan.ko.
sel cld   && [ -f "$W/qcacld-3.0/wlan.ko" ] && cp "$W/qcacld-3.0/wlan.ko" "$W/qcacld-3.0/qca_cld3_wlan.ko"
sel touch && run touch $B . $V/touch-drivers TOUCH_ROOT=$KP/$V/touch-drivers ${TOUCH_OPTS:-}
sel nfc   && EXTRA_SYMS="$V/securemsm-kernel" run nfc $B . vendor/nxp/opensource/driver NFC_ROOT=$KP/vendor/nxp/opensource/driver
exit 0

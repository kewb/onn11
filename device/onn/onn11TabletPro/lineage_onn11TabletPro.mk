#
# SPDX-License-Identifier: Apache-2.0
#
# V2 product: source-built vendor on the onn. 049 hardware base (API 33 vendor
# interface). The system/system_ext/product images used for the ColorOS port are
# produced separately; this product builds vendor, odm, vendor_dlkm, system_dlkm,
# boot, vendor_boot and vbmeta, and a full Lineage system for bring-up testing.

$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)

$(call inherit-product, device/onn/onn11TabletPro/device.mk)

$(call inherit-product, vendor/lineage/config/common_full_tablet_wifionly.mk)

# Release keys are the owner's own, kept outside the tree. Never test keys.
-include vendor/lineage-priv/keys/keys.mk

PRODUCT_NAME := lineage_onn11TabletPro
PRODUCT_DEVICE := onn11TabletPro
PRODUCT_BRAND := onn
PRODUCT_MODEL := 100146660
PRODUCT_MANUFACTURER := BOE

PRODUCT_CHARACTERISTICS := tablet

# No PRODUCT_BUILD_PROP_OVERRIDES: builds carry their own fingerprint, not a stock one.

set -e
# Rebuild the onn focaltech_fts source tree from its two public bases.
# FTS_REALME: realme C51/C53 kernel drivers/input/touchscreen/focaltech_spi
# FTS_X210:   Samsung SM-X210 kernel drivers/input/touchscreen/focaltech_touch_spi/focaltech_test
# STOCK_KO:   stock focaltech_fts.ko (firmware images are extracted from it)
K2=~/android/onn11/k2; KP=~/android/k2src/kp15900; D=$KP/vendor/onn/focaltech
X=~/android/k2src/fts-x210/drivers/input/touchscreen/focaltech_touch_spi/focaltech_test
rm -rf $D; mkdir -p $D
cp ~/android/k2src/fts-realme/drivers/input/touchscreen/focaltech_spi/*.[ch] $D/
rm -f $D/focaltech_test*.c $D/focaltech_test*.h
cp $X/focaltech_test.c $X/focaltech_test.h $X/focaltech_test_ini.c $X/focaltech_test_ini.h $D/
sed -i "s|\.\./focaltech_core.h|focaltech_core.h|; s|\.\./focaltech_test.h|focaltech_test.h|" $D/focaltech_test*.c $D/focaltech_test*.h
python3 $K2/tools/fts_onn_patch.py $D
python3 $K2/tools/fts_mk_ft8206_test.py $X/supported_ic/focaltech_test_ft8203.c $D
python3 $K2/tools/fts_fw_extract.py ~/android/onn11/device/boe/onn11TabletPro-kernel/vendor_dlkm/focaltech_fts.ko $D
printf "ccflags-y += -I\$(src) -Wno-unused-variable -Wno-unused-function -Wno-unused-but-set-variable\nobj-m += focaltech_fts.o\nfocaltech_fts-objs := focaltech_core.o focaltech_ex_fun.o focaltech_ex_mode.o focaltech_gesture.o focaltech_esdcheck.o focaltech_point_report_check.o focaltech_proximity.o focaltech_flash_spi.o focaltech_spi_v2.o focaltech_test.o focaltech_test_ini.o focaltech_test_ft8206.o\n" > $D/Kbuild

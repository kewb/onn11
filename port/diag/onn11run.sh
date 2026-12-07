#!/system/bin/sh
# onn11 root runner (Magisk overlay.d). Root for adb without Magisk's su:
#   adb shell 'echo "id" > /data/local/tmp/onn11cmd.sh; setprop debug.onn11.run 1'
#   adb shell 'cat /data/local/tmp/onn11cmd.out'   (after debug.onn11.run reads 0)
# Runs from init as root in the magisk domain, so it works even when Magisk's
# post-fs-data stage (su, modules) does not complete.
C=/data/local/tmp/onn11cmd.sh
O=/data/local/tmp/onn11cmd.out
if [ -f $C ]; then
  sh $C > $O.tmp 2>&1
  echo "rc=$?" >> $O.tmp
  mv $O.tmp $O
  chown 2000:2000 $O
  chmod 0644 $O
  chcon u:object_r:shell_data_file:s0 $O
fi
setprop debug.onn11.run 0

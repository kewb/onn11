package onn11;

/**
 * Keep the FocalTech FT8206 (fts_ts) in active scan while the screen is on.
 *
 * With no finger on the screen the IC drops to a ~30 Hz monitor scan: reg 0x86=01 (monitor
 * mode on), 0x87=05 (after 5 s), 0x89=0x21 (~33 ms idle period); active scan is 0x88=06
 * (6 ms, measured 167 Hz while swiping). The first touch after a pause can wait up to ~33 ms
 * just to be seen. 0x86=00 keeps the IC in active scan while the screen is on (it still
 * sleeps with the panel). The driver re-initialises the IC on resume and on ESD recovery,
 * which restores 01, so this checks every 5 s while the backlight is on.
 * Cost: touch IC idle power with the screen on. Moved from the Magisk module's service.sh.
 *
 * fts_rw_reg (FocalTech V4.1 driver): writing "86" selects register 0x86 for reading
 * ("Read 86: xx"); "8600" writes 00 to it. Not "86 00": 5+ characters go to the driver's
 * multi-byte command parser, which does not write 0x86. Both need a trailing newline (echo
 * adds one): "8600" written without it reads back 01.
 *
 * Starts after boot_completed, as service.sh did. A failed read ("Read 86 failed": the IC is
 * asleep or resuming while the backlight is already lit) does not count; only a 01 read back
 * right after writing 00 does. After 3 of those in a row it backs off for 10 minutes. It never
 * exits, so one bad spell cannot switch the fix off until the next boot. (The first version
 * started at post-fs-data and gave up for good during the boot animation.)
 */
final class TouchScan implements Runnable {
    static final String REG = "/sys/bus/spi/devices/spi0.0/fts_rw_reg";
    static final String BACKLIGHT = "/sys/class/backlight/panel0-backlight/brightness";

    @Override public void run() {
        try {
            while (!"1".equals(Defaults.sh("/system/bin/getprop", "sys.boot_completed"))) Thread.sleep(2000);
            if (!new java.io.File(REG).exists()) {
                System.out.println("onn11compat: touch: " + REG + " absent; not running");
                return;
            }
            System.out.println("onn11compat: touch: running");
            int bad = 0;
            while (true) {
                String bl = Sysfs.read(BACKLIGHT);
                if (!bl.isEmpty() && !bl.equals("0") && read() == 1) {
                    write("8600");
                    int now = read();
                    if (now == 0) {
                        bad = 0;
                    } else if (now == 1 && ++bad >= 3) {
                        System.out.println("onn11compat: touch: reg 0x86 does not stay at 00; retrying in 10 min");
                        bad = 0;
                        Thread.sleep(600000);
                    }
                }
                Thread.sleep(5000);
            }
        } catch (InterruptedException e) {
            // shutdown
        } catch (Throwable t) {
            System.out.println("onn11compat: touch: " + t);
        }
    }

    /** 0 or 1 for the register value, -1 when the read fails (IC asleep). */
    static int read() {
        write("86");
        String r = Sysfs.read(REG);
        if (r.contains("86: 00")) return 0;
        if (r.contains("86: ")) return 1;
        return -1;
    }

    static void write(String value) {
        try (java.io.FileWriter w = new java.io.FileWriter(REG)) {
            w.write(value + "\n");  // as echo does; without the newline the driver ignores 8600
        } catch (Throwable t) {
            // a failed write shows up as a failed read
        }
    }
}

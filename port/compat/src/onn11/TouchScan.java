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
 * multi-byte command parser, which does not write 0x86.
 */
final class TouchScan implements Runnable {
    static final String REG = "/sys/bus/spi/devices/spi0.0/fts_rw_reg";
    static final String BACKLIGHT = "/sys/class/backlight/panel0-backlight/brightness";

    @Override public void run() {
        if (!new java.io.File(REG).canWrite()) {
            System.out.println("onn11compat: touch: " + REG + " not writable; not running");
            return;
        }
        int fails = 0;
        while (true) {
            String bl = Sysfs.read(BACKLIGHT);
            if (!bl.isEmpty() && !bl.equals("0") && !active()) {
                write("8600");
                if (active()) {
                    fails = 0;
                } else if (++fails >= 3) {
                    System.out.println("onn11compat: touch: reg 0x86 does not stay at 00; giving up");
                    return;
                }
            }
            try {
                Thread.sleep(5000);
            } catch (InterruptedException e) {
                return;
            }
        }
    }

    static boolean active() {
        write("86");
        return Sysfs.read(REG).contains("86: 00");
    }

    static void write(String value) {
        try (java.io.FileWriter w = new java.io.FileWriter(REG)) {
            w.write(value);
        } catch (Throwable t) {
            // a failed write shows up as a failed read in active()
        }
    }
}

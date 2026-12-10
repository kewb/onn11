package onn11;

/**
 * One-time settings defaults for the onn. hardware, applied once per userdata.
 *
 * Real-time material blur is tuned for the Pad 4 GPU; on the Adreno 610 it roughly doubles
 * launcher frame time (18 -> 9 ms median). It is turned off once; the user can turn it back
 * on in Settings. The marker is a settings key of our own (global onn11_defaults_v1), so a
 * later user choice is never overwritten and a factory reset applies the defaults again.
 * Moved from the Magisk module's service.sh (which used a marker file in /data/adb).
 */
final class Defaults implements Runnable {
    static final String MARKER = "onn11_defaults_v1";

    @Override public void run() {
        try {
            while (!"1".equals(sh("/system/bin/getprop", "sys.boot_completed"))) Thread.sleep(2000);
            if ("1".equals(sh("/system/bin/cmd", "settings", "get", "global", MARKER))) return;
            sh("/system/bin/cmd", "settings", "put", "system", "system_material_blur_enable", "0");
            sh("/system/bin/cmd", "settings", "put", "system", "animationBlurrySwitch", "0");
            sh("/system/bin/cmd", "settings", "put", "global", MARKER, "1");
            System.out.println("onn11compat: defaults: blur off, " + MARKER + " set");
        } catch (Throwable t) {
            System.out.println("onn11compat: defaults: " + t);
        }
    }

    static String sh(String... cmd) throws Exception {
        Process p = new ProcessBuilder(cmd).redirectErrorStream(true).start();
        StringBuilder out = new StringBuilder();
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.InputStreamReader(p.getInputStream()))) {
            String line;
            while ((line = r.readLine()) != null) out.append(line);
        }
        p.waitFor();
        return out.toString().trim();
    }
}

package onn11;

/**
 * onn. 11 Tablet Pro power_supply values for the OPLUS charger compat service.
 *
 * Source syntax: "path" (integer file), "path/D" (divide by D), "pct:capacity:full_uAh"
 * (remaining mAh), "const:N".  The onn. kernel exposes battery, usb, ac and two SG Micro
 * chargers (sgm41513, sgm41543d): BC1.2 types only (SDP/DCP/CDP), no USB-PD/PPS driver.
 */
final class Sysfs {
    private Sysfs() {}

    static String read(String path) {
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader(path))) {
            String line = r.readLine();
            return line == null ? "" : line.trim();
        } catch (Throwable t) {
            return "";
        }
    }

    static int intValue(String source) {
        try {
            if (source.startsWith("const:")) return Integer.parseInt(source.substring(6));
            if (source.startsWith("pct:")) {
                String[] p = source.substring(4).split(":");
                long pct = Long.parseLong(read(p[0]));
                long full = Long.parseLong(read(p[1]));
                return (int) (pct * full / 100 / 1000);
            }
            int div = 1;
            int slash = source.lastIndexOf('/');
            String tail = source.substring(slash + 1);
            if (tail.matches("\\d+")) { div = Integer.parseInt(tail); source = source.substring(0, slash); }
            return (int) (Long.parseLong(read(source)) / div);
        } catch (Throwable t) {
            return 0;
        }
    }

    static String stringValue(String source) {
        return source.startsWith("const:") ? source.substring(6) : read(source);
    }
}

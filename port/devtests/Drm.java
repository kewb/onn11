import java.util.UUID;

// app_process test: prints Widevine MediaDrm properties.
public class Drm {
    public static void main(String[] a) throws Throwable {
        Class<?> lp = Class.forName("android.os.Looper");
        lp.getMethod("prepare").invoke(null);
        UUID wv = new UUID(0xEDEF8BA979D64ACEL, 0xA3C827DCD51D21EDL);
        Class<?> c = Class.forName("android.media.MediaDrm");
        Object d = c.getConstructor(UUID.class).newInstance(wv);
        for (String k : new String[]{"vendor", "version", "securityLevel", "hdcpLevel", "maxHdcpLevel", "systemId"}) {
            try {
                System.out.println(k + "=" + c.getMethod("getPropertyString", String.class).invoke(d, k));
            } catch (Exception e) {
                System.out.println(k + " -> " + e.getCause());
            }
        }
        c.getMethod("close").invoke(d);
        System.exit(0);
    }
}

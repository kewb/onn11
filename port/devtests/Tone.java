import java.lang.reflect.*;
import java.util.UUID;

// app_process test: plays a tone on STREAM_MUSIC and optionally attaches an effect by UUID.
// usage: Tone <seconds> [effect-uuid|none] [session0]
public class Tone {
    public static void main(String[] a) throws Throwable {
        int secs = Integer.parseInt(a[0]);
        String eff = a.length > 1 ? a[1] : "none";
        Class<?> lp = Class.forName("android.os.Looper");
        lp.getMethod("prepare").invoke(null);
        Class<?> at = Class.forName("android.media.AudioTrack");
        int sr = 48000;
        // STREAM_MUSIC=3, CHANNEL_OUT_STEREO=12, ENCODING_PCM_16BIT=2, MODE_STREAM=1
        int min = (Integer) at.getMethod("getMinBufferSize", int.class, int.class, int.class).invoke(null, sr, 12, 2);
        Object t = at.getConstructor(int.class, int.class, int.class, int.class, int.class, int.class)
                .newInstance(3, sr, 12, 2, Math.max(min, 48000), 1);
        int session = (Integer) at.getMethod("getAudioSessionId").invoke(t);
        System.out.println("track session=" + session + " minbuf=" + min);
        Object fx = null;
        if (!eff.equals("none")) {
            Class<?> ae = Class.forName("android.media.audiofx.AudioEffect");
            UUID nul = (UUID) ae.getField("EFFECT_TYPE_NULL").get(null);
            int s = (a.length > 2 && a[2].equals("session0")) ? 0 : session;
            try {
                fx = ae.getConstructor(UUID.class, UUID.class, int.class, int.class)
                        .newInstance(nul, UUID.fromString(eff), 0, s);
                int r = (Integer) ae.getMethod("setEnabled", boolean.class).invoke(fx, true);
                System.out.println("effect created on session " + s + " setEnabled=" + r
                        + " enabled=" + ae.getMethod("getEnabled").invoke(fx)
                        + " hasControl=" + ae.getMethod("hasControl").invoke(fx)
                        + " desc=" + descr(ae.getMethod("getDescriptor").invoke(fx)));
            } catch (InvocationTargetException e) {
                System.out.println("effect failed: " + e.getCause());
            }
        }
        at.getMethod("play").invoke(t);
        Method w = at.getMethod("write", short[].class, int.class, int.class);
        short[] buf = new short[4800 * 2];
        double ph = 0;
        long total = (long) secs * sr;
        for (long n = 0; n < total; n += 4800) {
            for (int i = 0; i < 4800; i++) {
                // slow sweep 100 Hz .. 4 kHz, low level
                double f = 100 + 3900 * ((n + i) % (sr * 4)) / (double) (sr * 4);
                ph += 2 * Math.PI * f / sr;
                short v = (short) (Math.sin(ph) * 3000);
                buf[2 * i] = v; buf[2 * i + 1] = v;
            }
            w.invoke(t, buf, 0, buf.length);
        }
        at.getMethod("stop").invoke(t);
        at.getMethod("release").invoke(t);
        if (fx != null) fx.getClass().getMethod("release").invoke(fx);
        System.out.println("done");
        System.exit(0);
    }

    static String descr(Object d) throws Exception {
        if (d == null) return "null";
        return d.getClass().getField("name").get(d) + "/" + d.getClass().getField("implementor").get(d);
    }
}

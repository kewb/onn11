import java.lang.reflect.*;
import java.nio.ByteBuffer;

// app_process test: decodes the first video track of a file with the named (or default) decoder, no surface.
// usage: Dec <file> [codec-name]
public class Dec {
    public static void main(String[] a) throws Throwable {
        Class<?> lp = Class.forName("android.os.Looper");
        lp.getMethod("prepare").invoke(null);
        Class<?> exC = Class.forName("android.media.MediaExtractor");
        Class<?> mfC = Class.forName("android.media.MediaFormat");
        Class<?> mcC = Class.forName("android.media.MediaCodec");
        Class<?> biC = Class.forName("android.media.MediaCodec$BufferInfo");
        Object ex = exC.newInstance();
        exC.getMethod("setDataSource", String.class).invoke(ex, a[0]);
        int n = (Integer) exC.getMethod("getTrackCount").invoke(ex);
        Object fmt = null; String mime = null;
        for (int i = 0; i < n; i++) {
            Object f = exC.getMethod("getTrackFormat", int.class).invoke(ex, i);
            String m = (String) mfC.getMethod("getString", String.class).invoke(f, "mime");
            if (m.startsWith("video/")) { exC.getMethod("selectTrack", int.class).invoke(ex, i); fmt = f; mime = m; break; }
        }
        Object mc = a.length > 1 ? mcC.getMethod("createByCodecName", String.class).invoke(null, a[1])
                                 : mcC.getMethod("createDecoderByType", String.class).invoke(null, mime);
        System.out.println("codec=" + mcC.getMethod("getName").invoke(mc) + " mime=" + mime + " fmt=" + fmt);
        Class<?> surfC = Class.forName("android.view.Surface");
        Class<?> cryptoC = Class.forName("android.media.MediaCrypto");
        mcC.getMethod("configure", mfC, surfC, cryptoC, int.class).invoke(mc, fmt, null, null, 0);
        mcC.getMethod("start").invoke(mc);
        Method deqIn = mcC.getMethod("dequeueInputBuffer", long.class);
        Method getIn = mcC.getMethod("getInputBuffer", int.class);
        Method qIn = mcC.getMethod("queueInputBuffer", int.class, int.class, int.class, long.class, int.class);
        Method deqOut = mcC.getMethod("dequeueOutputBuffer", biC, long.class);
        Method relOut = mcC.getMethod("releaseOutputBuffer", int.class, boolean.class);
        Method rsd = exC.getMethod("readSampleData", ByteBuffer.class, int.class);
        Method st = exC.getMethod("getSampleTime");
        Method adv = exC.getMethod("advance");
        Object bi = biC.newInstance();
        Field flags = biC.getField("flags");
        boolean inEos = false; int frames = 0;
        long t0 = System.nanoTime();
        while (true) {
            if (!inEos) {
                int ii = (Integer) deqIn.invoke(mc, 10000L);
                if (ii >= 0) {
                    ByteBuffer b = (ByteBuffer) getIn.invoke(mc, ii);
                    int sz = (Integer) rsd.invoke(ex, b, 0);
                    if (sz < 0) { qIn.invoke(mc, ii, 0, 0, 0L, 4); inEos = true; }
                    else { qIn.invoke(mc, ii, 0, sz, (Long) st.invoke(ex), 0); adv.invoke(ex); }
                }
            }
            int oi = (Integer) deqOut.invoke(mc, bi, 10000L);
            if (oi >= 0) {
                relOut.invoke(mc, oi, false);
                frames++;
                if ((flags.getInt(bi) & 4) != 0) break;
            }
            if (System.nanoTime() - t0 > 30_000_000_000L) { System.out.println("timeout"); break; }
        }
        double s = (System.nanoTime() - t0) / 1e9;
        System.out.printf("decoded %d frames in %.2fs = %.0f fps%n", frames, s, frames / s);
        mcC.getMethod("stop").invoke(mc);
        mcC.getMethod("release").invoke(mc);
        System.exit(0);
    }
}

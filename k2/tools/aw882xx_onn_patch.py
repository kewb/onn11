#!/usr/bin/env python3
"""Adapt the Motorola aw882xx_dlkm (MotorolaMobilityLLC/motorola-kernel-modules
sound/soc/codecs/aw882xx_dlkm) to the onn. 11 Tablet Pro stock module, which
is Qualcomm audio-kernel's asoc/codecs/aw882xx build of the same Awinic
driver. Read from the stock aw882xx_dlkm.ko and the stock DT/machine driver:

- no MTK DSP messaging (SM6225),
- DT "rename-flag": with it set (both stock amps), the DAI is named
  "aw882xx-aif-<sound-channel>", its streams get "_<channel>", and the
  component registers under the device name "aw882xx_smartpa_<channel>"
  (restored to the i2c name afterwards); stock machine_dlkm links
  aw882xx_smartpa_0/1 and aw882xx-aif-0/1,
- kcontrols named by sound-channel, not probe order (the mixer paths switch
  aw_dev_0_switch / aw_dev_1_switch per speaker),
- an "aw_dev_<channel>_volume" kcontrol (0..mute_volume, applied on top of
  the init volume).

usage: aw882xx_onn_patch.py <dir>
"""
import os, re, sys

D = sys.argv[1]


def rd(f):
    return open(os.path.join(D, f), encoding="utf-8", errors="surrogateescape").read()


def wr(f, t):
    open(os.path.join(D, f), "w", encoding="utf-8", errors="surrogateescape").write(t)


def sub(t, old, new, f="", count=1):
    n = t.count(old)
    if n != count:
        raise SystemExit("%s: %r found %d times" % (f, old[:70], n))
    return t.replace(old, new)


f = "aw882xx_dsp.h"
t = rd(f)
t = sub(t, "#define AW_MTK_PLATFORM_WITH_DSP",
        "/* onn (SM6225): no DSP messaging, as in the stock module */\n"
        "/* #define AW_MTK_PLATFORM_WITH_DSP */", f)
wr(f, t)

f = "aw882xx_device.h"
t = rd(f)
t = sub(t, "\tint init_volume;\n\tint mute_volume;\n};",
        "\tint init_volume;\n\tint mute_volume;\n"
        "\tint ctl_volume;\t\t/* onn: aw_dev_<ch>_volume kcontrol */\n};", f)
wr(f, t)

f = "aw882xx.h"
t = rd(f)
t = sub(t, "\tunsigned char allow_pw;\t\t/* allow power */\n",
        "\tunsigned char allow_pw;\t\t/* allow power */\n"
        "\tunsigned char rename_flag;\t/* onn: DT rename-flag */\n", f)
wr(f, t)

f = "aw882xx.c"
t = rd(f)
# hw_params logs rate/width at info level in stock (imports snd_pcm_format_width)
t = sub(t, 'aw_dev_dbg(aw882xx->dev, "stream capture requested rate',
        'aw_dev_info(aw882xx->dev, "stream capture requested rate', f)
t = sub(t, 'aw_dev_dbg(aw882xx->dev, "stream playback requested rate',
        'aw_dev_info(aw882xx->dev, "stream playback requested rate', f)
# kcontrols by sound-channel
for c in ("prof", "switch", "monitor"):
    t = sub(t, 'snprintf(kctl_name, AW_NAME_BUF_MAX, "aw_dev_%%d_%s", aw882xx->index);' % c,
            'snprintf(kctl_name, AW_NAME_BUF_MAX, "aw_dev_%%d_%s", aw882xx->aw_pa->channel);' % c, f)
# volume kcontrol
t = sub(t, "static void *aw882xx_devm_kstrdup(struct device *dev, char *buf)\n",
        r'''
static int aw882xx_volume_info(struct snd_kcontrol *kcontrol,
	struct snd_ctl_elem_info *uinfo)
{
	aw_snd_soc_codec_t *codec = aw_componet_codec_ops.kcontrol_codec(kcontrol);
	struct aw882xx *aw882xx = aw_componet_codec_ops.codec_get_drvdata(codec);

	uinfo->type = SNDRV_CTL_ELEM_TYPE_INTEGER;
	uinfo->count = 1;
	uinfo->value.integer.min = 0;
	uinfo->value.integer.max = aw882xx->aw_pa->volume_desc.mute_volume;
	return 0;
}

static int aw882xx_volume_get(struct snd_kcontrol *kcontrol,
	struct snd_ctl_elem_value *ucontrol)
{
	aw_snd_soc_codec_t *codec = aw_componet_codec_ops.kcontrol_codec(kcontrol);
	struct aw882xx *aw882xx = aw_componet_codec_ops.codec_get_drvdata(codec);
	struct aw_volume_desc *vol = &aw882xx->aw_pa->volume_desc;

	ucontrol->value.integer.value[0] = vol->ctl_volume;
	aw_dev_info(aw882xx->dev, "ucontrol->value.integer.value[0]=%d", vol->ctl_volume);
	return 0;
}

static int aw882xx_volume_put(struct snd_kcontrol *kcontrol,
	struct snd_ctl_elem_value *ucontrol)
{
	aw_snd_soc_codec_t *codec = aw_componet_codec_ops.kcontrol_codec(kcontrol);
	struct aw882xx *aw882xx = aw_componet_codec_ops.codec_get_drvdata(codec);
	struct aw_device *aw_dev = aw882xx->aw_pa;
	struct aw_volume_desc *vol = &aw_dev->volume_desc;
	int value = ucontrol->value.integer.value[0];

	if (value < 0 || value > vol->mute_volume) {
		aw_dev_err(aw882xx->dev, "volume %d out of range", value);
		return -EINVAL;
	}
	aw_dev_info(aw882xx->dev, "ucontrol->value.integer.value[0]=%d", value);
	vol->ctl_volume = value;
	if (aw_dev->ops.aw_set_volume(aw_dev, vol->init_volume + value) < 0)
		aw_dev_err(aw882xx->dev, "set volume failed");
	return 0;
}

static void *aw882xx_devm_kstrdup(struct device *dev, char *buf)
''', f)
t = sub(t, """	aw_componet_codec_ops.add_codec_controls(aw882xx->codec,
						aw882xx_dev_control, 3);
#endif""", """	{
		/* onn: aw_dev_<ch>_volume */
		struct snd_kcontrol_new *vol_ctl;

		vol_ctl = devm_kzalloc(aw882xx->codec->dev, sizeof(*vol_ctl), GFP_KERNEL);
		kctl_name = devm_kzalloc(aw882xx->codec->dev, AW_NAME_BUF_MAX, GFP_KERNEL);
		if (!vol_ctl || !kctl_name)
			return -ENOMEM;
		snprintf(kctl_name, AW_NAME_BUF_MAX, "aw_dev_%d_volume", aw882xx->aw_pa->channel);
		vol_ctl->name = kctl_name;
		vol_ctl->iface = SNDRV_CTL_ELEM_IFACE_MIXER;
		vol_ctl->info = aw882xx_volume_info;
		vol_ctl->get = aw882xx_volume_get;
		vol_ctl->put = aw882xx_volume_put;
		aw_componet_codec_ops.add_codec_controls(aw882xx->codec,
						aw882xx_dev_control, 3);
		aw_componet_codec_ops.add_codec_controls(aw882xx->codec,
						vol_ctl, 1);
	}
#endif""", f)
# rename-flag
t = sub(t, """	aw882xx->phase_sync = sync_enable;

	return 0;
}""", """	aw882xx->phase_sync = sync_enable;

	/* onn: rename-flag selects channel-based codec/DAI names */
	ret = of_property_read_u32(np, "rename-flag", &sync_enable);
	if (ret < 0) {
		aw_dev_info(aw882xx->dev,
			"read rename flag failed, default rename off!");
		sync_enable = 0;
	} else {
		aw_dev_info(aw882xx->dev, "rename-flag = %d", sync_enable);
	}
	aw882xx->rename_flag = sync_enable;

	return 0;
}""", f)
t = sub(t, """	aw882xx_dai_drv_append_suffix(aw882xx, dai_drv, ARRAY_SIZE(aw882xx_dai));

	ret = aw882xx->codec_ops->register_codec(aw882xx->dev,
			&soc_codec_dev_aw882xx,
			dai_drv, ARRAY_SIZE(aw882xx_dai));
	if (ret < 0) {
		aw_dev_err(aw882xx->dev, "failed to register aw882xx: %d", ret);
		return -EINVAL;
	}
	return 0;""", """	if (aw882xx->rename_flag == 1) {
		int ch = aw882xx->aw_pa->channel;
		char buf[64];

		snprintf(buf, sizeof(buf), "%s-%d", dai_drv[0].name, ch);
		dai_drv[0].name = aw882xx_devm_kstrdup(aw882xx->dev, buf);
		snprintf(buf, sizeof(buf), "%s_%d", dai_drv[0].playback.stream_name, ch);
		dai_drv[0].playback.stream_name = aw882xx_devm_kstrdup(aw882xx->dev, buf);
		snprintf(buf, sizeof(buf), "%s_%d", dai_drv[0].capture.stream_name, ch);
		dai_drv[0].capture.stream_name = aw882xx_devm_kstrdup(aw882xx->dev, buf);
		if (!dai_drv[0].name || !dai_drv[0].playback.stream_name ||
		    !dai_drv[0].capture.stream_name)
			return -ENOMEM;
		dev_set_name(aw882xx->dev, "%s_%d", "aw882xx_smartpa", ch);
		aw_dev_info(aw882xx->dev, "change dev_name:%s", dev_name(aw882xx->dev));
		aw_dev_info(aw882xx->dev, "dai name [%s]", dai_drv[0].name);
	} else {
		aw882xx_dai_drv_append_suffix(aw882xx, dai_drv, ARRAY_SIZE(aw882xx_dai));
	}

	ret = aw882xx->codec_ops->register_codec(aw882xx->dev,
			&soc_codec_dev_aw882xx,
			dai_drv, ARRAY_SIZE(aw882xx_dai));
	if (ret < 0) {
		aw_dev_err(aw882xx->dev, "failed to register aw882xx: %d", ret);
		return -EINVAL;
	}

	if (aw882xx->rename_flag == 1) {
		/* the component keeps its name; give the i2c device its own back */
		dev_set_name(aw882xx->dev, "%d-00%x", aw882xx->i2c->adapter->nr,
			aw882xx->i2c->addr);
		aw_dev_info(aw882xx->dev, "reset dev_name:%s", dev_name(aw882xx->dev));
	}
	return 0;""", f)
wr(f, t)
print("patched", D)

#!/usr/bin/env python3
"""Make onn.'s fsa4480-i2c.c from the CLO one (reconstructed from stock disassembly).

onn. adds: <linux/gpio.h> + <linux/of_gpio.h> + pinctrl includes (the gpio include
changes genksyms expansion and gives the stock export CRCs), a global priv pointer,
pinctrl states fsa4480_int_active/fsa4480_int_suspend, and the exported
set_usb_audio_sel_pin() used by rt_pd_manager.
usage: fsa_onn.py <clo fsa4480-i2c.c> <out.c> [proto]
"""
import sys
src, out = sys.argv[1], sys.argv[2]
proto = sys.argv[3] if len(sys.argv) > 3 else "void set_usb_audio_sel_pin(int enable)"
s = open(src).read()

def rep(a, b):
    global s
    assert a in s, a[:60]
    s = s.replace(a, b, 1)

rep("#include <linux/qti-regmap-debugfs.h>\n",
    "#include <linux/qti-regmap-debugfs.h>\n#include <linux/delay.h>\n#include <linux/gpio.h>\n"
    "#include <linux/of_gpio.h>\n#include <linux/pinctrl/consumer.h>\n")
rep("\tu32 use_powersupply;\n};",
    "\tu32 use_powersupply;\n\tstruct pinctrl *fsa4480_pinctrl;\n"
    "\tstruct pinctrl_state *pinctrl_state_active;\n\tstruct pinctrl_state *pinctrl_state_suspend;\n};\n\n"
    "static struct fsa4480_priv *fsa_priv_g;")

fn = r'''
/* onn.: route the USB-C SBU/DP-DN lines between USB data and analog audio */
%(proto)s
{
	unsigned int val = 0;
	int ret;

	if (enable == 0) {
		dev_err(fsa_priv_g->dev, "%%s:  audio switch to usb dn dr \n", __func__);
		regmap_write(fsa_priv_g->regmap, FSA4480_SWITCH_CONTROL, 0x18);
		usleep_range(50, 55);
		regmap_write(fsa_priv_g->regmap, FSA4480_SWITCH_SETTINGS, 0x98);
		usleep_range(50, 55);
		ret = pinctrl_select_state(fsa_priv_g->fsa4480_pinctrl,
					   fsa_priv_g->pinctrl_state_suspend);
		if (ret)
			pr_err("select fsa4480_pinctrl gpio_state_suspend failedt\n");
	} else if (enable == 1) {
		regmap_write(fsa_priv_g->regmap, FSA4480_SWITCH_CONTROL, 0x00);
		usleep_range(50, 55);
		regmap_write(fsa_priv_g->regmap, FSA4480_SWITCH_SETTINGS, 0x9F);
		usleep_range(50, 55);
		regmap_write(fsa_priv_g->regmap, 0x12, 0x0D);
		usleep_range(50, 55);
		regmap_read(fsa_priv_g->regmap, 0x12, &val);
		dev_err(fsa_priv_g->dev, "%%s:  0x12  regmap = %%d \n", __func__, val);
		val = 0;
		regmap_read(fsa_priv_g->regmap, 0x17, &val);
		dev_err(fsa_priv_g->dev, "%%s:  0x17 regmap = %%d\n", __func__, val);
		usleep_range(50, 55);
		ret = pinctrl_select_state(fsa_priv_g->fsa4480_pinctrl,
					   fsa_priv_g->pinctrl_state_active);
		if (ret)
			pr_err("select fsa4480_pinctrl gpio_state_active failedt\n");
	}
}
EXPORT_SYMBOL(set_usb_audio_sel_pin);
''' % {"proto": proto}
if not proto.startswith("void"):
    fn = fn.replace("\t}\n}\nEXPORT", "\t}\n\treturn 0;\n}\nEXPORT")
rep("static void fsa4480_usbc_update_settings(", fn.lstrip("\n") + "\nstatic void fsa4480_usbc_update_settings(")

rep("""	mutex_init(&fsa_priv->notification_lock);
	i2c_set_clientdata(i2c, fsa_priv);
""", """	mutex_init(&fsa_priv->notification_lock);
	i2c_set_clientdata(i2c, fsa_priv);
	fsa_priv_g = fsa_priv;
""")
rep("""	BLOCKING_INIT_NOTIFIER_HEAD(&fsa_priv->fsa4480_notifier);

	return 0;
""", r"""	fsa_priv->fsa4480_pinctrl = devm_pinctrl_get(fsa_priv->dev);
	if (IS_ERR_OR_NULL(fsa_priv->fsa4480_pinctrl)) {
		pr_err("Device does not use pinctrl\n");
		goto no_pinctrl;
	}
	fsa_priv->pinctrl_state_active =
		pinctrl_lookup_state(fsa_priv->fsa4480_pinctrl, "fsa4480_int_active");
	if (IS_ERR_OR_NULL(fsa_priv->pinctrl_state_active)) {
		pr_err("Device does not use pinctrl gpio_state_active\n");
		goto no_pinctrl;
	}
	fsa_priv->pinctrl_state_suspend =
		pinctrl_lookup_state(fsa_priv->fsa4480_pinctrl, "fsa4480_int_suspend");
	if (IS_ERR_OR_NULL(fsa_priv->pinctrl_state_suspend)) {
		pr_err("Device does not use pinctrl gpio_state_suspend\n");
		goto no_pinctrl;
	}
	goto pinctrl_done;
no_pinctrl:
	fsa_priv->fsa4480_pinctrl = NULL;
pinctrl_done:
	BLOCKING_INIT_NOTIFIER_HEAD(&fsa_priv->fsa4480_notifier);
	set_usb_audio_sel_pin(0);

	return 0;
""")
open(out, "w").write(s)
hdr = proto + ";"
print(hdr)

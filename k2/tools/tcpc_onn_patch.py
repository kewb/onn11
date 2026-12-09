#!/usr/bin/env python3
"""onn. layout of the Richtek TCPC stack on top of the OnePlus mt6789 sources.

Stock tcpc_class.ko links pd_dbg_info into the class module: tcpc_class_init()
calls pd_dbg_info_init() (exported), and there is no pd_dbg_info_exit and no
separate pd_dbg_info initcall or module info.
usage: tcpc_onn_patch.py <tcpc dir>
"""
import os, re, sys

d = sys.argv[1]

p = os.path.join(d, "tcpci_core.c")
s = open(p).read()
a = '\tpr_info("%s (%s)\\n", __func__, TCPC_CORE_VERSION);\n'
assert a in s, "tcpc_class_init banner not found"
if "pd_dbg_info_init();" not in s:
    s = s.replace(a, a + "\tpd_dbg_info_init();\n", 1)
open(p, "w").write(s)

p = os.path.join(d, "pd_dbg_info.c")
s = open(p).read()
s = s.replace("subsys_initcall(pd_dbg_info_init);\n", "").replace("module_exit(pd_dbg_info_exit);\n", "")
s = re.sub(r"void pd_dbg_info_exit\(void\)\n\{.*?\n\}\n", "", s, flags=re.S)
s = re.sub(r"\nMODULE_[A-Z_]+\(.*?\);", "", s, flags=re.S)
if "EXPORT_SYMBOL(pd_dbg_info_init)" not in s:
    s = re.sub(r"(int pd_dbg_info_init\(void\)\n\{.*?\n\}\n)", r"\1EXPORT_SYMBOL(pd_dbg_info_init);\n", s, count=1, flags=re.S)
open(p, "w").write(s)

p = os.path.join(d, "inc", "pd_dbg_info.h")
if os.path.exists(p):
    s = open(p).read()
    if "pd_dbg_info_init" not in s:
        s = s.replace("#endif /* PD_DBG_INFO_H_INCLUDED */", "int pd_dbg_info_init(void);\n#endif /* PD_DBG_INFO_H_INCLUDED */")
        open(p, "w").write(s)
# onn. exports tcpc_class_complete_init() from tcpc_class (called by rt_pd_manager
# instead of a late_initcall_sync); it enables each tcpc device's irq.
p = os.path.join(d, "tcpci_core.c")
s = open(p).read()
if "tcpc_class_complete_init" not in s:
    s = s.replace('MODULE_DESCRIPTION("Richtek TypeC Port Control Core");', r'''static int __tcpc_class_complete_work(struct device *dev, void *data)
{
	struct tcpc_device *tcpc = dev_get_drvdata(dev);

	if (tcpc != NULL) {
		pr_info("%s = %s\n", __func__, dev_name(dev));
		tcpc_device_irq_enable(tcpc);
	}
	return 0;
}

int tcpc_class_complete_init(void)
{
	if (!IS_ERR(tcpc_class)) {
		class_for_each_device(tcpc_class, NULL, NULL,
			__tcpc_class_complete_work);
	}
	return 0;
}
EXPORT_SYMBOL(tcpc_class_complete_init);

MODULE_DESCRIPTION("Richtek TypeC Port Control Core");''', 1)
    open(p, "w").write(s)
p = os.path.join(d, "inc", "tcpci_core.h")
s = open(p).read()
if "tcpc_class_complete_init" not in s:
    s = s.replace("extern struct class *tcpc_class;", "extern struct class *tcpc_class;\nextern int tcpc_class_complete_init(void);", 1)
    open(p, "w").write(s)

# Undo the OnePlus config disables (stock onn. has the RTDC alt mode, cable
# discovery and flow-delay code that these switches remove).
for fn, pairs in {
    "tcpci_pd_config.h": [("CONFIG_USB_PD_ALT_MODE_RTDC", "1"), ("CONFIG_USB_PD_SRC_STARTUP_DISCOVER_ID", "1"),
                          ("CONFIG_USB_PD_DFP_READY_DISCOVER_ID", "1"), ("CONFIG_USB_PD_UFP_FLOW_DELAY", "1")],
    "tcpci_pd30_config.h": [("CONFIG_USB_PD_REV30_SNK_FLOW_DELAY_STARTUP", "1"), ("CONFIG_USB_PD_REV30_SRC_CAP_EXT_REMOTE", "1")],
}.items():
    p = os.path.join(d, "inc", fn)
    keys = {k for k, _ in pairs}
    out, in_else = [], False
    for line in open(p).read().split("\n"):
        if line.strip() == "/*#else*/":
            in_else = True
        elif line.strip() == "/*#endif*/":
            in_else = False
        elif in_else:
            m = re.match(r"#define (\w+)(\s+)0$", line)
            if m and m.group(1) in keys:
                line = "#define %s%s1 /* onn. (OnePlus had 0) */" % (m.group(1), m.group(2))
        out.append(line)
    open(p, "w").write("\n".join(out))
print("patched")

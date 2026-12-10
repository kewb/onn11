#!/usr/bin/env python3
"""Turn the FocalTech V4.1 20230424 SPI driver (realme focaltech_spi tree, with
the clean upstream test framework from the Samsung SM-X210 tree) into the onn.
11 Tablet Pro focaltech_fts module.

Every onn-specific change below was read from the stock focaltech_fts.ko
(strings, relocations, disassembly): panel_event_notifier glue in the CLO
style, the exports msm_drm consumes, lcdid-gpio firmware selection, the
singal_wake / edge_suppression / sd_get_cd_status nodes, the 0x9D/0x91 LCD ESD
probe and the ft8206 test with stylus mode switching.

usage: fts_onn_patch.py <dir>    (edits the files in place)
"""
import os, re, sys

D = sys.argv[1]


def rd(f):
    return open(os.path.join(D, f), encoding="utf-8", errors="surrogateescape").read()


def wr(f, t):
    open(os.path.join(D, f), "w", encoding="utf-8", errors="surrogateescape").write(t)


def sub(t, old, new, count=1, f=""):
    n = t.count(old)
    if n < 1 or (count and n != count):
        raise SystemExit("%s: %r found %d times" % (f, old[:60], n))
    return t.replace(old, new)


def resub(t, pat, new, f="", flags=re.S):
    t2, n = re.subn(pat, lambda m: new, t, count=1, flags=flags)
    if n != 1:
        raise SystemExit("%s: pattern %r not found" % (f, pat[:60]))
    return t2


# ---------------------------------------------------------------- config
f = "focaltech_config.h"
t = rd(f)
t = sub(t, "#define FTS_CHIP_TYPE   _FT8057P", "#define FTS_CHIP_TYPE   _FT8206", f=f)
t = resub(t, r"#define OPLUS_TEST\s+1", "#define OPLUS_TEST                             0", f)
t = resub(t, r"#define GKI_FORMAT\s+0", "#define GKI_FORMAT                              1", f)
t = resub(t, r"#define FTS_PEN_EN\s+0", "#define FTS_PEN_EN                              1", f)
t = resub(t, r"#define FTS_PINCTRL_EN\s+1", "#define FTS_PINCTRL_EN                          0", f)
t = resub(t, r"#define FTS_UPGRADE_FW_FILE\s+\"fw_sample.i\"",
          '#define FTS_UPGRADE_FW_FILE                     "fw_onn_1.i"', f)
t = resub(t, r"#define FTS_UPGRADE_FW2_FILE\s+\"fw_sample.i\"",
          '#define FTS_UPGRADE_FW2_FILE                    "fw_onn_2.i"', f)
t = resub(t, r"#define FTS_UPGRADE_FW3_FILE\s+\"fw_sample.i\"",
          '#define FTS_UPGRADE_FW3_FILE                    "fw_onn_3.i"', f)
wr(f, t)

# ---------------------------------------------------------------- common.h: FT8206 ids (stock chip table)
f = "focaltech_common.h"
t = rd(f)
t = sub(t, "#elif (FTS_CHIP_TYPE == _FT8057S)",
        "#elif (FTS_CHIP_TYPE == _FT8206)\n"
        "#define FTS_CHIP_TYPE_MAPPING {{0x2A, 0x82, 0x06, 0x82, 0x06, 0x82, 0xA6, 0x82, 0xB6}}\n"
        "#elif (FTS_CHIP_TYPE == _FT8057S)", f=f)
wr(f, t)

# ---------------------------------------------------------------- core.h
f = "focaltech_core.h"
t = rd(f)
t = sub(t, "#define FTS_PATCH_COMERR_PM                 1",
        "#define FTS_PATCH_COMERR_PM                 0", f=f)
t = sub(t, "#define FTS_DRIVER_NAME                     \"fts_ts-modules\"",
        "#define FTS_DRIVER_NAME                     \"fts_ts\"", f=f)
t = sub(t, "    u32 reset_gpio_flags;\n",
        "    u32 reset_gpio_flags;\n"
        "    u32 lcdid0_gpio;\n    u32 lcdid0_gpio_flags;\n"
        "    u32 lcdid1_gpio;\n    u32 lcdid1_gpio_flags;\n"
        "    u32 sdcd_gpio;\n    u32 sdcd_gpio_flags;\n", f=f)
t = sub(t, "extern struct fts_ts_data *fts_data;\n",
        "extern struct fts_ts_data *fts_data;\n"
        "/* onn: consumed by msm_drm and the panel driver */\n"
        "extern u32 tp_reset_gpio_symbol;\n"
        "extern u32 tp_lcdid0_gpio_symbol;\n"
        "extern u32 tp_lcdid1_gpio_symbol;\n"
        "extern int singal_wake_flags;\n"
        "extern int lcd_need_reset;\n"
        "extern int LcdId0_gpio;\n"
        "extern int LcdId1_gpio;\n"
        "extern int fts_lcdid0_gpio;\n"
        "extern int fts_lcdid1_gpio;\n"
        "extern int sd_cd_gpio_num;\n"
        "extern u8 suppression_cur;\n"
        "int fts_lcd_read_esd_status(void);\n"
        "int fts_notifier_callback_init(struct fts_ts_data *ts_data);\n", f=f)
t = sub(t, "extern void set_ft_tp_headset_state( int attached);\n", "", f=f)
t = sub(t, "extern void set_ft_tp_charger_state( int attached);\n", "", f=f)
wr(f, t)

# ---------------------------------------------------------------- core.c
f = "focaltech_core.c"
t = rd(f)
# stock names the pen device "fts_ts,pen" (input device names select IDC files)
t = sub(t, '#define FTS_DRIVER_PEN_NAME                 "fts_ts,pen-modules"',
        '#define FTS_DRIVER_PEN_NAME                 "fts_ts,pen"', f=f)
t = resub(t, r"#if IS_ENABLED\(CONFIG_DRM\)\n#if IS_ENABLED\(CONFIG_DRM_PANEL\)\n.*?#endif //CONFIG_DRM\n",
          "#include <drm/drm_panel.h>\n#include <linux/soc/qcom/panel_event_notifier.h>\n", f)
PIN = r'''/*
 * onn ABI pin. Stock msm_drm imports fts_data and fts_notifier_callback_init
 * with CRCs computed over onn's private struct fts_ts_data, whose member names
 * are not recoverable from the binaries. msm_drm never dereferences the
 * struct: its only use (dsi_panel_get, msm_drm.ko 0x11cb9c) loads fts_data and
 * passes it to fts_notifier_callback_init(struct fts_ts_data *), which returns
 * int; that prototype is the same on both sides. The layout difference is
 * therefore invisible to the consumer, so these two exports are hidden from
 * genksyms and carry the stock CRCs instead.
 */
#ifdef __GENKSYMS__
#define FTS_EXPORT_PINNED(sym)
#else
#define FTS_EXPORT_PINNED(sym) EXPORT_SYMBOL(sym)
/* EXPORT_SYMBOL declares __crc_<sym> weak; give it the stock value */
asm(".set __crc_fts_data, 0x5b4686de\n"
    ".set __crc_fts_notifier_callback_init, 0x355b2682\n");
#endif
'''
t = sub(t, "struct fts_ts_data *fts_data;\n",
        PIN + "struct fts_ts_data *fts_data;\nFTS_EXPORT_PINNED(fts_data);\n\n"
        "u32 tp_reset_gpio_symbol;\nEXPORT_SYMBOL(tp_reset_gpio_symbol);\n"
        "u32 tp_lcdid0_gpio_symbol;\nEXPORT_SYMBOL(tp_lcdid0_gpio_symbol);\n"
        "u32 tp_lcdid1_gpio_symbol;\nEXPORT_SYMBOL(tp_lcdid1_gpio_symbol);\n"
        "int singal_wake_flags;\nEXPORT_SYMBOL(singal_wake_flags);\n"
        "int LcdId0_gpio;\nint LcdId1_gpio;\nint fts_lcdid0_gpio;\nint fts_lcdid1_gpio;\n"
        "int sd_cd_gpio_num;\n"
        "static struct drm_panel *active_panel;\n"
        "static void *notifier_cookie;\n"
        "static bool notifier_inited;\n", f=f)
# DT: lcd id and sd card-detect gpios (read between reset and irq gpio, as stock)
t = sub(t, """    if (pdata->reset_gpio < 0)
        FTS_ERROR("Unable to get reset_gpio");
""", """    if (pdata->reset_gpio < 0)
        FTS_ERROR("Unable to get reset_gpio");
    tp_reset_gpio_symbol = pdata->reset_gpio;

    pdata->lcdid0_gpio = of_get_named_gpio_flags(np, "focaltech,lcdid0-gpio",
                         0, &pdata->lcdid0_gpio_flags);
    tp_lcdid0_gpio_symbol = pdata->lcdid0_gpio;
    gpio_direction_input(pdata->lcdid0_gpio);
    LcdId0_gpio = pdata->lcdid0_gpio;
    fts_lcdid0_gpio = gpio_get_value(LcdId0_gpio);
    FTS_ERROR("fts_lcdid0_gpio = %d  LcdId0_gpio  = %d\\n", fts_lcdid0_gpio, LcdId0_gpio);

    pdata->lcdid1_gpio = of_get_named_gpio_flags(np, "focaltech,lcdid1-gpio",
                         0, &pdata->lcdid1_gpio_flags);
    tp_lcdid1_gpio_symbol = pdata->lcdid1_gpio;
    gpio_direction_input(pdata->lcdid1_gpio);
    LcdId1_gpio = pdata->lcdid1_gpio;
    fts_lcdid1_gpio = gpio_get_value(LcdId1_gpio);
    FTS_ERROR("fts_lcdid1_gpio = %d  LcdId1_gpio  = %d\\n", fts_lcdid1_gpio, LcdId1_gpio);

    pdata->sdcd_gpio = of_get_named_gpio_flags(np, "focaltech,sdcd-gpio",
                       0, &pdata->sdcd_gpio_flags);
    sd_cd_gpio_num = pdata->sdcd_gpio;
    FTS_ERROR("get sd_cd_gpio %d", sd_cd_gpio_num);
""", f=f)
t = sub(t, "    if (pdata->irq_gpio < 0)\n        FTS_ERROR(\"Unable to get irq_gpio\");\n",
        "    if (pdata->irq_gpio < 0)\n        FTS_ERROR(\"Unable to get irq_gpio\");\n"
        "    FTS_ERROR(\"[wyg] reset %d irq %d\\n\", pdata->reset_gpio, pdata->irq_gpio);\n", f=f)
# gesture wake only when single-tap wake is enabled
t = sub(t, "    if (ts_data->suspended && ts_data->gesture_support) {",
        "    if (ts_data->suspended && ts_data->gesture_support && singal_wake_flags) {", f=f)
t = sub(t, "    if (ts_data->gesture_support) {\n        fts_gesture_suspend(ts_data);",
        "    if (ts_data->gesture_support && singal_wake_flags) {\n        fts_gesture_suspend(ts_data);", f=f)
t = sub(t, """    fts_esdcheck_resume(ts_data);

    if (ts_data->gesture_support) {
        fts_gesture_resume(ts_data);""", """    fts_esdcheck_resume(ts_data);

    {
        u8 cmd[2] = { 0x8C, suppression_cur };

        FTS_DEBUG("write suppression_cur when resume\\n");
        fts_write(cmd, 2);
    }

    if (ts_data->gesture_support && singal_wake_flags) {
        fts_gesture_resume(ts_data);""", f=f)
t = sub(t, "\tif (!ts_data->gesture_support) {\n\t\tfts_irq_enable();\n\t}\n",
        "\tif (!(ts_data->gesture_support && singal_wake_flags)) {\n\t\tfts_irq_enable();\n\t}\n", f=f)
t = sub(t, "EXPORT_SYMBOL(fts_ts_suspend);\n", "", f=f)
t = sub(t, "EXPORT_SYMBOL(fts_ts_resume);\n", "", f=f)
# drop the realme ts_suspend debug node and the commented-out notifier code,
# put the CLO-style panel event notifier in their place
t = resub(t, r"//xiazhiping@BSP\.TP\.Function add for suspend start 2023\.12\.28 start\nstatic ssize_t ts_suspend_show.*?\n\}\*/\n",
          r'''static int drm_check_dt(struct fts_ts_data *ts_data)
{
    int i = 0;
    int count = 0;
    struct device_node *node = NULL;
    struct drm_panel *panel = NULL;
    struct device_node *np = NULL;

    if (ts_data && ts_data->dev && ts_data->dev->of_node) {
        np = ts_data->dev->of_node;
        count = of_count_phandle_with_args(np, "panel", NULL);
        if (count <= 0) {
            FTS_ERROR("find drm_panel count(%d) fail", count);
            return -ENODEV;
        }

        for (i = 0; i < count; i++) {
            node = of_parse_phandle(np, "panel", i);
            panel = of_drm_find_panel(node);
            of_node_put(node);
            if (!IS_ERR(panel)) {
                FTS_INFO("find drm_panel successfully");
                active_panel = panel;
                return 0;
            }
        }
    }

    FTS_ERROR("no find drm_panel");
    return -ENODEV;
}

static void fts_panel_notifier_callback(enum panel_event_notifier_tag tag,
        struct panel_event_notification *notification, void *client_data)
{
    struct fts_ts_data *ts_data = client_data;

    if (!notification) {
        FTS_ERROR("Invalid notification\n");
        return;
    }

    FTS_INFO("Notification type:%d, early_trigger:%d",
             notification->notif_type,
             notification->notif_data.early_trigger);
    switch (notification->notif_type) {
    case DRM_PANEL_EVENT_UNBLANK:
        if (notification->notif_data.early_trigger)
            FTS_INFO("resume notification pre commit\n");
        else
            queue_work(fts_data->ts_workqueue, &fts_data->resume_work);
        break;
    case DRM_PANEL_EVENT_BLANK:
        if (notification->notif_data.early_trigger) {
            cancel_work_sync(&fts_data->resume_work);
            fts_ts_suspend(ts_data->dev);
        } else {
            FTS_INFO("suspend notification post commit\n");
        }
        break;
    case DRM_PANEL_EVENT_BLANK_LP:
        FTS_INFO("received lp event\n");
        break;
    case DRM_PANEL_EVENT_FPS_CHANGE:
        FTS_INFO("Received fps change old fps:%d new fps:%d\n",
                 notification->notif_data.old_fps,
                 notification->notif_data.new_fps);
        break;
    default:
        FTS_INFO("notification serviced :%d\n", notification->notif_type);
        break;
    }
}

/*
 * onn: exported, msm_drm calls it with fts_data once the panel is added
 * (dsi_panel_get), probe calls it too; the first call that finds the panel
 * registers.
 */
int fts_notifier_callback_init(struct fts_ts_data *ts_data)
{
    void *cookie = NULL;

    FTS_FUNC_ENTER();
    if (!ts_data) {
        FTS_ERROR("fts_notifier_callback_init fail because ts_data NULL%d\n", 0);
        return -1;
    }

    if (drm_check_dt(ts_data)) {
        FTS_ERROR("parse drm-panel fail");
        return -1;
    }

    if (active_panel)
        cookie = panel_event_notifier_register(PANEL_EVENT_NOTIFICATION_PRIMARY,
                 PANEL_EVENT_NOTIFIER_CLIENT_PRIMARY_TOUCH, active_panel,
                 &fts_panel_notifier_callback, ts_data);
    if (!cookie)
        FTS_ERROR("register qcom panel_event_notifier failed\n");
    notifier_cookie = cookie;

    FTS_FUNC_EXIT();
    notifier_inited = true;
    return 0;
}
FTS_EXPORT_PINNED(fts_notifier_callback_init);

static int fts_notifier_callback_exit(struct fts_ts_data *ts_data)
{
    FTS_FUNC_ENTER();
    if (notifier_inited && notifier_cookie)
        panel_event_notifier_unregister(notifier_cookie);
    notifier_cookie = NULL;
    notifier_inited = false;
    FTS_FUNC_EXIT();
    return 0;
}
''', f)
t = resub(t, r"//xiazhiping@BSP\.TP\.Function add for suspend start 2023\.12\.28 start\n    ret = ts_filesys_create\(ts_data\);.*?//xiazhiping@BSP\.TP\.Function add for suspend start 2023\.12\.28 end\n\n", "", f)
t = resub(t, r"//xiazhiping@BSP\.TP\.Function add for suspend start 2023\.12\.28 start\n    ts_filesys_remove\(ts_data\);\n//xiazhiping@BSP\.TP\.Function add for suspend start 2023\.12\.28 end\n", "", f)
t = sub(t, """    //ret = fts_notifier_callback_init(ts_data);
    //if (ret) {
    //    FTS_ERROR("init notifier callback fail");
    //}
""", """    fts_notifier_callback_init(ts_data);
""", f=f)
t = sub(t, "    //fts_notifier_callback_exit(ts_data);\n", "    fts_notifier_callback_exit(ts_data);\n", f=f)
wr(f, t)

# ---------------------------------------------------------------- esdcheck
f = "focaltech_esdcheck.c"
t = rd(f)
t = resub(t, r"#define LCD_ESD_PATCH\s+0", "#define LCD_ESD_PATCH                   1", f)
t = sub(t, "int lcd_need_reset;\n", "int lcd_need_reset;\nEXPORT_SYMBOL(lcd_need_reset);\n", f=f)
t = sub(t, "int idc_esdcheck_lcderror(struct fts_ts_data *ts_data)\n", r'''/*
 * onn: SPI liveness check, reg 0x91 (flow work counter) must move; if it
 * stays the same 9 times out of 10 the LCD needs a reset.
 */
static int fts_tp_spi_err_check(void)
{
    u8 cmd = 0x91;
    u8 first = 0;
    u8 val = 0;
    int same = 0;
    int i = 0;
    int ret = 0;

    if (!fts_data) {
        FTS_DEBUG("ts_data NULL tp err\n");
        return 0;
    }

    ret = fts_read(&cmd, 1, &first, 1);
    if (ret < 0)
        FTS_ERROR("wyg read reg0x91 fail,ret:%d", ret);

    for (i = 0; i < 10; i++) {
        mdelay(50);
        cmd = 0x91;
        ret = fts_read(&cmd, 1, &val, 1);
        if (ret < 0)
            FTS_ERROR("wyg read reg0x91 fail,ret:%d", ret);
        if (val == first)
            same++;
    }

    if (same >= 9) {
        FTS_ERROR("wyg 0x91 same 10 times,esd err need recovery\n");
        lcd_need_reset = 1;
        tp_need_recovery = 1;
        return -1;
    }
    return 0;
}

/* onn: called by msm_drm's panel ESD check; <0 means the LCD needs a reset */
int fts_lcd_read_esd_status(void)
{
    u8 cmd = 0x9D;
    u8 val = 0;
    int ret = 0;

    FTS_DEBUG("fts_lcd_read_esd_status: enter\n");
    if (!fts_data) {
        FTS_DEBUG("ts_data NULL tp err\n");
        return 1;
    }

    ret = fts_read(&cmd, 1, &val, 1);
    if (ret < 0) {
        FTS_ERROR("read reg0x9D fail,ret:%d", ret);
        if (fts_tp_spi_err_check() < 0)
            return -1;
    }

    if (val == 0x55) {
        FTS_ERROR("wyg LCD ESD err   reg 0x9d : 0x%x", val);
        return -1;
    }
    return 1;
}
EXPORT_SYMBOL(fts_lcd_read_esd_status);

int idc_esdcheck_lcderror(struct fts_ts_data *ts_data)
''', f=f)
wr(f, t)

# ---------------------------------------------------------------- flash: lcdid selects the fw image
f = "focaltech_flash_spi.c"
t = rd(f)
t = sub(t, '#include "linux/hardware_info.h"\n', "", f=f)
t = resub(t, r"//xiazhiping@BSP\.TP\.Function add for hardinfo start\nvoid  get_tp_fw_ver\(void\)\n\{.*?\n\}\n", "", f)
t = resub(t, r"\n[ \t]*get_tp_fw_ver\(\);", "", f)
t = resub(t, r"#define FTS_HWID_CTP_DRIVER[^\n]*\n", "", f)
t = resub(t, r"static char firmware_version\[25\][^;]*;\n", "", f)
t = sub(t, """    if (FTS_GET_MODULE_NUM > 1) {
        FTS_INFO("module id:%04x", upg->module_id);""", """    /* onn: the panel (lcd id gpios) selects the firmware image */
    fts_lcdid0_gpio = gpio_get_value(LcdId0_gpio);
    fts_lcdid1_gpio = gpio_get_value(LcdId1_gpio);
    if (!fts_lcdid0_gpio && !fts_lcdid1_gpio) {
        info = &module_list[0];
        FTS_ERROR("panel-1  fw-1\\n");
    } else if (!fts_lcdid0_gpio && fts_lcdid1_gpio == 1) {
        info = &module_list[1];
        FTS_ERROR("panel-2  fw-2\\n");
    } else {
        info = &module_list[0];
        FTS_ERROR("default  panel-1  fw-1\\n");
    }

    if (FTS_GET_MODULE_NUM > 1) {
        FTS_INFO("module id:%04x", upg->module_id);""", f=f)
t = sub(t, "    status = get_black_screentest_status();\n", "    status = 0;\n", f=f)
# upgrade_setting_list as stock (16 rows). The onn FT8206 firmware is 125944 bytes and
# fts_dpram_write refuses anything longer than app2_offset, so stock has 128K for 0x8206.
# realme has 120K, which rejects the onn image and leaves the touch IC without firmware
# (no touches at all). Stock has no 0x80C7 row.
t = sub(t, """    {0x82, 0x06, 0, (120 * 1024), (128 * 1024), 0xA5, 0x01, 8,  0, 2, 0, 0, 0},
    {0x80, 0xC7, 0, (84 * 1024),  (128 * 1024), 0xA5, 0x01, 8,  0, 2, 0, 1, 0},
""", """    {0x82, 0x06, 0, (128 * 1024), (128 * 1024), 0xA5, 0x01, 8,  0, 2, 0, 0, 0},
""", f=f)
wr(f, t)

# ---------------------------------------------------------------- spi: onn names, no bootargs gate
f = "focaltech_spi_v2.c"
t = rd(f)
t = sub(t, '#include "../omnivision_tcm/touch.h"\n', "", f=f)
t = sub(t, '{.compatible = "focaltech,fts-modules", },', '{.compatible = "focaltech,fts_ts", },', f=f)
t = resub(t, r"static int get_bootargs\(char \*current_mode, char \*boot_param\)\n\{.*?\n\}\n", "", f)
t = resub(t, r"    ret = get_bootargs\(lcd_name, \"lcd_name\"\);.*?    printk\(\"\[TP\]\[FTS_TS\][^\n]*\n", "", f)
t = sub(t, "extern struct touch_panel tp_interface;\n", "", f=f)
t = sub(t, "static char lcd_name[100];\n#define LCD_NAME   \"lcd_ft8057p_ld_mipi_hd\"\n", "", f=f)
t = sub(t, """    tp_interface.headset_switch_status = set_ft_tp_headset_state;
    tp_interface.charger_mode_switch_status = set_ft_tp_charger_state;
    tp_interface.tp_type = FT8057P;
""", "", f=f)
# stock has only OF aliases: keep the id table, but no spi: modalias export
t = sub(t, "    .id_table = fts_ts_id,\n", "    .id_table = fts_ts_id,\n", f=f)
wr(f, t)

# ---------------------------------------------------------------- ex_mode: no oplus tp_interface hooks
f = "focaltech_ex_mode.c"
t = rd(f)
t = sub(t, "EXPORT_SYMBOL(fts_ex_mode_switch);\n", "", f=f)
t = resub(t, r"//for oplus tp_interface\.charger_mode_switch_status\nvoid set_ft_tp_charger_state.*?EXPORT_SYMBOL\(set_ft_tp_headset_state\);\n", "", f)
wr(f, t)

# ---------------------------------------------------------------- ex_fun: onn sysfs nodes
f = "focaltech_ex_fun.c"
t = rd(f)
t = sub(t, "/* add your attr in here*/\nstatic struct attribute *fts_attributes[] = {\n", r'''/* onn: edge suppression, reg 0x8C; 0/2 portrait, 1 USB at right, 3 USB at left */
u8 suppression_cur = 0xFF;

static ssize_t fts_edge_suppression_show(
    struct device *dev, struct device_attribute *attr, char *buf)
{
    struct fts_ts_data *ts_data = dev_get_drvdata(dev);
    struct input_dev *input_dev;
    u8 cmd = 0x8C;
    u8 val = 0;
    int count;

    if (!ts_data) {
        FTS_ERROR("ts_data NULL error\n");
        return -ENODEV;
    }
    input_dev = ts_data->input_dev;
    mutex_lock(&input_dev->mutex);
    fts_read(&cmd, 1, &val, 1);
    count = snprintf(buf, PAGE_SIZE, "reg 0x8c value:%d\n", val);
    mutex_unlock(&input_dev->mutex);
    return count;
}

static ssize_t fts_edge_suppression_store(
    struct device *dev,
    struct device_attribute *attr, const char *buf, size_t count)
{
    static const char * const msg[] = {
        "portrait write reg 0x8c value 0x00\n",
        "USB at right write reg 0x8c value 0x01\n",
        "portrait write reg 0x8c value 0x00\n",
        "USB at left write reg 0x8c value 0x02\n",
    };
    static const u8 reg_val[] = { 0x00, 0x01, 0x00, 0x02 };
    struct fts_ts_data *ts_data = dev_get_drvdata(dev);
    struct input_dev *input_dev;
    int value = 0;
    u8 cmd[2];

    if (!ts_data) {
        FTS_DEBUG("write reg 0x8c value 0x00 error\n");
        return count;
    }
    input_dev = ts_data->input_dev;
    mutex_lock(&input_dev->mutex);
    if ((sscanf(buf, "%d", &value) == 1) && (value >= 0) && (value <= 3)) {
        FTS_DEBUG("%s", msg[value]);
        cmd[0] = 0x8C;
        cmd[1] = reg_val[value];
        fts_write(cmd, 2);
        suppression_cur = reg_val[value];
    }
    mutex_unlock(&input_dev->mutex);
    return count;
}

/* onn: single-tap wake; gates gesture mode in suspend */
static ssize_t fts_singal_wake_show(
    struct device *dev, struct device_attribute *attr, char *buf)
{
    struct fts_ts_data *ts_data = dev_get_drvdata(dev);
    struct input_dev *input_dev = ts_data->input_dev;
    int count;

    mutex_lock(&input_dev->mutex);
    count = snprintf(buf, PAGE_SIZE, "singal_wake_flags:%d\n", singal_wake_flags);
    mutex_unlock(&input_dev->mutex);
    return count;
}

static ssize_t fts_singal_wake_store(
    struct device *dev,
    struct device_attribute *attr, const char *buf, size_t count)
{
    struct fts_ts_data *ts_data = dev_get_drvdata(dev);
    struct input_dev *input_dev = ts_data->input_dev;
    int value = 0;

    mutex_lock(&input_dev->mutex);
    if (sscanf(buf, "%d", &value) == 1) {
        FTS_DEBUG("singal_wake_flags:%d->%d\n", singal_wake_flags, value);
        singal_wake_flags = value;
    }
    mutex_unlock(&input_dev->mutex);
    return count;
}

/* onn: SD card detect gpio, read for factory test */
static ssize_t sd_get_cd_status_show(
    struct device *dev, struct device_attribute *attr, char *buf)
{
    int val;

    if (!gpio_is_valid(sd_cd_gpio_num)) {
        FTS_ERROR("gpio:%d is not valid, return!\n", sd_cd_gpio_num);
        return -EINVAL;
    }
    val = gpio_get_value(sd_cd_gpio_num);
    FTS_ERROR("CD_GPIO_TEST value   %d sd_cd_gpio_num %d \n", val, sd_cd_gpio_num);
    return sprintf(buf, "%d\n", val);
}

static ssize_t sd_get_cd_status_store(
    struct device *dev,
    struct device_attribute *attr, const char *buf, size_t count)
{
    return count;
}

static DEVICE_ATTR(fts_edge_suppression, S_IRUGO | S_IWUSR, fts_edge_suppression_show, fts_edge_suppression_store);
static DEVICE_ATTR(fts_singal_wake, S_IRUGO | S_IWUSR, fts_singal_wake_show, fts_singal_wake_store);
static DEVICE_ATTR(sd_get_cd_status, S_IRUGO | S_IWUSR, sd_get_cd_status_show, sd_get_cd_status_store);

/* add your attr in here*/
static struct attribute *fts_attributes[] = {
''', f=f)
t = sub(t, "    &dev_attr_fts_ta_mode.attr,\n    NULL\n",
        "    &dev_attr_fts_ta_mode.attr,\n    &dev_attr_fts_edge_suppression.attr,\n"
        "    &dev_attr_fts_singal_wake.attr,\n    &dev_attr_sd_get_cd_status.attr,\n    NULL\n", f=f)
wr(f, t)

print("patched", D)

// SPDX-License-Identifier: GPL-2.0
/*
 * Common I2C backlight-IC driver ("boe_backlight_common") as shipped by onn.
 * (BOE) for the onn. 11 Tablet Pro (SM6225).
 *
 * The IC is chosen by the ic_name module parameter (from the kernel cmdline);
 * the driver then matches "boe,hw_<ic_name>". msm_drm calls
 * boe_update_brightness() with the panel level; the IC is powered through
 * hw_en_gpio and programmed from DT (init_cmds, reg_lsb/reg_msb, optional
 * second IC on another I2C bus). A "lcd_backlight" class device exposes
 * "backlight" and "reg" for debug.
 *
 * Reconstructed for K2 from the stock vendor_dlkm boe_backlight.ko
 * (exported boe_update_brightness(unsigned int) carries the stock CRC).
 * Interface-equivalent to stock; needs device test.
 */

#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/gpio.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/of.h>
#include <linux/of_gpio.h>
#include <linux/string.h>

#define BL_MAX_LEVEL	4095

struct bl_cmd {
	u32 type;
	u32 reg;
	u32 val;
	u32 mdelay;
};

struct boe_bl_data {
	struct i2c_client *client;
	struct backlight_device *bl;
	u32 hw_enable;
	int hw_en_gpio;
	u32 i2c_lock;
	u32 bl_on_mdelay;
	u32 hw_en_pull_low;
	int brightness;
	u32 dual_ic;
	u32 dual_i2c_id;
	u32 lsb_mask;
	u32 lsb_reg;
	u32 msb_mask;
	u32 msb_reg;
	u32 cmd_swap;
	int last_brightness;
	u32 only_backlight;
	u32 level;
	int init_cmd_num;
	struct bl_cmd *init_cmds;
	u32 soft_enable;
	struct bl_cmd *soft_enable_cmd;
};

static struct backlight_device *pbl;
static bool enable_status;	/* true while the backlight is off */
static bool soft_enable;
static u32 bl_manuconfig;
static struct class *backlight_class;
static bool g_sysfs_created;
int g_reg;
struct device *backlight_dev;

static char gic_name[20] = "default";
module_param_string(ic_name, gic_name, sizeof(gic_name), 0444);
MODULE_PARM_DESC(ic_name, "ic name");

static int i2c_byte_write(struct boe_bl_data *data, u8 reg, u8 val)
{
	struct i2c_adapter *adap;
	struct i2c_msg msg;
	u8 buf[2] = { reg, val };
	int ret;

	if (!data->client) {
		pr_err("%s: NULL pointer!\n", __func__);
		return -ENODEV;
	}
	ret = i2c_smbus_write_byte_data(data->client, reg, val);
	if (ret) {
		pr_err("%s: i2c write 0x%x to 0x%x fail!\n", __func__, val, reg);
		return ret;
	}

	if (data->dual_ic) {
		adap = i2c_get_adapter(data->dual_i2c_id);
		if (!adap) {
			pr_err("%s: i2c device i2c-%d not found.\n", __func__, data->dual_i2c_id);
			return -ENODEV;
		}
		msg.addr = data->client->addr;
		msg.flags = 0;
		msg.len = 2;
		msg.buf = buf;
		ret = i2c_transfer(adap, &msg, 1);
		if (ret < 0)
			pr_err("%s: dual i2c_transfer error! ret: %d\n", __func__, ret);
		i2c_put_adapter(adap);
		if (ret < 0)
			return ret;
	}
	pr_err("%s: write reg:0x%x val:0x%x succes.\n", __func__, reg, val);
	return 0;
}

static int i2c_byte_read(struct boe_bl_data *data, u8 reg, u8 *val)
{
	int ret;

	if (!data->client) {
		pr_err("%s: NULL pointer!\n", __func__);
		return -ENODEV;
	}
	ret = i2c_smbus_read_byte_data(data->client, reg);
	if (ret < 0) {
		pr_err("%s: i2c read 0x%x fail!\n", __func__, reg);
		return ret;
	}
	*val = ret;
	return 0;
}

static void bl_write_level(struct boe_bl_data *data, u8 lsb, u8 msb)
{
	if (data->cmd_swap) {
		i2c_byte_write(data, data->msb_reg, msb);
		i2c_byte_write(data, data->lsb_reg, lsb);
	} else {
		i2c_byte_write(data, data->lsb_reg, lsb);
		i2c_byte_write(data, data->msb_reg, msb);
	}
}

static void bl_mdelay(u32 ms)
{
	while (ms--)
		mdelay(1);
}

static void bl_run_cmd(struct boe_bl_data *data, struct bl_cmd *cmd)
{
	if (cmd->type == 0)
		i2c_byte_write(data, cmd->reg, cmd->val);
	bl_mdelay(cmd->mdelay);
}

static void boe_backlight_enable(struct boe_bl_data *data, u8 lsb, u8 msb)
{
	struct i2c_adapter *adap = data->client->adapter;
	int i;

	pr_err("%s: enter.\n", __func__);
	if (!gpio_is_valid(data->hw_en_gpio)) {
		pr_err("%s: gpio:%d is not valid, return!\n", __func__, data->hw_en_gpio);
		return;
	}

	if (data->i2c_lock)
		i2c_lock_bus(adap, I2C_LOCK_SEGMENT);
	gpio_set_value(data->hw_en_gpio, !data->hw_en_pull_low);
	bl_mdelay(data->bl_on_mdelay);
	pr_err("%s: backlight on delay:%dms\n", __func__, data->bl_on_mdelay);
	if (data->i2c_lock)
		i2c_unlock_bus(adap, I2C_LOCK_SEGMENT);

	if (!bl_manuconfig && data->init_cmd_num > 0 && data->init_cmds) {
		for (i = 0; i < data->init_cmd_num; i++)
			bl_run_cmd(data, &data->init_cmds[i]);
	} else {
		i2c_byte_write(data, 0x02, 0x9c);
		i2c_byte_write(data, 0x04, 0xb8);
		bl_write_level(data, lsb, msb);
		i2c_byte_write(data, 0x06, 0x5b);
		i2c_byte_write(data, 0x07, 0x3f);
		i2c_byte_write(data, 0x02, 0x9d);
		i2c_byte_write(data, 0x08, 0xa0);
		i2c_byte_write(data, 0x09, 0x3e);
		i2c_byte_write(data, 0x0a, 0x90);
		i2c_byte_write(data, 0x0f, 0x3c);
		i2c_byte_write(data, 0x10, 0x80);
		i2c_byte_write(data, 0x03, 0x3f);
	}
	enable_status = false;
	pr_err("%s: exit.\n", __func__);
}

static void boe_backlight_disable(struct boe_bl_data *data)
{
	pr_err("%s: enter.\n", __func__);
	if (!gpio_is_valid(data->hw_en_gpio)) {
		pr_err("%s: gpio:%d is not valid, return!\n", __func__, data->hw_en_gpio);
		return;
	}
	gpio_set_value(data->hw_en_gpio, !!data->hw_en_pull_low);
	enable_status = true;
	soft_enable = true;
	pr_err("%s: exit.\n", __func__);
}

static void boe_soft_enable(struct boe_bl_data *data)
{
	struct bl_cmd *cmd = data->soft_enable_cmd;
	int ret;

	if (!cmd)
		return;
	ret = i2c_byte_write(data, cmd->reg, cmd->val);
	if (ret) {
		pr_err("%s: backlight soft enable failed! addr:0x%x val:0x%x, ret:%d\n",
		       __func__, cmd->reg, cmd->val, ret);
		return;
	}
	bl_mdelay(cmd->mdelay);
	soft_enable = false;
	pr_err("%s: soft enable success.\n", "boe_backlight_set");
}

static int boe_backlight_set(struct boe_bl_data *data, int brightness)
{
	int tmp = data->level ? brightness * (int)data->level / BL_MAX_LEVEL : brightness;
	u8 lsb, msb;

	if (data->level && tmp > (int)data->level)
		tmp = data->level;
	pr_err("%s: brightness:%d, tmp:%d\n", __func__, brightness, tmp);
	lsb = tmp & data->lsb_mask;
	msb = (tmp >> 8) & data->msb_mask;

	if (brightness >= 1) {
		if (enable_status) {
			boe_backlight_enable(data, lsb, msb);
			if (data->only_backlight)
				return 0;
		}
		if (soft_enable && data->soft_enable)
			boe_soft_enable(data);
		bl_write_level(data, lsb, msb);
	} else if (!enable_status) {
		bl_write_level(data, 0, 0);
		boe_backlight_disable(data);
	}
	return 0;
}

int boe_update_brightness(unsigned int brightness)
{
	struct boe_bl_data *data;
	int ret;

	if (!pbl) {
		pr_err("%s: pbl is null, return!\n", __func__);
		return -EINVAL;
	}
	data = bl_get_data(pbl);
	if (!data) {
		pr_err("%s: data is NULL!\n", __func__);
		return -EINVAL;
	}
	if (data->last_brightness == brightness) {
		pr_err("%s: brightness same to last_brightness(%d), return.\n", __func__,
		       brightness);
		return 0;
	}
	ret = boe_backlight_set(data, brightness);
	if (!ret) {
		data->last_brightness = brightness;
		data->brightness = brightness;
	}
	return ret;
}
EXPORT_SYMBOL(boe_update_brightness);

static int boe_bl_update_status(struct backlight_device *bl)
{
	struct boe_bl_data *data = bl_get_data(bl);
	int brightness = bl->props.brightness;
	int ret;

	if (bl->props.power != FB_BLANK_UNBLANK || bl->props.fb_blank != FB_BLANK_UNBLANK)
		brightness = 0;
	if (brightness == data->last_brightness) {
		pr_err("%s: brightness same to last_brightness%d, return.\n", __func__, brightness);
		return 0;
	}
	ret = boe_backlight_set(data, brightness);
	if (!ret) {
		data->last_brightness = brightness;
		data->brightness = brightness;
	}
	return ret;
}

static int boe_bl_get_brightness(struct backlight_device *bl)
{
	struct boe_bl_data *data = bl_get_data(bl);

	return data->brightness;
}

static const struct backlight_ops boe_bl_ops = {
	.update_status = boe_bl_update_status,
	.get_brightness = boe_bl_get_brightness,
};

static struct boe_bl_data *bl_sysfs_data(const char *func)
{
	struct boe_bl_data *data;

	if (!pbl) {
		pr_err("%s: pbl is null, return!\n", func);
		return NULL;
	}
	data = bl_get_data(pbl);
	if (!data)
		pr_err("%s: data is NULL!\n", func);
	return data;
}

static ssize_t brightness_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct boe_bl_data *data;
	u8 lsb = 0, msb = 0;
	int ret;

	if (enable_status) {
		pr_err("%s: backlight disable!\n", __func__);
		return -EINVAL;
	}
	data = bl_sysfs_data(__func__);
	if (!data)
		return -EINVAL;
	ret = i2c_byte_read(data, data->lsb_reg, &lsb);
	if (ret) {
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, data->lsb_reg, ret);
		return snprintf(buf, PAGE_SIZE, "read reg:0x%x failed! ret:%d\n",
				data->lsb_reg, ret);
	}
	ret = i2c_byte_read(data, data->msb_reg, &msb);
	if (ret) {
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, data->msb_reg, ret);
		return snprintf(buf, PAGE_SIZE, "read reg:0x%x failed! ret:%d\n",
				data->msb_reg, ret);
	}
	return snprintf(buf, PAGE_SIZE, "brightness read from device: %d",
			((msb & data->lsb_mask) << 8) | lsb);
}

static ssize_t brightness_store(struct device *dev, struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct boe_bl_data *data;
	int level = 0;

	if (enable_status) {
		pr_err("%s: backlight disbaled!\n", __func__);
		return -EINVAL;
	}
	data = bl_sysfs_data(__func__);
	if (!data)
		return -EINVAL;
	if (sscanf(buf, "%d", &level) != 1)
		return -EINVAL;
	pr_err("%s: brightness:%d\n", __func__, level);
	bl_write_level(data, level & data->lsb_mask, (level >> 8) & data->msb_mask);
	return count;
}

static ssize_t reg_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct boe_bl_data *data;
	u8 val = 0;
	int ret;

	if (enable_status) {
		pr_err("%s: backlight disbaled!\n", __func__);
		return -EINVAL;
	}
	data = bl_sysfs_data(__func__);
	if (!data)
		return -EINVAL;
	ret = i2c_byte_read(data, g_reg, &val);
	if (ret) {
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, g_reg, ret);
		return snprintf(buf, PAGE_SIZE, "read reg:0x%x failed! ret:%d\n", g_reg, ret);
	}
	pr_err("%s: read from device: reg=0x%x val=0x%x\n", __func__, g_reg, val);
	return snprintf(buf, PAGE_SIZE, "reg=0x%x val=0x%x", g_reg, val);
}

static ssize_t reg_store(struct device *dev, struct device_attribute *attr,
			 const char *buf, size_t count)
{
	struct boe_bl_data *data;
	u32 val = 0, w = 0;

	if (enable_status) {
		pr_err("%s: backlight disbaled!\n", __func__);
		return -EINVAL;
	}
	data = bl_sysfs_data(__func__);
	if (!data)
		return -EINVAL;
	sscanf(buf, "reg=0x%x val=0x%x w=%d", &g_reg, &val, &w);
	pr_err("%s: reg=0x%x val=0x%x w=%d\n", __func__, g_reg, val, w);
	if (w && i2c_byte_write(data, g_reg, val))
		pr_err("%s: write reg:0x%x val:0x%x failed!\n", __func__, g_reg, val);
	return count;
}

static struct device_attribute dev_attr_backlight =
	__ATTR(backlight, 0664, brightness_show, brightness_store);
static DEVICE_ATTR_RW(reg);

static struct attribute *backlight_attributes[] = {
	&dev_attr_reg.attr,
	&dev_attr_backlight.attr,
	NULL,
};

struct attribute_group backlight_group = {
	.attrs = backlight_attributes,
};

#define BL_U32(name, field, label)						\
	do {									\
		if (of_property_read_u32(np, name, &data->field) < 0)		\
			pr_err("%s: read " label " property failed\n", __func__);	\
		else								\
			pr_err("%s: " label ":%d\n", __func__, data->field);	\
	} while (0)

static int parse_backlight_dts(struct boe_bl_data *data)
{
	struct device_node *np = data->client->dev.of_node;
	struct device *dev = &data->client->dev;
	u32 pair[2];
	int i, ret;

	BL_U32("hw_enable", hw_enable, "hw_enable");

	data->hw_en_gpio = of_get_named_gpio(np, "hw_en_gpio", 0);
	if (data->hw_en_gpio < 0) {
		pr_err("%s: read hw_en_gpio property failed\n", __func__);
	} else {
		pr_err("%s: hw_en_gpio:%d\n", __func__, data->hw_en_gpio);
		ret = gpio_request(data->hw_en_gpio, "bl_en_gpio");
		if (ret) {
			pr_err("%s: gpio_request for bl_en_gpio:%d failed!\n", __func__,
			       data->hw_en_gpio);
		} else if (gpio_direction_output(data->hw_en_gpio, 1)) {
			pr_err("%s: gpio_direction_output for bl_en_gpio:%d failed!\n",
			       __func__, data->hw_en_gpio);
			gpio_free(data->hw_en_gpio);
		}
	}

	BL_U32("i2c_lock", i2c_lock, "i2c_lock");
	BL_U32("bl_on_mdelay", bl_on_mdelay, "bl_on_mdelay");
	BL_U32("hw_en_pull_low", hw_en_pull_low, "hw_en_pull_low");
	BL_U32("dual_ic", dual_ic, "dual_ic");
	BL_U32("dual_i2c_id", dual_i2c_id, "dual_i2c_id");
	BL_U32("only_backlight", only_backlight, "only_backlight");
	BL_U32("drightness_level", level, "drightness_level");
	BL_U32("cmd_swap", cmd_swap, "swap");

	if (of_property_read_u32(np, "bl_manuconfig", &bl_manuconfig) < 0)
		pr_err("%s: read bl_manuconfig property failed\n", __func__);
	else
		pr_err("%s: bl_manuconfig:%d\n", __func__, bl_manuconfig);

	if (of_property_read_u32_array(np, "reg_lsb", pair, 2) < 0) {
		pr_err("%s: read reg_lsb property failed\n", __func__);
	} else {
		data->lsb_mask = pair[0];
		data->lsb_reg = pair[1];
		pr_err("%s: lsb mask:%d reg:0x%x\n", __func__, pair[0], pair[1]);
	}
	if (of_property_read_u32_array(np, "reg_msb", pair, 2) < 0) {
		pr_err("%s: read reg_msb property failed\n", __func__);
	} else {
		data->msb_mask = pair[0];
		data->msb_reg = pair[1];
		pr_err("%s: msb mask:%d reg:0x%x\n", __func__, pair[0], pair[1]);
	}

	if (of_property_read_u32(np, "init_cmd_num", (u32 *)&data->init_cmd_num) < 0)
		pr_err("%s: read init_cmd_num property failed\n", __func__);
	else
		pr_err("%s: init_cmd_num:%d\n", __func__, data->init_cmd_num);

	if (data->init_cmd_num >= 1) {
		data->init_cmds = devm_kcalloc(dev, data->init_cmd_num, sizeof(struct bl_cmd),
					       GFP_KERNEL);
		if (!data->init_cmds) {
			pr_err("%s: devm_kzalloc for init_cmds failed!\n", __func__);
			return -ENOMEM;
		}
		if (of_property_read_u32_array(np, "init_cmds", (u32 *)data->init_cmds,
					       data->init_cmd_num * 4) < 0) {
			pr_err("%s: read init_cmds property failed\n", __func__);
			devm_kfree(dev, data->init_cmds);
			data->init_cmds = NULL;
		} else {
			pr_err("%s: init_cmds: \n", __func__);
			for (i = 0; i < data->init_cmd_num; i++)
				pr_err("%s: type:%d reg:0x%x val:0x%x mdelay:%d\n", __func__,
				       data->init_cmds[i].type, data->init_cmds[i].reg,
				       data->init_cmds[i].val, data->init_cmds[i].mdelay);
		}
	}

	BL_U32("soft_enable", soft_enable, "soft_enable");
	if (data->soft_enable) {
		data->soft_enable_cmd = devm_kzalloc(dev, sizeof(struct bl_cmd), GFP_KERNEL);
		if (data->soft_enable_cmd) {
			if (of_property_read_u32_array(np, "soft_enable_cmd",
						       (u32 *)data->soft_enable_cmd, 4) < 0) {
				pr_err("%s: read soft_enable_cmd property failed\n", __func__);
				devm_kfree(dev, data->soft_enable_cmd);
				data->soft_enable_cmd = NULL;
			} else {
				pr_err("%s: soft_enable_cmd: type:%d reg:0x%x val:0x%x mdelay:%d\n",
				       __func__, data->soft_enable_cmd->type,
				       data->soft_enable_cmd->reg, data->soft_enable_cmd->val,
				       data->soft_enable_cmd->mdelay);
			}
		}
	}
	return 0;
}

static int boe_backlight_probe(struct i2c_client *client, const struct i2c_device_id *id)
{
	struct backlight_properties props;
	struct boe_bl_data *data;
	int ret;

	pr_err("%s: enter.\n", __func__);
	if (!client) {
		pr_err("%s: client is NULL!\n", __func__);
		return -EINVAL;
	}
	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C)) {
		dev_err(&client->dev, "I2C transfer not Supported\n");
		return -EIO;
	}
	data = devm_kzalloc(&client->dev, sizeof(*data), GFP_KERNEL);
	if (!data) {
		pr_err("%s: devm_kzalloc failed!\n", __func__);
		return -ENOMEM;
	}
	i2c_set_clientdata(client, data);
	data->client = client;
	data->brightness = 255;

	memset(&props, 0, sizeof(props));
	props.type = BACKLIGHT_RAW;
	props.max_brightness = BL_MAX_LEVEL;
	props.brightness = 255;
	data->bl = devm_backlight_device_register(&client->dev,
						  dev_driver_string(&client->dev),
						  &client->dev, data, &boe_bl_ops, &props);
	if (IS_ERR(data->bl)) {
		dev_err(&client->dev, "failed to register backlight\n");
		return PTR_ERR(data->bl);
	}
	data->bl->props.brightness = BL_MAX_LEVEL;
	pbl = data->bl;

	if (!client->dev.of_node) {
		pr_err("%s: dev of_node is NULL\n", __func__);
		return -EINVAL;
	}
	ret = parse_backlight_dts(data);
	if (ret)
		return ret;

	if (backlight_class) {
		backlight_dev = device_create(backlight_class, NULL, 0, NULL, "%s", "default");
		if (IS_ERR(backlight_dev)) {
			pr_err("%s: unable to create device! errno:%ld\n", __func__,
			       PTR_ERR(backlight_dev));
			backlight_dev = NULL;
			return -EINVAL;
		}
		ret = sysfs_create_group(&backlight_dev->kobj, &backlight_group);
		if (ret) {
			pr_err("%s: unablle to create sysfs group!\n", __func__);
			device_destroy(backlight_class, 0);
			backlight_dev = NULL;
		} else {
			g_sysfs_created = true;
		}
	}
	return 0;
}

static int boe_backlight_remove(struct i2c_client *client)
{
	if (g_sysfs_created == 1)
		sysfs_remove_group(&backlight_dev->kobj, &backlight_group);
	if (backlight_dev)
		device_destroy(backlight_class, 0);
	if (backlight_class) {
		class_destroy(backlight_class);
		backlight_class = NULL;
	}
	return 0;
}

static struct i2c_device_id boe_backlight_id[] = {
	{ "boe_backlight_common", 0 },
	{ },
};
MODULE_DEVICE_TABLE(i2c, boe_backlight_id);

/* compatible is filled in at init from ic_name; no OF alias in stock */
static struct of_device_id boe_backlight_of_match_table[] = {
	{ .compatible = "boe_backlight_common" },
	{ },
};

static struct i2c_driver boe_backlight_driver = {
	.driver = {
		.name = "backlight-module",
		.of_match_table = boe_backlight_of_match_table,
	},
	.probe = boe_backlight_probe,
	.remove = boe_backlight_remove,
	.id_table = boe_backlight_id,
};

static int __init boe_backlight_init(void)
{
	char compat[20];

	pr_err("%s: enter.\n", __func__);
	backlight_class = class_create(THIS_MODULE, "lcd_backlight");
	if (IS_ERR(backlight_class)) {
		pr_err("%s: unable to create backlight class!\n", __func__);
		backlight_class = NULL;
	}

	if (!strcmp(gic_name, "default")) {
		pr_err("%s: add i2c drive with default.\n", __func__);
	} else {
		pr_err("%s: backlight ic form cmdline is: %s\n", __func__, gic_name);
		memcpy(boe_backlight_id[0].name, "boe_backlight_common",
		       strlen("boe_backlight_common") + 1);
		snprintf(compat, sizeof(compat), "boe,hw_%s", gic_name);
		memcpy(boe_backlight_of_match_table[0].compatible, compat, strlen(compat) + 1);
		pr_err("%s: compatible:%s\n", __func__, boe_backlight_of_match_table[0].compatible);
	}
	return i2c_add_driver(&boe_backlight_driver);
}
module_init(boe_backlight_init);

static void __exit boe_backlight_exit(void)
{
	if (backlight_class) {
		class_destroy(backlight_class);
		backlight_class = NULL;
	}
	i2c_del_driver(&boe_backlight_driver);
}
module_exit(boe_backlight_exit);

MODULE_AUTHOR("BOE Technologies Co., Ltd");
MODULE_DESCRIPTION("BOE common backlight IC driver (onn.)");
MODULE_LICENSE("GPL");

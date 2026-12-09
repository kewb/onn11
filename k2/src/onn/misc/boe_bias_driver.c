// SPDX-License-Identifier: GPL-2.0
/*
 * LCD bias (VSP/VSN) driver for the LP6280S-class bias IC ("boe,hw_lp6280s")
 * as shipped by onn. (BOE) for the onn. 11 Tablet Pro (SM6225).
 *
 * msm_drm calls bias_set_power() around panel power on/off. The rails come up
 * through vsp/vsn enable GPIOs, then the output voltage registers are written
 * over I2C. A "lcd_bias" class device exposes "reg" and "voltage" for debug.
 *
 * Reconstructed for K2 from the stock vendor_dlkm boe_bias_driver.ko
 * (exported bias_set_power(int) carries the stock CRC).
 * Interface-equivalent to stock; needs device test.
 */

#include <linux/delay.h>
#include <linux/device.h>
#include <linux/gpio.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_gpio.h>

#define BIAS_VOUT_DEFAULT	0x14	/* 6.0V on the LP6280S register map */
#define BIAS_VOUT_NEX10001UB	0x15

struct bias_info {
	struct device *dev;
	struct i2c_client *client;
	int vsp_gpio;
	int vsp_on_mdelay;
	int vsn_gpio;
	int vsn_on_mdelay;
	u32 vsp_reg;
	u32 vsn_reg;
	u32 chip_id_reg;
	u32 chip_id;
	u32 max_current;
	u32 max_current_reg;
};

static struct bias_info *pbias_info;
static u32 nex10001ub_support;
static u32 is_support_aw37504;
static int g_test_reg;
static bool g_sysfs_created;
static struct class *gbias_class;
struct device *bias_dev;

static int i2c_write_byte(struct i2c_client *client, u8 reg, u8 val)
{
	int ret;

	if (!client) {
		pr_err("%s: NULL pointer!\n", __func__);
		return -ENODEV;
	}
	ret = i2c_smbus_write_byte_data(client, reg, val);
	if (ret)
		pr_err("%s: i2c write 0x%x to 0x%x fail!\n", __func__, val, reg);
	else
		pr_err("%s: write reg:0x%x val:0x%x succes.\n", __func__, reg, val);
	return ret;
}

static int i2c_read_byte(struct i2c_client *client, u8 reg, u8 *val)
{
	int ret;

	if (!client) {
		pr_err("%s: NULL pointer!\n", __func__);
		return -ENODEV;
	}
	ret = i2c_smbus_read_byte_data(client, reg);
	if (ret < 0) {
		pr_err("%s: i2c read 0x%x fail!\n", __func__, reg);
		return ret;
	}
	*val = ret;
	return 0;
}

static void bias_mdelay(int ms)
{
	while (ms-- > 0)
		mdelay(1);
}

static int bias_set_voltage(void)
{
	struct bias_info *b = pbias_info;
	u8 vout = nex10001ub_support ? BIAS_VOUT_NEX10001UB : BIAS_VOUT_DEFAULT;
	int ret;

	if (!b->client) {
		pr_err("%s: paremt inval!\n", __func__);
		return -EINVAL;
	}

	gpio_set_value(b->vsp_gpio, 1);
	usleep_range(500, 501);
	ret = i2c_write_byte(b->client, b->vsp_reg, vout);
	if (ret) {
		pr_err("%s: vsp set failed! reg:0x%x, vol:%d\n", __func__, b->vsp_reg, vout);
		return ret;
	}
	bias_mdelay(b->vsp_on_mdelay);

	gpio_set_value(b->vsn_gpio, 1);
	usleep_range(500, 501);
	ret = i2c_write_byte(b->client, b->vsn_reg, vout);
	if (ret) {
		pr_err("%s: vsn set failed! reg:0x%x, vol:%d\n", __func__, b->vsn_reg, vout);
		return ret;
	}
	bias_mdelay(b->vsn_on_mdelay);
	pr_err("%s: bias set success.\n", __func__);
	return 0;
}

int bias_set_power(int on)
{
	struct bias_info *b = pbias_info;
	int ret = 0;

	pr_err("%s: enter!\n", __func__);
	if (!b) {
		pr_err("%s: pbias_info is NULL!\n", __func__);
		return -EINVAL;
	}
	if (!gpio_is_valid(b->vsp_gpio) || !gpio_is_valid(b->vsn_gpio)) {
		pr_err("%s: gpio inval!\n", __func__);
		return -EINVAL;
	}

	if (!on) {
		gpio_set_value(b->vsn_gpio, 0);
		gpio_set_value(b->vsp_gpio, 0);
		mdelay(5);
	} else if (nex10001ub_support) {
		/* NEX10001UB: rails up first, then program both outputs */
		gpio_set_value(b->vsp_gpio, 1);
		bias_mdelay(b->vsp_on_mdelay);
		gpio_set_value(b->vsn_gpio, 1);
		bias_mdelay(b->vsn_on_mdelay);
		ret = bias_set_voltage();
	} else {
		ret = bias_set_voltage();
	}
	pr_err("%s: exit.\n", __func__);
	return ret;
}
EXPORT_SYMBOL(bias_set_power);

static int bias_voltage_read(u8 *vsp, u8 *vsn)
{
	int ret;

	if (!pbias_info) {
		pr_err("%s: pbias_info is NULL!\n", __func__);
		return -EINVAL;
	}
	ret = i2c_read_byte(pbias_info->client, pbias_info->vsp_reg, vsp);
	if (ret) {
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, pbias_info->vsp_reg, ret);
		return ret;
	}
	ret = i2c_read_byte(pbias_info->client, pbias_info->vsn_reg, vsn);
	if (ret)
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, pbias_info->vsn_reg, ret);
	return ret;
}

static ssize_t voltage_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	u8 vsp = 0, vsn = 0;
	int ret = bias_voltage_read(&vsp, &vsn);

	return snprintf(buf, PAGE_SIZE, "voltage read from device: vsp:0x%x vsn:0x%x,ret=%d",
			vsp, vsn, ret);
}

static ssize_t voltage_store(struct device *dev, struct device_attribute *attr,
			     const char *buf, size_t count)
{
	u32 vsp = 0, vsn = 0;

	if (!pbias_info) {
		pr_err("%s: pbias_info is NULL!\n", __func__);
		return -EINVAL;
	}
	if (sscanf(buf, "vsp=0x%x vsn=0x%x", &vsp, &vsn) != 2)
		return -EINVAL;
	pr_err("%s: vsp=0x%x vsn=0x%x\n", __func__, vsp, vsn);
	i2c_write_byte(pbias_info->client, pbias_info->vsp_reg, vsp);
	i2c_write_byte(pbias_info->client, pbias_info->vsn_reg, vsn);
	return count;
}

static ssize_t reg_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	u8 val = 0;
	int ret;

	if (!pbias_info) {
		pr_err("%s: pbias_info is NULL!\n", __func__);
		return -EINVAL;
	}
	ret = i2c_read_byte(pbias_info->client, g_test_reg, &val);
	if (ret) {
		pr_err("%s: read reg:0x%x failed! ret:%d\n", __func__, g_test_reg, ret);
		return snprintf(buf, PAGE_SIZE, "read reg:0x%x failed! ret:%d\n", g_test_reg, ret);
	}
	pr_err("%s: read from device: reg=0x%x val=0x%x\n", __func__, g_test_reg, val);
	return snprintf(buf, PAGE_SIZE, "reg=0x%x val=0x%x", g_test_reg, val);
}

static ssize_t reg_store(struct device *dev, struct device_attribute *attr,
			 const char *buf, size_t count)
{
	u32 val = 0, w = 0;
	int ret;

	if (!pbias_info) {
		pr_err("%s: pbias_info is NULL!\n", __func__);
		return -EINVAL;
	}
	ret = sscanf(buf, "reg=0x%x val=0x%x w=%d", &g_test_reg, &val, &w);
	pr_err("%s: reg=0x%x val=0x%x w=%d\n", __func__, g_test_reg, val, w);
	if (ret == 3 && w) {
		ret = i2c_write_byte(pbias_info->client, g_test_reg, val);
		if (ret)
			pr_err("%s: write reg:0x%x val:0x%x failed!\n", __func__, g_test_reg, val);
	}
	return count;
}

static DEVICE_ATTR_RW(reg);
static DEVICE_ATTR_RW(voltage);

static struct attribute *bias_attributes[] = {
	&dev_attr_reg.attr,
	&dev_attr_voltage.attr,
	NULL,
};

struct attribute_group bias_group = {
	.attrs = bias_attributes,
};

#define BIAS_U32(name, field)							\
	do {									\
		if (of_property_read_u32(np, name, &b->field) < 0)		\
			pr_err("%s: read " name " property failed\n", __func__);	\
		else								\
			pr_err("%s: " name ":%d\n", __func__, b->field);	\
	} while (0)

static int parse_bias_dts(struct bias_info *b)
{
	struct device_node *np = b->dev->of_node;
	int ret;

	b->vsp_gpio = of_get_named_gpio(np, "vsp_gpio", 0);
	if (b->vsp_gpio < 0) {
		pr_err("%s: read vsp_gpio property failed\n", __func__);
		return b->vsp_gpio;
	}
	pr_err("%s: vsp_gpio:%d\n", __func__, b->vsp_gpio);
	ret = gpio_request(b->vsp_gpio, "vsp_en_gpio");
	if (ret) {
		pr_err("%s: gpio_request for vsp_en_gpio:%d failed!\n", __func__, b->vsp_gpio);
		return ret;
	}
	ret = gpio_direction_output(b->vsp_gpio, 1);
	if (ret) {
		gpio_free(b->vsp_gpio);
		pr_err("%s: gpio_direction_output for vsp_en_gpio:%d failed!\n",
		       __func__, b->vsp_gpio);
		return ret;
	}
	BIAS_U32("vsp_on_mdelay", vsp_on_mdelay);

	b->vsn_gpio = of_get_named_gpio(np, "vsn_gpio", 0);
	if (b->vsn_gpio < 0) {
		pr_err("%s: read vsn_gpio property failed\n", __func__);
		return b->vsn_gpio;
	}
	pr_err("%s: vsn_gpio:%d\n", __func__, b->vsn_gpio);
	ret = gpio_request(b->vsn_gpio, "vsn_en_gpio");
	if (ret) {
		gpio_free(b->vsp_gpio);
		pr_err("%s: gpio_request for vsn_en_gpio:%d failed!\n", __func__, b->vsn_gpio);
		return ret;
	}
	ret = gpio_direction_output(b->vsn_gpio, 1);
	if (ret) {
		gpio_free(b->vsp_gpio);
		gpio_free(b->vsn_gpio);
		pr_err("%s: gpio_direction_output for vsn_en_gpio:%d failed!\n",
		       __func__, b->vsn_gpio);
		return ret;
	}
	BIAS_U32("vsn_on_mdelay", vsn_on_mdelay);
	BIAS_U32("vsp_reg", vsp_reg);
	BIAS_U32("vsn_reg", vsn_reg);
	BIAS_U32("chip_id_reg", chip_id_reg);
	BIAS_U32("chip_id", chip_id);
	BIAS_U32("max_current", max_current);
	BIAS_U32("max_current_reg", max_current_reg);

	if (of_property_read_u32(np, "aw37504_support", &is_support_aw37504) < 0)
		pr_err("%s: read aw37504_support property failed\n", __func__);
	else
		pr_err("%s: aw37504_support:%d\n", __func__, is_support_aw37504);
	if (of_property_read_u32(np, "nex10001ub_support", &nex10001ub_support) < 0)
		pr_err("%s: read nex10001ub_support property failed\n", __func__);
	else
		pr_err("%s: nex10001ub_support:%d\n", __func__, nex10001ub_support);
	return 0;
}

static int bias_chipid_check(struct bias_info *b)
{
	u8 id = 0;
	int ret;

	if (!b->client) {
		pr_err("%s: NULL pointer!\n", __func__);
		return -ENODEV;
	}
	if (!is_support_aw37504) {
		pr_err("%s: no need check,return.\n", __func__);
		return 0;
	}
	ret = i2c_read_byte(b->client, b->chip_id_reg, &id);
	if (ret) {
		pr_err("%s: read chipid failed! ret=%d\n", __func__, ret);
		return ret;
	}
	if (b->chip_id != id) {
		pr_err("%s: chip id not match! want:0x%x acturly:0x%x.\n", __func__,
		       b->chip_id, id);
		return -1;
	}
	pr_err("%s: bias device have found!\n", __func__);
	return 0;
}

static void bias_max_current_set(struct bias_info *b)
{
	if (!is_support_aw37504) {
		pr_err("%s: not support!\n", __func__);
		return;
	}
	if (i2c_write_byte(b->client, b->max_current_reg, b->max_current))
		pr_err("%s: write reg:0x%x val:0x%x failed!\n", __func__,
		       b->max_current_reg, b->max_current);
}

static int boe_bias_driver_probe(struct i2c_client *client, const struct i2c_device_id *id)
{
	u8 vsp, vsn;
	int ret;

	pr_err("%s: enter\n", __func__);
	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C)) {
		dev_err(&client->dev, "I2C transfer not Supported\n");
		return -EIO;
	}
	pbias_info = devm_kzalloc(&client->dev, sizeof(*pbias_info), GFP_KERNEL);
	if (!pbias_info) {
		dev_err(&client->dev, "Failed to allocate memory\n");
		return -ENOMEM;
	}
	pbias_info->dev = &client->dev;
	pbias_info->client = client;
	i2c_set_clientdata(client, pbias_info);

	if (!client->dev.of_node) {
		pr_err("%s: dev of_node is NULL\n", __func__);
		return -EINVAL;
	}
	ret = parse_bias_dts(pbias_info);
	if (ret)
		return ret;

	ret = bias_chipid_check(pbias_info);
	if (ret) {
		pr_err("%s: chip ID check fail, return!\n", __func__);
		return ret;
	}
	bias_max_current_set(pbias_info);

	if (gbias_class) {
		bias_voltage_read(&vsp, &vsn);
		bias_dev = device_create(gbias_class, NULL, 0, NULL, "%s", "boe_bias");
		if (IS_ERR(bias_dev)) {
			pr_err("%s: unable to create device! errno:%ld\n", __func__,
			       PTR_ERR(bias_dev));
			bias_dev = NULL;
			return -EINVAL;
		}
		ret = sysfs_create_group(&bias_dev->kobj, &bias_group);
		if (ret) {
			pr_err("%s: unable to create sysfs group!\n", __func__);
			device_destroy(gbias_class, 0);
			bias_dev = NULL;
		} else {
			g_sysfs_created = true;
		}
	}
	pr_err("%s: exit\n", __func__);
	return 0;
}

static int boe_bias_driver_remove(struct i2c_client *client)
{
	if (g_sysfs_created == 1)
		sysfs_remove_group(&bias_dev->kobj, &bias_group);
	if (bias_dev)
		device_destroy(gbias_class, 0);
	if (gbias_class) {
		class_destroy(gbias_class);
		gbias_class = NULL;
	}
	return 0;
}

static const struct i2c_device_id bias_i2c_id[] = {
	{ "boe,hw_lp6280s", 0 },
	{ },
};
MODULE_DEVICE_TABLE(i2c, bias_i2c_id);

/* stock carries the OF table without MODULE_DEVICE_TABLE */
static const struct of_device_id bias_of_match[] = {
	{ .compatible = "boe,hw_lp6280s" },
	{ },
};

static struct i2c_driver boe_bias_driver = {
	.driver = {
		.name = "boe-bias-module",
		.of_match_table = bias_of_match,
	},
	.probe = boe_bias_driver_probe,
	.remove = boe_bias_driver_remove,
	.id_table = bias_i2c_id,
};

static int __init bias_i2c_init(void)
{
	gbias_class = class_create(THIS_MODULE, "lcd_bias");
	if (IS_ERR(gbias_class)) {
		pr_err("%s: unable to create bias class!\n", __func__);
		gbias_class = NULL;
	}
	return i2c_add_driver(&boe_bias_driver);
}
module_init(bias_i2c_init);

static void __exit bias_i2c_exit(void)
{
	if (gbias_class) {
		class_destroy(gbias_class);
		gbias_class = NULL;
	}
	i2c_del_driver(&boe_bias_driver);
	pr_err("%s: exit\n", __func__);
}
module_exit(bias_i2c_exit);

MODULE_DESCRIPTION("BOE LCD bias driver (onn.)");
MODULE_LICENSE("GPL");

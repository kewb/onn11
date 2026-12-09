// SPDX-License-Identifier: GPL-2.0
/*
 * SGM41513 slave charger ("boe_slave_chg") as shipped by onn. (BOE) for the
 * onn. 11 Tablet Pro (SM6225).
 *
 * Reconstructed for K2 from the stock vendor_dlkm sgm41513_charger.ko: the SG
 * Micro SGM4154x register map (see drivers/power/supply/sgm41542_charger.c
 * upstream) driven over SMBus byte access, with onn.'s exported helpers used by
 * the sgm41543d main charger. Register values and limits are the ones the
 * stock binary uses. Interface-equivalent to stock; needs device test.
 */

#include <linux/debugfs.h>
#include <linux/delay.h>
#include <linux/gpio.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_gpio.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/regulator/driver.h>
#include <linux/seq_file.h>

#include "sgm41513.h"

#define SGM_REG_CTRL_0		0x00
#define SGM_IINDPM_MASK		GENMASK(4, 0)
#define SGM_REG_CTRL_1		0x01
#define SGM_OTG_EN		BIT(5)
#define SGM_CHRG_EN		BIT(4)
#define SGM_REG_CTRL_2		0x02
#define SGM_ICHRG_MASK		GENMASK(5, 0)
#define SGM_REG_CTRL_3		0x03
#define SGM_PRECHRG_MASK	GENMASK(7, 4)
#define SGM_TERMCHRG_MASK	GENMASK(3, 0)
#define SGM_REG_CTRL_4		0x04
#define SGM_VREG_MASK		GENMASK(7, 3)
#define SGM_VRECHARGE		BIT(0)
#define SGM_REG_CTRL_5		0x05
#define SGM_WDT_TIMER_MASK	GENMASK(5, 4)
#define SGM_REG_CTRL_6		0x06
#define SGM_VAC_OVP_MASK	GENMASK(7, 6)
#define SGM_BOOSTV_MASK		GENMASK(5, 4)
#define SGM_VINDPM_MASK		GENMASK(3, 0)
#define SGM_REG_STAT		0x08
#define SGM_CHG_STAT_MASK	GENMASK(4, 3)
#define SGM_REG_CTRL_B		0x0b
#define SGM_PN_MASK		GENMASK(6, 3)
#define SGM_REG_CTRL_F		0x0f
#define SGM_VINDPM_OS_MASK	GENMASK(1, 0)
#define SGM_REG_NUM		12

#define SGM_IINDPM_MIN_UA	100000
#define SGM_IINDPM_MAX_UA	3200000
#define SGM_VREG_MIN_UV		3856000
#define SGM_VREG_STEP_UV	32000
#define SGM_VREG_MAX_UV		4400000
#define SGM_VINDPM_MIN_UV	3900000
#define SGM_VINDPM_STEP_UV	100000

struct sgm41513_init_data {
	int ilim;
	int pad0[3];
	int vlim;
	int max_ichg;
	int max_vreg;
};

struct sgm41513_device {
	struct i2c_client *client;
	struct device *dev;
	struct power_supply *charger;
	struct mutex lock;
	struct mutex i2c_rw_lock;
	char model_name[128];
	struct sgm41513_init_data init_data;
	struct dentry *debug_root;
	int irq_gpio;
	int chg_en_gpio;
	struct delayed_work charge_work;
	int charge_enabled;
};

static struct sgm41513_device *g_sub_sgm;

static int sgm41513_read_reg(struct sgm41513_device *sgm, u8 reg)
{
	int ret;

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_read_byte_data(sgm->client, reg);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0)
		pr_err("boe_slave_chg:i2c read fail: can't read from reg 0x%02X\n", reg);
	return ret;
}

static int sgm41513_update_bits(struct sgm41513_device *sgm, u8 reg, u8 mask, u8 val)
{
	int ret;
	u8 tmp;

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_read_byte_data(sgm->client, reg);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0) {
		pr_err("boe_slave_chg:i2c read fail: can't read from reg 0x%02X\n", reg);
		goto out;
	}
	tmp = (ret & ~mask) | (val & mask);

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_write_byte_data(sgm->client, reg, tmp);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0)
		pr_err("boe_slave_chg:i2c write fail: can't write 0x%02X to reg 0x%02X: %d\n",
		       tmp, reg, ret);
out:
	if (ret < 0)
		pr_err("boe_slave_chg:Failed: reg=%02X, ret=%d\n", reg, ret);
	return ret < 0 ? ret : 0;
}

int sgm41513_set_otg_voltage(struct sgm41513_device *sgm, int uv)
{
	u8 val;

	switch (uv) {
	case 4850000:
		val = 0x00;
		break;
	case 5000000:
		val = 0x10;
		break;
	case 5150000:
		val = 0x20;
		break;
	case 5300000:
		val = 0x30;
		break;
	default:
		return -1;
	}
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_6, SGM_BOOSTV_MASK, val);
}
EXPORT_SYMBOL(sgm41513_set_otg_voltage);

int sgm41513_set_input_curr_lim(struct sgm41513_device *sgm, int iindpm)
{
	u8 reg_val;

	pr_err("boe_slave_chg:geroge sgm41513_set_input_curr_lim   iindpm =  %d \n", iindpm);
	if (iindpm < SGM_IINDPM_MIN_UA)
		return -EINVAL;
	if (iindpm > SGM_IINDPM_MAX_UA)
		reg_val = SGM_IINDPM_MASK;
	else if (iindpm <= 3100000)
		reg_val = (iindpm - SGM_IINDPM_MIN_UA) / 100000;
	else
		reg_val = 0x1e;
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_0, SGM_IINDPM_MASK, reg_val);
}
EXPORT_SYMBOL(sgm41513_set_input_curr_lim);

int sgm41513_get_charger_full_status(void)
{
	int ret;

	if (!g_sub_sgm)
		return 0;
	ret = sgm41513_read_reg(g_sub_sgm, SGM_REG_STAT);
	if (ret < 0)
		return 0;
	return (ret & SGM_CHG_STAT_MASK) == SGM_CHG_STAT_MASK;
}
EXPORT_SYMBOL(sgm41513_get_charger_full_status);

int sgm41513_enable_vbus(struct sgm41513_device *sgm)
{
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_1, SGM_OTG_EN, SGM_OTG_EN);
}
EXPORT_SYMBOL(sgm41513_enable_vbus);

int sgm41513_disable_vbus(struct sgm41513_device *sgm)
{
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_1, SGM_OTG_EN, 0);
}
EXPORT_SYMBOL(sgm41513_disable_vbus);

int sgm41513_disable_charger(struct sgm41513_device *sgm)
{
	pr_info("boe_slave_chg:sgm41513_disable_charger\n");
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_1, SGM_CHRG_EN, 0);
}
EXPORT_SYMBOL(sgm41513_disable_charger);

int sgm41513_enable_charger(struct sgm41513_device *sgm)
{
	pr_info("boe_slave_chg:sgm41513_enable_charger\n");
	if (!sgm->charge_enabled)
		return sgm41513_disable_charger(sgm);
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_1, SGM_CHRG_EN, SGM_CHRG_EN);
}
EXPORT_SYMBOL(sgm41513_enable_charger);

int sgm41513_en_chg(bool en)
{
	if (!g_sub_sgm) {
		pr_err("%s, g_sgm is NULL\n", __func__);
		return -1;
	}
	if (en)
		return sgm41513_enable_charger(g_sub_sgm);
	return sgm41513_disable_charger(g_sub_sgm);
}
EXPORT_SYMBOL(sgm41513_en_chg);

int sgm41513_dump_register(struct sgm41513_device *sgm)
{
	int i, ret;

	for (i = 0; i < SGM_REG_NUM; i++) {
		ret = sgm41513_read_reg(sgm, i);
		if (ret < 0)
			continue;
		dev_info(sgm->dev, "reg%d = 0x%x\n", i, ret & 0xff);
	}
	return 0;
}
EXPORT_SYMBOL(sgm41513_dump_register);

struct sgm41513_device *get_subcharger(void)
{
	if (!g_sub_sgm)
		pr_err("%s, g_sub_sgm is NULL\n", __func__);
	return g_sub_sgm;
}
EXPORT_SYMBOL(get_subcharger);

int sgm41513_get_input_volt_lim(struct sgm41513_device *sgm)
{
	int ret = sgm41513_read_reg(sgm, SGM_REG_CTRL_6);

	if (ret < 0)
		return ret;
	return (ret & SGM_VINDPM_MASK) * SGM_VINDPM_STEP_UV;
}

int sgm41513_get_input_curr_lim(struct sgm41513_device *sgm)
{
	int ret = sgm41513_read_reg(sgm, SGM_REG_CTRL_0);

	if (ret < 0)
		return ret;
	return (ret & SGM_IINDPM_MASK) * 100000 + 100000;
}

int sgm41513_is_enabled_vbus(struct regulator_dev *rdev)
{
	struct sgm41513_device *sgm = rdev_get_drvdata(rdev);
	int ret = sgm41513_read_reg(sgm, SGM_REG_CTRL_1);

	if (ret < 0)
		return ret;
	return (ret & SGM_OTG_EN) ? 1 : 0;
}

static int sgm41513_set_vindpm_offset_os(struct sgm41513_device *sgm, u8 os)
{
	int ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_F, SGM_VINDPM_OS_MASK, os);

	if (ret)
		pr_err("%s fail\n", __func__);
	return ret;
}

static int sgm41513_set_input_volt_lim(struct sgm41513_device *sgm, unsigned int vindpm)
{
	int ret;

	if (vindpm < SGM_VINDPM_MIN_UV || vindpm > 5400000)
		return -EINVAL;
	ret = sgm41513_set_vindpm_offset_os(sgm, 0);
	if (ret)
		return ret;
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_6, SGM_VINDPM_MASK,
				    (vindpm - SGM_VINDPM_MIN_UV) / SGM_VINDPM_STEP_UV);
}

static int sgm41513_set_vac_ovp(struct sgm41513_device *sgm)
{
	dev_notice(sgm->dev, "%s", __func__);
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_6, SGM_VAC_OVP_MASK, SGM_VAC_OVP_MASK);
}

static int sgm41513_set_recharge_volt(struct sgm41513_device *sgm, int mv)
{
	dev_notice(sgm->dev, "%s:%d", __func__, mv);
	return sgm41513_update_bits(sgm, SGM_REG_CTRL_4, SGM_VRECHARGE, SGM_VRECHARGE);
}

static u8 sgm41513_vreg_code(struct sgm41513_device *sgm, int uv)
{
	if (uv > sgm->init_data.max_vreg)
		uv = sgm->init_data.max_vreg;
	return ((uv - SGM_VREG_MIN_UV) / SGM_VREG_STEP_UV) << 3;
}

/* SGM41513 charge current is non-linear in the register code */
static u8 sgm41513_ichg_code(int ua)
{
	if (ua <= 40000)
		return ua / 5000;
	if (ua <= 110000)
		return (ua - 40000) / 10000 + 8;
	if (ua <= 270000)
		return (ua - 110000) / 20000 + 15;
	if (ua <= 540000)
		return (ua - 270000) / 30000 + 23;
	if (ua <= 1500000)
		return (ua - 540000) / 60000 + 32;
	if (ua <= 2940000)
		return (ua - 1500000) / 120000 + 48;
	return 61;
}

static int sgm41513_hw_init(struct sgm41513_device *sgm)
{
	int ret;

	sgm->init_data.max_ichg = 3000000;
	sgm->init_data.max_vreg = 4616000;

	ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_2, SGM_ICHRG_MASK, 55);
	if (ret)
		goto err;
	sgm41513_update_bits(sgm, SGM_REG_CTRL_5, SGM_WDT_TIMER_MASK, 0);
	ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_3, SGM_PRECHRG_MASK, 0x20);
	if (ret)
		goto err;
	ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_4, SGM_VREG_MASK,
				   ((min(sgm->init_data.max_vreg, SGM_VREG_MAX_UV) -
				     SGM_VREG_MIN_UV) / SGM_VREG_STEP_UV) << 3);
	if (ret)
		goto err;
	ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_3, SGM_TERMCHRG_MASK, 10);
	if (ret)
		goto err;
	ret = sgm41513_set_input_volt_lim(sgm, sgm->init_data.vlim);
	if (ret)
		goto err;
	ret = sgm41513_set_input_curr_lim(sgm, sgm->init_data.ilim);
	if (ret)
		goto err;
	ret = sgm41513_set_vac_ovp(sgm);
	if (ret)
		goto err;
	ret = sgm41513_set_recharge_volt(sgm, 200);
	if (ret)
		goto err;
	sgm41513_disable_charger(sgm);
	return 0;
err:
	dev_err(sgm->dev,
		"boe_slave_chg:sgm41513 : ichrg_curr:%d prechrg_curr:%d chrg_vol:%d term_curr:%d input_curr_lim:%d",
		2400000, 180000, 4400000, 120000, sgm->init_data.ilim);
	return ret;
}

static enum power_supply_property sgm41513_power_supply_props[] = {
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX,
	POWER_SUPPLY_PROP_INPUT_POWER_LIMIT,
};

static int sgm41513_property_is_writeable(struct power_supply *psy,
					  enum power_supply_property prop)
{
	switch (prop) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
	case POWER_SUPPLY_PROP_CURRENT_NOW:
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX:
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
	case POWER_SUPPLY_PROP_INPUT_POWER_LIMIT:
		return 1;
	default:
		return 0;
	}
}

static int sgm41513_charger_set_property(struct power_supply *psy,
					 enum power_supply_property prop,
					 const union power_supply_propval *val)
{
	struct sgm41513_device *sgm = power_supply_get_drvdata(psy);
	union power_supply_propval type = {.intval = 0};
	struct power_supply *usb_psy;
	int ret = -EINVAL;

	switch (prop) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_4, SGM_VREG_MASK,
					   sgm41513_vreg_code(sgm, val->intval * 1000));
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		usb_psy = power_supply_get_by_name("usb");
		if (!usb_psy) {
			pr_err("%s, failed get usb_psy\n", __func__);
			break;
		}
		ret = power_supply_get_property(usb_psy, POWER_SUPPLY_PROP_USB_TYPE, &type);
		power_supply_put(usb_psy);
		if (ret) {
			pr_err("%s, power_supply_get_property error\n", __func__);
			break;
		}
		ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_2, SGM_ICHRG_MASK,
					   sgm41513_ichg_code(val->intval * 1000));
		break;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX:
		ret = sgm41513_update_bits(sgm, SGM_REG_CTRL_2, SGM_ICHRG_MASK,
					   sgm41513_ichg_code(min(val->intval * 1000,
								  sgm->init_data.max_ichg)));
		break;
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
		ret = sgm41513_set_input_curr_lim(sgm, val->intval * 1000);
		break;
	case POWER_SUPPLY_PROP_INPUT_POWER_LIMIT:
		sgm->charge_enabled = val->intval;
		ret = val->intval ? sgm41513_enable_charger(sgm) :
				    sgm41513_disable_charger(sgm);
		break;
	default:
		break;
	}
	return ret;
}

static int sgm41513_charger_get_property(struct power_supply *psy,
					 enum power_supply_property prop,
					 union power_supply_propval *val)
{
	struct sgm41513_device *sgm = power_supply_get_drvdata(psy);

	mutex_lock(&sgm->lock);
	mutex_unlock(&sgm->lock);

	switch (prop) {
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = 2500;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		val->intval = 4400;
		break;
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX:
		val->intval = sgm->init_data.max_ichg;
		break;
	case POWER_SUPPLY_PROP_INPUT_POWER_LIMIT:
		val->intval = sgm->charge_enabled;
		break;
	case POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT:
		val->intval = sgm41513_get_input_curr_lim(sgm);
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static const struct power_supply_desc sgm41513_power_supply_desc = {
	.name = "sgm41513-charger",
	.type = POWER_SUPPLY_TYPE_USB,
	.properties = sgm41513_power_supply_props,
	.num_properties = ARRAY_SIZE(sgm41513_power_supply_props),
	.get_property = sgm41513_charger_get_property,
	.set_property = sgm41513_charger_set_property,
	.property_is_writeable = sgm41513_property_is_writeable,
};

static int sgm41513_power_supply_init(struct sgm41513_device *sgm)
{
	struct power_supply_config psy_cfg = {
		.drv_data = sgm,
		.of_node = sgm->dev->of_node,
	};

	sgm->charger = power_supply_register(sgm->dev, &sgm41513_power_supply_desc,
					     &psy_cfg);
	return IS_ERR(sgm->charger) ? -EINVAL : 0;
}

static int dump_reg_show(struct seq_file *m, void *data)
{
	struct sgm41513_device *sgm = m->private;
	int i, ret;

	for (i = 0; i < SGM_REG_NUM; i++) {
		ret = sgm41513_read_reg(sgm, i);
		if (ret < 0)
			continue;
		seq_printf(m, "Reg[%02X] = 0x%02X\n", i, ret & 0xff);
	}
	return 0;
}

static int dump_reg_open(struct inode *inode, struct file *file)
{
	return single_open(file, dump_reg_show, inode->i_private);
}

static const struct file_operations dump_reg_ops = {
	.owner = THIS_MODULE,
	.open = dump_reg_open,
	.read = seq_read,
	.llseek = seq_lseek,
	.release = single_release,
};

static void create_debugfs_entry(struct sgm41513_device *sgm)
{
	sgm->debug_root = debugfs_create_dir("sgm41513", NULL);
	if (!sgm->debug_root) {
		dev_err(sgm->dev, "Failed to create debug dir\n");
		return;
	}
	debugfs_create_file("dump_reg", 0444, sgm->debug_root, sgm, &dump_reg_ops);
}

static int sgm41513_hw_chipid_detect(struct sgm41513_device *sgm)
{
	int ret = sgm41513_read_reg(sgm, SGM_REG_CTRL_B);

	if (ret < 0) {
		pr_info("boe_slave_chg:[%s] read sgm41513_CHRG_CTRL_B fail\n", __func__);
		return ret;
	}
	pr_info("boe_slave_chg:[%s] Reg[0x0B]=0x%x\n", __func__, ret & 0xff);
	pr_info("boe_slave_chg:geroge ret & sgm41513_PN_MASK =0x%x , PN_41541_ID = 0x%x.\n",
		ret & SGM_PN_MASK, 0);
	return ret & SGM_PN_MASK;
}

static int sgm41513_parse_dt(struct sgm41513_device *sgm)
{
	int ret, irq;

	ret = device_property_read_u32(sgm->dev, "input-voltage-limit-microvolt",
				       &sgm->init_data.vlim);
	if (ret || sgm->init_data.vlim < SGM_VINDPM_MIN_UV ||
	    sgm->init_data.vlim > 5400000)
		sgm->init_data.vlim = 4500000;

	ret = device_property_read_u32(sgm->dev, "input-current-limit-microamp",
				       &sgm->init_data.ilim);
	if (ret)
		sgm->init_data.ilim = 1000000;
	else if (sgm->init_data.ilim < SGM_IINDPM_MIN_UA ||
		 sgm->init_data.ilim > SGM_IINDPM_MAX_UA)
		return -EINVAL;

	sgm->irq_gpio = of_get_named_gpio(sgm->dev->of_node, "sgm,irq-gpio", 0);
	if (!gpio_is_valid(sgm->irq_gpio))
		goto get_failed;
	ret = gpio_request(sgm->irq_gpio, "sgm41513 irq pin");
	if (ret)
		goto request_failed;
	gpio_direction_input(sgm->irq_gpio);
	irq = gpio_to_irq(sgm->irq_gpio);
	if (irq < 0) {
		dev_err(sgm->dev, "boe_slave_chg:%s:%d gpio_to_irq failed\n", __func__, irq);
		return irq;
	}
	sgm->client->irq = irq;

	sgm->chg_en_gpio = of_get_named_gpio(sgm->dev->of_node, "sgm,chg-en-gpio", 0);
	if (!gpio_is_valid(sgm->chg_en_gpio))
		goto get_failed;
	ret = gpio_request(sgm->chg_en_gpio, "sgm chg en pin");
	if (ret)
		goto request_failed;
	gpio_direction_output(sgm->chg_en_gpio, 1);
	pr_info("boe_slave_chg:chg_en_gpio value=%d.\n", gpio_get_value(sgm->chg_en_gpio));
	return 0;

get_failed:
	dev_err(sgm->dev, "boe_slave_chg:%s: %d gpio get failed\n", __func__, 0);
	return -EINVAL;
request_failed:
	dev_err(sgm->dev, "boe_slave_chg:%s: %d gpio request failed\n", __func__, ret);
	return ret;
}

static void sgm41513_charge_work(struct work_struct *work)
{
}

static int sgm41513_probe(struct i2c_client *client, const struct i2c_device_id *id)
{
	struct device *dev = &client->dev;
	struct sgm41513_device *sgm;
	int ret;

	pr_info("%s\n", __func__);
	sgm = devm_kzalloc(dev, sizeof(*sgm), GFP_KERNEL);
	if (!sgm)
		return -ENOMEM;

	sgm->client = client;
	sgm->dev = dev;
	mutex_init(&sgm->lock);
	mutex_init(&sgm->i2c_rw_lock);
	INIT_DELAYED_WORK(&sgm->charge_work, sgm41513_charge_work);
	i2c_set_clientdata(client, sgm);

	ret = sgm41513_hw_chipid_detect(sgm);
	if (ret != 0) {
		pr_info("boe_slave_chg:[%s] device not found !!!\n", __func__);
		return -ENODEV;
	}

	ret = sgm41513_parse_dt(sgm);
	if (ret) {
		dev_err(dev, "Failed to read device tree properties%d\n", ret);
		return ret;
	}

	ret = sgm41513_hw_init(sgm);
	if (ret) {
		dev_err(dev, "Cannot initialize the chip.\n");
		return ret;
	}

	ret = sgm41513_power_supply_init(sgm);
	if (ret) {
		dev_err(dev, "wph:Failed to register power supply\n");
		return ret;
	}

	create_debugfs_entry(sgm);
	g_sub_sgm = sgm;
	sgm->charge_enabled = 1;
	pr_info("%s ok\n", __func__);
	return 0;
}

static int sgm41513_charger_remove(struct i2c_client *client)
{
	struct sgm41513_device *sgm = i2c_get_clientdata(client);

	cancel_delayed_work_sync(&sgm->charge_work);
	return 0;
}

static void sgm41513_charger_shutdown(struct i2c_client *client)
{
	struct sgm41513_device *sgm = i2c_get_clientdata(client);
	int ret = sgm41513_disable_charger(sgm);

	if (ret)
		pr_err("boe_slave_chg:Failed to disable charger, ret = %d\n", ret);
	pr_info("boe_slave_chg:sgm41513_charger_shutdown\n");
}

static const struct i2c_device_id sgm41513_i2c_ids[] = {
	{ "sgm41513", 0 },
	{ },
};
MODULE_DEVICE_TABLE(i2c, sgm41513_i2c_ids);

static const struct of_device_id sgm41513_of_match[] = {
	{ .compatible = "sgm,sgm41513", },
	{ },
};
MODULE_DEVICE_TABLE(of, sgm41513_of_match);

static struct i2c_driver sgm41513_driver = {
	.driver = {
		.name = "sgm41513-charger",
		.of_match_table = sgm41513_of_match,
	},
	.probe = sgm41513_probe,
	.remove = sgm41513_charger_remove,
	.shutdown = sgm41513_charger_shutdown,
	.id_table = sgm41513_i2c_ids,
};

static int __init sgm41513_init(void)
{
	pr_info("%s\n", __func__);
	return i2c_add_driver(&sgm41513_driver);
}
module_init(sgm41513_init);

static void __exit sgm41513_exit(void)
{
	i2c_del_driver(&sgm41513_driver);
}
module_exit(sgm41513_exit);

MODULE_DESCRIPTION("SGM41513 slave charger driver (onn.)");
MODULE_LICENSE("GPL v2");

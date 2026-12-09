// SPDX-License-Identifier: GPL-2.0
/*
 * CellWise CW2218 fuel gauge ("boe_fg_cw2218") as shipped by onn. (BOE) for
 * the onn. 11 Tablet Pro (SM6225). Registers the "battery" power supply,
 * loads the 80-byte battery profile into the gauge when it differs, reads
 * the battery ID through the bat_id_therm ADC, and applies the
 * thermal-mitigation table to the SGM41543D/SGM41513 chargers.
 *
 * Reconstructed for K2 from the stock vendor_dlkm cw2218_fuel_gauge.ko
 * (profile bytes, register use and scaling from the binary; helpers follow
 * the CellWise cw221X reference driver). Interface-equivalent to stock;
 * needs device test.
 */

#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/iio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/power_supply.h>
#include <linux/workqueue.h>

#define TAG "boe_fg_cw2218:"
#define cw_info(fmt, ...) pr_info("boe_fg_cw2218: %s, " fmt, __func__, ##__VA_ARGS__)

#define REG_CHIP_ID		0x00
#define REG_VCELL_H		0x02
#define REG_SOC_INT		0x04
#define REG_TEMP		0x06
#define REG_MODE_CONFIG		0x08
#define REG_GPIO_CONFIG		0x0A
#define REG_SOC_ALERT		0x0B
#define REG_CURRENT_H		0x0E
#define REG_USER_CONF		0xA2
#define REG_IC_STATE		0xA7
#define REG_BAT_PROFILE		0x10

#define CONFIG_UPDATE_FLG	0x80
#define MODE_SLEEP		0xF0
#define MODE_NORMAL		0x00
#define MODE_RESTART		0x30
#define IC_READY_MARK		0x0C
#define SIZE_OF_PROFILE		80
#define DESIGN_CAPACITY_MAH	7500
#define CW_QUEUE_DELAY		msecs_to_jiffies(1000)

static const unsigned char config_info[SIZE_OF_PROFILE] = {
	0x64, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x11,
	0xad, 0xa9, 0xaa, 0xbd, 0xa9, 0xa0, 0xe2, 0xd3,
	0xce, 0xff, 0xff, 0xef, 0xab, 0x8d, 0x70, 0x5b,
	0x4d, 0x48, 0x42, 0xd1, 0xc8, 0xdc, 0x3b, 0xdd,
	0xd3, 0xd1, 0xd3, 0xd2, 0xcf, 0xcc, 0xc8, 0xc6,
	0xc2, 0xc1, 0xc1, 0xa7, 0x92, 0x88, 0x7f, 0x71,
	0x65, 0x68, 0x79, 0x90, 0xa7, 0x85, 0x66, 0x51,
	0x20, 0x00, 0xab, 0x10, 0x00, 0xb1, 0xba, 0x00,
	0x00, 0x00, 0x64, 0x7a, 0xc0, 0xce, 0x00, 0x00,
	0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x36,
};

/* charger-side temp level base by USB type: UNKNOWN, SDP, DCP, CDP */
static const int temp_level_base[] = { 2, 3, 0, 1 };

struct cw_battery {
	struct i2c_client *client;
	struct workqueue_struct *cwfg_workqueue;
	struct delayed_work battery_delay_work;
	struct power_supply *cw_bat;
	struct power_supply *main_psy;
	struct power_supply *sub_psy;
	struct iio_channel *batt_id_chan;
	int batt_id_pullup_kohms;
	int system_temp_level;
	int thermal_levels;
	u32 *thermal_mitigation;
	int batt_id_ohms;
	int design_capacity;
	int fw_version;
	int voltage;
	int cw_current;
	int capacity;
	int temp;
	int temp_raw;
	int temp_index;
	int temp_buf[5];
};

static int cw_read(struct i2c_client *client, u8 reg, u8 *val)
{
	int ret = i2c_smbus_read_i2c_block_data(client, reg, 1, val);

	if (ret < 0)
		pr_info(TAG "IIC error %d\n", ret);
	return ret;
}

static int cw_write(struct i2c_client *client, u8 reg, u8 val)
{
	int ret = i2c_smbus_write_i2c_block_data(client, reg, 1, &val);

	if (ret < 0)
		pr_info(TAG "IIC error %d\n", ret);
	return ret;
}

static int cw_read_word(struct i2c_client *client, u8 reg, u16 *out)
{
	u8 buf[2] = { 0, 0 };
	u16 first, second;
	int ret;

	ret = i2c_smbus_read_i2c_block_data(client, reg, 2, buf);
	if (ret < 0) {
		pr_info(TAG "IIC error %d\n", ret);
		return ret;
	}
	first = (buf[0] << 8) | buf[1];
	ret = i2c_smbus_read_i2c_block_data(client, reg, 2, buf);
	if (ret < 0) {
		pr_info(TAG "IIC error %d\n", ret);
		return ret;
	}
	second = (buf[0] << 8) | buf[1];
	if (first != second) {
		ret = i2c_smbus_read_i2c_block_data(client, reg, 2, buf);
		if (ret < 0) {
			pr_info(TAG "IIC error %d\n", ret);
			return ret;
		}
	}
	*out = (buf[0] << 8) | buf[1];
	return 0;
}

static long get_complement_code(unsigned short raw)
{
	if (raw & 0x8000)
		return -(long)((0xFFFF - raw) + 1);
	return raw;
}

static int cw221X_sleep(struct cw_battery *cw)
{
	int ret;

	cw_info("%s\n", "cw221X_sleep");
	ret = cw_write(cw->client, REG_MODE_CONFIG, MODE_RESTART);
	if (ret < 0)
		return ret;
	msleep(100);
	ret = cw_write(cw->client, REG_MODE_CONFIG, MODE_SLEEP);
	if (ret < 0)
		return ret;
	msleep(10);
	return 0;
}

static int cw221X_active(struct cw_battery *cw)
{
	int ret;

	ret = cw_write(cw->client, REG_MODE_CONFIG, MODE_RESTART);
	if (ret < 0)
		return ret;
	msleep(100);
	ret = cw_write(cw->client, REG_MODE_CONFIG, MODE_NORMAL);
	if (ret < 0)
		return ret;
	msleep(10);
	return 0;
}

static int cw_write_profile(struct cw_battery *cw)
{
	u8 val;
	int i, ret;

	cw_info("boe_fg_cw2218: update battery profile! \n");
	ret = cw221X_sleep(cw);
	if (ret < 0)
		return ret;
	for (i = 0; i < SIZE_OF_PROFILE; i++) {
		ret = cw_write(cw->client, REG_BAT_PROFILE + i, config_info[i]);
		if (ret < 0)
			return ret;
		pr_info(TAG "w reg[%02X] = %02X\n", REG_BAT_PROFILE + i, config_info[i]);
	}
	ret = cw_read(cw->client, REG_SOC_ALERT, &val);
	if (ret < 0)
		return ret;
	ret = cw_write(cw->client, REG_SOC_ALERT, val | CONFIG_UPDATE_FLG);
	if (ret < 0)
		return ret;
	ret = cw_write(cw->client, REG_GPIO_CONFIG, 0);
	if (ret < 0)
		return ret;
	pr_info(TAG "cw2218_enable!!!\n");
	ret = cw221X_active(cw);
	if (ret < 0)
		return ret;

	for (i = 0; i < 50; i++) {
		msleep(100);
		ret = cw_read(cw->client, REG_IC_STATE, &val);
		if (ret < 0)
			return ret;
		if (val & IC_READY_MARK)
			return 0;
	}
	return -ETIMEDOUT;
}

static int cw_init(struct cw_battery *cw)
{
	u8 mode, alert, val;
	int i, ret;

	ret = cw_read(cw->client, REG_MODE_CONFIG, &mode);
	if (ret < 0)
		return ret;
	ret = cw_read(cw->client, REG_SOC_ALERT, &alert);
	if (ret < 0)
		return ret;

	if (mode == MODE_NORMAL && (alert & CONFIG_UPDATE_FLG)) {
		ret = cw_read(cw->client, REG_USER_CONF, &val);
		if (ret < 0)
			return ret;
		for (i = 0; i < SIZE_OF_PROFILE; i++) {
			ret = cw_read(cw->client, REG_BAT_PROFILE + i, &val);
			if (ret < 0)
				return ret;
			cw_info("0x%2x = 0x%x\n", REG_BAT_PROFILE + i, val);
			if (val != config_info[i])
				break;
		}
		if (i == SIZE_OF_PROFILE) {
			cw_info("boe_fg_cw2218:cw2218 init success!\n");
			return 0;
		}
	}
	ret = cw_write_profile(cw);
	if (ret < 0)
		return ret;
	cw_info("boe_fg_cw2218:cw2218 init success!\n");
	return 0;
}

static int cw_get_temp(struct cw_battery *cw)
{
	int i, sum = 0, ret;
	u8 raw;

	for (i = 0; i < 4; i++) {
		ret = cw_read(cw->client, REG_TEMP, &raw);
		if (ret < 0)
			return cw->temp;
		cw->temp_raw = raw;
		sum += raw * 5 - 400;	/* deci-degC: raw/2 - 40 */
	}
	cw->temp = sum / 4;
	return cw->temp;
}

static void cw_update_data(struct cw_battery *cw)
{
	long cur;
	u16 w;

	cw->voltage = cw_read_word(cw->client, REG_VCELL_H, &w) ? -1 : w * 5 / 16;

	if (cw_read_word(cw->client, REG_CURRENT_H, &w)) {
		cw->cw_current = -1;
	} else {
		cur = get_complement_code(w) * 763;
		cw->cw_current = cur / 1000;
		if (cur >= 6000000)
			cw->cw_current = cw->cw_current * 9 / 10;
	}

	if (!cw_read_word(cw->client, REG_SOC_INT, &w))
		cw->capacity = min(w >> 8, 100);

	cw->temp = cw_get_temp(cw);
}

static void cw_get_bat_id(struct cw_battery *cw)
{
	struct device *dev = &cw->client->dev;
	int ret, uv, mv;

	if (!cw->batt_id_chan &&
	    of_property_match_string(dev->of_node, "io-channel-names", "bat_id_therm") >= 0) {
		cw->batt_id_chan = devm_iio_channel_get(dev, "bat_id_therm");
		if (IS_ERR(cw->batt_id_chan)) {
			ret = PTR_ERR(cw->batt_id_chan);
			if (ret != -EPROBE_DEFER)
				pr_err("Couldn't get batt_id_chan rc=%d\n", ret);
			cw->batt_id_chan = NULL;
		}
	}
	if (!cw->batt_id_chan)
		return;

	ret = iio_read_channel_processed(cw->batt_id_chan, &uv);
	if (ret < 0) {
		pr_err("Error in reading batt_id channel, rc=%d\n", ret);
		return;
	}
	mv = (uv + 999) / 1000;
	if (mv <= 0 || mv >= 1875)
		return;
	cw->batt_id_ohms = mv * cw->batt_id_pullup_kohms * 1000 / (1875 - mv);
	pr_err("batt_id_mv=%d, batt_id_ohms=%d\n", mv, cw->batt_id_ohms);
}

static void cw_get_prop_system_temp_level(struct cw_battery *cw, int *val)
{
	*val = cw->system_temp_level;
}

static void cw_get_prop_system_temp_level_max(struct cw_battery *cw, int *val)
{
	*val = cw->thermal_levels / 4;
}

static int cw_get_temp_level_base(void)
{
	union power_supply_propval val = {0};
	struct power_supply *usb = power_supply_get_by_name("usb");
	int ret;

	if (!usb)
		return 2;
	ret = power_supply_get_property(usb, POWER_SUPPLY_PROP_USB_TYPE, &val);
	power_supply_put(usb);
	if (ret)
		return 2;
	if ((unsigned int)val.intval >= ARRAY_SIZE(temp_level_base))
		return 3;
	return temp_level_base[val.intval];
}

static int cw_set_prop_system_temp_level(struct cw_battery *cw,
					 const union power_supply_propval *val)
{
	union power_supply_propval fcc;
	int per_base, level;

	if (val->intval < 0 || cw->thermal_levels < 1 ||
	    val->intval > cw->thermal_levels)
		return -EINVAL;

	per_base = cw->thermal_levels / 4;
	level = val->intval + cw_get_temp_level_base() * per_base;
	if (level >= cw->thermal_levels)
		level = cw->thermal_levels - 1;
	cw->system_temp_level = level;
	fcc.intval = cw->thermal_mitigation[level];
	cw_info("level: %d, val: %d\n", level, fcc.intval);

	cw->main_psy = power_supply_get_by_name("sgm41543d-charger");
	if (!cw->main_psy)
		return 0;
	if (power_supply_set_property(cw->main_psy,
				      POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX, &fcc))
		return 0;
	cw->sub_psy = power_supply_get_by_name("sgm41513-charger");
	if (cw->sub_psy)
		power_supply_set_property(cw->sub_psy,
					  POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX, &fcc);
	return 0;
}

static enum power_supply_property cw_battery_properties[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_CAPACITY,
	POWER_SUPPLY_PROP_HEALTH,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_TECHNOLOGY,
	POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_CHARGE_FULL,
	POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT,
	POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX,
	POWER_SUPPLY_PROP_CHARGE_COUNTER,
};

static int cw_battery_get_property(struct power_supply *psy,
				   enum power_supply_property psp,
				   union power_supply_propval *val)
{
	struct cw_battery *cw = power_supply_get_drvdata(psy);

	if (!cw->main_psy)
		cw->main_psy = power_supply_get_by_name("sgm41543d-charger");

	switch (psp) {
	case POWER_SUPPLY_PROP_STATUS:
		if (!cw->main_psy) {
			/* stock: no charger psy yet, so derive it from the current */
			val->intval = cw->cw_current < 1 ? POWER_SUPPLY_STATUS_DISCHARGING :
							   POWER_SUPPLY_STATUS_CHARGING;
			break;
		}
		return power_supply_get_property(cw->main_psy, POWER_SUPPLY_PROP_STATUS, val);
	case POWER_SUPPLY_PROP_CAPACITY:
		val->intval = cw->capacity;
		break;
	case POWER_SUPPLY_PROP_HEALTH:
		val->intval = POWER_SUPPLY_HEALTH_GOOD;
		break;
	case POWER_SUPPLY_PROP_PRESENT:
		val->intval = cw->voltage > 0;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		val->intval = cw->voltage * 1000;
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = cw->cw_current;	/* stock reports mA, unscaled */
		break;
	case POWER_SUPPLY_PROP_TECHNOLOGY:
		val->intval = POWER_SUPPLY_TECHNOLOGY_LIPO;
		break;
	case POWER_SUPPLY_PROP_TEMP:
		val->intval = cw->temp;
		break;
	case POWER_SUPPLY_PROP_CHARGE_FULL:
	case POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN:
		val->intval = cw->design_capacity * 1000;
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT:
		cw_get_prop_system_temp_level(cw, &val->intval);
		break;
	case POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT_MAX:
		cw_get_prop_system_temp_level_max(cw, &val->intval);
		break;
	case POWER_SUPPLY_PROP_CHARGE_COUNTER:
		val->intval = cw->design_capacity * cw->capacity * 1000;	/* as stock */
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static int cw_batt_set_prop(struct power_supply *psy, enum power_supply_property psp,
			    const union power_supply_propval *val)
{
	struct cw_battery *cw = power_supply_get_drvdata(psy);

	if (psp == POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT)
		return cw_set_prop_system_temp_level(cw, val);
	return -EINVAL;
}

static int cw_property_is_writeable(struct power_supply *psy, enum power_supply_property psp)
{
	return psp == POWER_SUPPLY_PROP_CHARGE_CONTROL_LIMIT;
}

static const struct power_supply_desc cw_bat_desc = {
	.name = "battery",
	.type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = cw_battery_properties,
	.num_properties = ARRAY_SIZE(cw_battery_properties),
	.get_property = cw_battery_get_property,
	.set_property = cw_batt_set_prop,
	.property_is_writeable = cw_property_is_writeable,
};

static void cw_bat_work(struct work_struct *work)
{
	struct cw_battery *cw = container_of(to_delayed_work(work), struct cw_battery,
					     battery_delay_work);

	cw_update_data(cw);
	pr_err(TAG "xxx vol = %d  current = %d cap = %d temp = %d, temp_raw = %d\n",
	       cw->voltage, cw->cw_current, cw->capacity, cw->temp, cw->temp_raw);
	power_supply_changed(cw->cw_bat);
	queue_delayed_work(cw->cwfg_workqueue, &cw->battery_delay_work,
			   msecs_to_jiffies(1000));
}

static int cw_parse_dt(struct cw_battery *cw)
{
	struct device *dev = &cw->client->dev;
	struct device_node *np = dev->of_node;
	int len, ret;

	if (of_find_property(np, "thermal-mitigation", &len)) {
		cw->thermal_mitigation = devm_kzalloc(dev, len, GFP_KERNEL);
		if (!cw->thermal_mitigation)
			return -ENOMEM;
		cw->thermal_levels = len / sizeof(u32);
		ret = of_property_read_u32_array(np, "thermal-mitigation",
						 cw->thermal_mitigation, cw->thermal_levels);
		if (ret < 0) {
			cw_info("Couldn't read threm limits ret = %d\n", ret);
			return ret;
		}
	}
	cw->batt_id_pullup_kohms = 100;
	of_property_read_u32(np, "batt-id-pullup-kohms", &cw->batt_id_pullup_kohms);
	return 0;
}

static int cw2218_probe(struct i2c_client *client, const struct i2c_device_id *id)
{
	struct power_supply_config psy_cfg = {};
	struct cw_battery *cw;
	u8 ver = 0;
	int ret;

	pr_info("%s\n", __func__);
	cw = devm_kzalloc(&client->dev, sizeof(*cw), GFP_KERNEL);
	if (!cw) {
		cw_info("boe_fg_cw2218:cw_bat create fail!\n");
		return -ENOMEM;
	}
	i2c_set_clientdata(client, cw);
	cw->client = client;
	cw->design_capacity = DESIGN_CAPACITY_MAH;

	ret = cw_init(cw);
	if (ret) {
		pr_info(TAG "%s : cw2218 init fail!\n", __func__);
		return ret;
	}
	cw_read(client, REG_CHIP_ID, &ver);
	cw->fw_version = ver;
	pr_info(TAG "version = 0x%x\n", ver);

	cw_update_data(cw);
	pr_info(TAG "version = %d voltage = %d  current_mA= %d capacity = %d temp = %d temp_raw = %d\n",
		cw->fw_version, cw->voltage, cw->cw_current, cw->capacity, cw->temp,
		cw->temp_raw);

	ret = cw_parse_dt(cw);
	if (ret)
		return ret;
	cw_get_bat_id(cw);

	psy_cfg.drv_data = cw;
	psy_cfg.of_node = client->dev.of_node;
	cw->cw_bat = power_supply_register(&client->dev, &cw_bat_desc, &psy_cfg);
	if (IS_ERR(cw->cw_bat)) {
		ret = PTR_ERR(cw->cw_bat);
		pr_err("failed to register battery: %d\n", ret);
		return ret;
	}

	cw->cwfg_workqueue = alloc_ordered_workqueue("%s", WQ_MEM_RECLAIM, "cwfg_gauge");
	if (!cw->cwfg_workqueue) {
		power_supply_unregister(cw->cw_bat);
		return -ENOMEM;
	}
	INIT_DELAYED_WORK(&cw->battery_delay_work, cw_bat_work);
	queue_delayed_work(cw->cwfg_workqueue, &cw->battery_delay_work, msecs_to_jiffies(50));
	pr_info("%s ok\n", __func__);
	return 0;
}

static int cw2218_remove(struct i2c_client *client)
{
	struct cw_battery *cw = i2c_get_clientdata(client);

	cancel_delayed_work_sync(&cw->battery_delay_work);
	power_supply_unregister(cw->cw_bat);
	if (cw->batt_id_chan)
		iio_channel_release(cw->batt_id_chan);
	cw_info("boe_fg_cw2218:enter remove.\n");
	return 0;
}

#ifdef CONFIG_PM
static int cw_bat_suspend(struct device *dev)
{
	struct cw_battery *cw = dev_get_drvdata(dev);

	cancel_delayed_work(&cw->battery_delay_work);
	return 0;
}

static int cw_bat_resume(struct device *dev)
{
	struct cw_battery *cw = dev_get_drvdata(dev);

	queue_delayed_work(cw->cwfg_workqueue, &cw->battery_delay_work, 1);
	return 0;
}

static const struct dev_pm_ops cw_bat_pm_ops = {
	.suspend = cw_bat_suspend,
	.resume = cw_bat_resume,
};
#endif

/* stock carries these tables without MODULE_DEVICE_TABLE (no aliases) */
static const struct i2c_device_id cw2218_id_table[] = {
	{ "cw2218", 0 },
	{ },
};

static const struct of_device_id cw2218_match_table[] = {
	{ .compatible = "cellwise,cw2218" },
	{ },
};

static struct i2c_driver cw2218_driver = {
	.driver = {
		.name = "cw2218",
#ifdef CONFIG_PM
		.pm = &cw_bat_pm_ops,
#endif
		.owner = THIS_MODULE,
		.of_match_table = cw2218_match_table,
	},
	.probe = cw2218_probe,
	.remove = cw2218_remove,
	.id_table = cw2218_id_table,
};

static int __init cw2218_init(void)
{
	pr_info("%s\n", __func__);
	return i2c_add_driver(&cw2218_driver);
}
module_init(cw2218_init);

static void __exit cw2218_exit(void)
{
	i2c_del_driver(&cw2218_driver);
}
module_exit(cw2218_exit);

MODULE_DESCRIPTION("CellWise CW2218 fuel gauge (onn.)");
MODULE_LICENSE("GPL");

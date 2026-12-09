// SPDX-License-Identifier: GPL-2.0
/*
 * USB connector over-temperature protection ("usb,otp") as shipped by onn.
 * (BOE) for the onn. 11 Tablet Pro (SM6225).
 *
 * While the battery reports CHARGING, compare the usb_conn_therm ADC channel
 * with the battery temperature; when the connector runs 50 or more above the
 * battery, drive chg-en-gpio high to stop charging, and release it once the
 * difference drops again.
 *
 * Reconstructed for K2 from the stock vendor_dlkm usb_otp.ko.
 * Interface-equivalent to stock; needs device test.
 */

#include <linux/gpio.h>
#include <linux/iio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_gpio.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>
#include <linux/workqueue.h>

#define otp_info(fmt, ...) \
	pr_info("otp_info: %s-%d : " fmt, __func__, __LINE__, ##__VA_ARGS__)

#define OTP_TEMP_DIFF		50
#define OTP_POLL_MS		1000
#define OTP_IDLE_MS		10000

struct otp_info {
	struct device *dev;
	struct delayed_work temp_work;
	struct iio_channel *usb_conn_therm;
	int otp_active;
	int chg_en_gpio;
};

static int otp_get_batt_int(enum power_supply_property psp, int *out)
{
	union power_supply_propval val = {0};
	struct power_supply *batt = power_supply_get_by_name("battery");
	int ret;

	if (!batt)
		return -ENODEV;
	ret = power_supply_get_property(batt, psp, &val);
	power_supply_put(batt);
	if (!ret)
		*out = val.intval;
	return ret;
}

static void otp_set_gpio(struct otp_info *info, int value)
{
	gpio_set_value(info->chg_en_gpio, value);
	info->otp_active = value;
	otp_info("set charge enable gpio: %d\n", value);
}

static int otp_usb_overtemp_detect(struct otp_info *info)
{
	int conn_temp, batt_temp, diff, ret, over;

	ret = iio_read_channel_processed(info->usb_conn_therm, &conn_temp);
	if (ret < 0) {
		otp_info("Error in reading temp channel, ret=%d\n", ret);
		return OTP_IDLE_MS;
	}
	conn_temp /= 1000;

	if (otp_get_batt_int(POWER_SUPPLY_PROP_TEMP, &batt_temp))
		return OTP_POLL_MS;
	batt_temp /= 10;

	diff = conn_temp - batt_temp;
	otp_info("battery temp: %d, usb conn temp: %d, diff: %d\n",
		 batt_temp, conn_temp, diff);

	if (diff >= OTP_TEMP_DIFF) {
		otp_info("Over Temperature: stop charger\n");
		over = 1;
	} else {
		otp_info("Nornal Temperature: Start charger\n");
		over = 0;
	}
	if (info->otp_active != over)
		otp_set_gpio(info, over);
	return OTP_POLL_MS;
}

static void usb_conn_temp_work(struct work_struct *work)
{
	struct otp_info *info = container_of(to_delayed_work(work),
					     struct otp_info, temp_work);
	int status = 0, delay = OTP_IDLE_MS;

	otp_info("schedule usb_conn_temp_work\n");

	if (otp_get_batt_int(POWER_SUPPLY_PROP_STATUS, &status) ||
	    status != POWER_SUPPLY_STATUS_CHARGING) {
		if (info->otp_active == 1) {
			gpio_set_value(info->chg_en_gpio, 0);
			info->otp_active = 0;
		}
	} else if (!info->usb_conn_therm) {
		info->usb_conn_therm = iio_channel_get(info->dev, "usb_conn_therm");
		if (IS_ERR(info->usb_conn_therm))
			info->usb_conn_therm = NULL;
		delay = OTP_POLL_MS;
	} else {
		delay = otp_usb_overtemp_detect(info);
	}

	queue_delayed_work(system_wq, &info->temp_work, msecs_to_jiffies(delay));
}

static int otp_parse_dt(struct otp_info *info)
{
	struct device_node *np = info->dev->of_node;
	int ret;

	otp_info("parse io-channel\n");
	if (of_property_match_string(np, "io-channel-names", "usb_conn_therm") >= 0) {
		otp_info("get io-channel\n");
		info->usb_conn_therm = iio_channel_get(info->dev, "usb_conn_therm");
		if (IS_ERR(info->usb_conn_therm)) {
			ret = PTR_ERR(info->usb_conn_therm);
			otp_info("get io-channel failed: %d\n", ret);
			if (ret == -EPROBE_DEFER)
				otp_info("usb_conn_therm channel unavailable, %d\n", ret);
			info->usb_conn_therm = NULL;
		}
	}

	otp_info("get charger enable gpio\n");
	info->chg_en_gpio = of_get_named_gpio(np, "chg-en-gpio", 0);
	if (!gpio_is_valid(info->chg_en_gpio)) {
		otp_info("%d gpio get failed\n", info->chg_en_gpio);
		info->chg_en_gpio = 0;
		return 0;
	}
	ret = gpio_request(info->chg_en_gpio, "chg-en-pin");
	if (ret) {
		otp_info("%d gpio request failed\n", info->chg_en_gpio);
		info->chg_en_gpio = 0;
		return 0;
	}
	gpio_direction_output(info->chg_en_gpio, 0);
	return 0;
}

static int otp_probe(struct platform_device *pdev)
{
	struct otp_info *info;

	pr_info("%s\n", __func__);
	info = devm_kzalloc(&pdev->dev, sizeof(*info), GFP_KERNEL);
	if (!info) {
		otp_info("otp_info create fail!\n");
		return -ENOMEM;
	}
	info->dev = &pdev->dev;
	platform_set_drvdata(pdev, info);

	otp_parse_dt(info);
	INIT_DELAYED_WORK(&info->temp_work, usb_conn_temp_work);
	queue_delayed_work(system_wq, &info->temp_work, msecs_to_jiffies(1000));
	pr_info("%s ok\n", __func__);
	return 0;
}

static int otp_remove(struct platform_device *pdev)
{
	struct otp_info *info = platform_get_drvdata(pdev);

	cancel_delayed_work_sync(&info->temp_work);
	if (info->usb_conn_therm)
		iio_channel_release(info->usb_conn_therm);
	if (info->chg_en_gpio)
		gpio_free(info->chg_en_gpio);
	return 0;
}

/* stock carries the match table without MODULE_DEVICE_TABLE (no aliases) */
static const struct of_device_id otp_match_table[] = {
	{ .compatible = "usb,otp" },
	{ },
};

static struct platform_driver otp_driver = {
	.probe = otp_probe,
	.remove = otp_remove,
	.driver = {
		.name = "usb,otp",
		.of_match_table = otp_match_table,
	},
};
module_platform_driver(otp_driver);

MODULE_DESCRIPTION("USB connector over-temperature protection (onn.)");
MODULE_LICENSE("GPL v2");

// SPDX-License-Identifier: GPL-2.0
/*
 * SGM41543D main charger ("boe_charge") as shipped by onn. (BOE) for the
 * onn. 11 Tablet Pro (SM6225). Pairs with the SGM41513 slave charger and the
 * Richtek TCPC (type_c_port0), and runs the "nopmi" software JEITA loop.
 *
 * Reconstructed for K2 from the stock vendor_dlkm sgm41543d_charger.ko: the
 * SG Micro SGM4154x register map over SMBus byte access, with the stock
 * register values, DT properties, power supplies ("sgm41543d-charger", "usb",
 * "ac"), the "usb-otg-vbus" regulator and the JEITA defaults the binary uses.
 * Interface-equivalent to stock; needs device test.
 */

#include <linux/debugfs.h>
#include <linux/delay.h>
#include <linux/gpio.h>
#include <linux/i2c.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_gpio.h>
#include <linux/pm_wakeup.h>
#include <linux/power_supply.h>
#include <linux/property.h>
#include <linux/regulator/consumer.h>
#include <linux/regulator/driver.h>
#include <linux/regulator/machine.h>
#include <linux/seq_file.h>
#include <linux/suspend.h>
#include <linux/usb/phy.h>

#include "sgm41513.h"

/* Richtek TCPC class (tcpc_class.ko) */
struct tcpc_device;
extern struct tcpc_device *tcpc_dev_get_by_name(const char *name);
extern bool tcpm_inquire_cc_polarity(struct tcpc_device *tcpc);

#define CHG_TAG			"boe_charge:"

#define REG_CTRL_0		0x00
#define  HIZ_EN			BIT(7)
#define  IINDPM_MASK		GENMASK(4, 0)
#define REG_CTRL_1		0x01
#define  OTG_EN			BIT(5)
#define  CHRG_EN		BIT(4)
#define REG_CTRL_2		0x02
#define  BOOST_LIM		BIT(7)
#define  ICHRG_MASK		GENMASK(5, 0)
#define REG_CTRL_3		0x03
#define  PRECHRG_MASK		GENMASK(7, 4)
#define  TERMCHRG_MASK		GENMASK(3, 0)
#define REG_CTRL_4		0x04
#define  VREG_MASK		GENMASK(7, 3)
#define  VRECHARGE		BIT(0)
#define REG_CTRL_5		0x05
#define  WDT_TIMER_MASK		GENMASK(5, 4)
#define REG_CTRL_6		0x06
#define  VAC_OVP_MASK		GENMASK(7, 6)
#define  VINDPM_MASK		GENMASK(3, 0)
#define REG_CTRL_7		0x07
#define  IINDET_EN		BIT(7)
#define  TMR2X_EN		BIT(4)
#define REG_STAT		0x08
#define  VBUS_STAT_MASK		GENMASK(7, 5)
#define  VBUS_OTG		0xe0
#define  VBUS_NONSTD		0xc0
#define  VBUS_UNKNOWN		0xa0
#define  VBUS_DCP		0x60
#define  VBUS_CDP		0x40
#define  VBUS_SDP		0x20
#define  CHG_STAT_MASK		GENMASK(4, 3)
#define  CHG_TERM		0x18
#define  PG_STAT		BIT(2)
#define  THERM_STAT		BIT(1)
#define  VSYS_STAT		BIT(0)
#define REG_FAULT		0x09
#define REG_CTRL_A		0x0a
#define  VBUS_GOOD		BIT(7)
#define  VINDPM_INT_MASK	BIT(1)
#define  IINDPM_INT_MASK	BIT(0)
#define REG_CTRL_B		0x0b
#define  PN_MASK		GENMASK(6, 3)
#define  PN_ID			0x48
#define REG_CTRL_D		0x0d
#define  DP_VSEL_MASK		GENMASK(4, 3)
#define  DM_VSEL_MASK		GENMASK(2, 1)
#define  JEITA_EN		BIT(0)
#define REG_INPUT_DET		0x0e
#define  INPUT_DET_DONE		BIT(7)
#define REG_CTRL_F		0x0f
#define  VINDPM_OS_MASK		GENMASK(1, 0)

#define VREG_MIN_UV		3856000
#define VREG_STEP_UV		32000
#define ICHRG_STEP_UA		60000
#define IINDPM_MIN_UA		100000
#define IINDPM_MAX_UA		3800000
#define VINDPM_MIN_UV		3900000
#define VINDPM_MAX_UV		12000000

enum jeita_state {
	JEITA_COLD,		/* below T1: no charging */
	JEITA_T1_T2,
	JEITA_NORMAL,		/* T2..T3 */
	JEITA_T3_T4,
	JEITA_HOT,		/* above T4: no charging */
};

struct sgm41543d_state {
	bool vsys_stat;
	bool therm_stat;
	bool online;
	u8 chrg_stat;
	u8 vbus_status;
	bool chrg_en;
	bool hiz_en;
	bool term_en;
	bool vbus_gd;
	u8 chrg_type;
	u8 health;
	u8 chrg_fault;
	u8 ntc_fault;
};

struct sgm41543d_init_data {
	u32 ilim;
	u32 vlim;
	u32 max_ichg;
	u32 max_vreg;
};

struct nopmi_chg_jeita_st {
	int state;
	int pre_state;
	int cv;
	int fcc;
	bool charging;
};

struct sgm41543d_jeita_cfg {
	bool enable_sw_jeita;
	int above_t4_cv;
	int t3_to_t4_cv;
	int t2_to_t3_cv;
	int t1_to_t2_cv;
	int normal_cv;
	int t4_thres;
	int t4_thres_minus_x;
	int t3_thres;
	int t3_thres_minus_x;
	int t2_thres;
	int t2_thres_plus_x;
	int t1_thres;
	int t1_thres_plus_x;
	int vbat_high_thres;
	u32 t3_to_t4_fcc[2];
	u32 t2_to_t3_fcc[2];
	u32 t1_to_t2_fcc[2];
};

struct sgm41543d_device {
	struct i2c_client *client;
	struct device *dev;
	struct power_supply *charger;
	struct power_supply *usb;
	struct power_supply *ac;
	struct mutex lock;
	struct mutex i2c_rw_lock;

	struct usb_phy *usb2_phy;
	struct notifier_block usb_nb;
	struct work_struct usb_work;
	unsigned long usb_event;

	struct sgm41543d_init_data init_data;
	struct sgm41543d_state state;
	struct regulator_dev *otg_rdev;

	struct delayed_work charge_detect_work;
	struct delayed_work charge_monitor_work;
	struct delayed_work exit_fastcharging_work;
	struct delayed_work charger_probe_work;
	struct notifier_block pm_nb;
	struct dentry *debug_root;
	bool sgm_suspend_flag;
	struct wakeup_source *charger_wakelock;
	int charge_enabled;
	int pd_active;
	int irq_gpio;
	int chg_en_gpio;
	int batt_temp;

	struct sgm41543d_jeita_cfg jeita;
	struct nopmi_chg_jeita_st *jeita_st;
	struct delayed_work jeita_work;
	struct power_supply *bms_psy;
	struct power_supply *main_psy;
	struct power_supply *sub_psy;

	struct regulator *dpdm_reg;
	struct mutex dpdm_lock;
	bool dpdm_enabled;
};

static struct sgm41543d_device *g_sgm;
static bool fast_charging;
static bool vbus_good_bak;
static int jeita_current_limit = 4000;

/* ---------------------------------------------------------------- i2c */

static int sgm41543d_read_reg(struct sgm41543d_device *sgm, u8 reg)
{
	int ret;

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_read_byte_data(sgm->client, reg);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0)
		pr_err(CHG_TAG "i2c read fail: can't read from reg 0x%02X\n", reg);
	return ret;
}

static int sgm41543d_update_bits(struct sgm41543d_device *sgm, u8 reg, u8 mask, u8 val)
{
	int ret;
	u8 tmp;

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_read_byte_data(sgm->client, reg);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0) {
		pr_err(CHG_TAG "i2c read fail: can't read from reg 0x%02X\n", reg);
		goto out;
	}
	tmp = (ret & ~mask) | (val & mask);

	mutex_lock(&sgm->i2c_rw_lock);
	ret = i2c_smbus_write_byte_data(sgm->client, reg, tmp);
	mutex_unlock(&sgm->i2c_rw_lock);
	if (ret < 0)
		pr_err(CHG_TAG "i2c write fail: can't write 0x%02X to reg 0x%02X: %d\n",
		       tmp, reg, ret);
out:
	if (ret < 0) {
		pr_err(CHG_TAG "Failed: reg=%02X, ret=%d\n", reg, ret);
		return ret;
	}
	return 0;
}

/* ---------------------------------------------------------- register ops */

static int sgm41543d_set_ichrg_curr(struct sgm41543d_device *sgm, unsigned int uA)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	uA = min(uA, sgm->init_data.max_ichg);
	return sgm41543d_update_bits(sgm, REG_CTRL_2, ICHRG_MASK, uA / ICHRG_STEP_UA);
}

static int sgm41543d_set_chrg_volt(struct sgm41543d_device *sgm, unsigned int uV)
{
	uV = min(uV, sgm->init_data.max_vreg);
	if (uV < VREG_MIN_UV)
		uV = VREG_MIN_UV;
	return sgm41543d_update_bits(sgm, REG_CTRL_4, VREG_MASK,
				     ((uV - VREG_MIN_UV) / VREG_STEP_UV) << 3);
}

static int sgm41543d_set_input_curr_lim(struct sgm41543d_device *sgm, unsigned int uA)
{
	if (uA < IINDPM_MIN_UA || uA > IINDPM_MAX_UA)
		return -EINVAL;
	return sgm41543d_update_bits(sgm, REG_CTRL_0, IINDPM_MASK,
				     (uA - IINDPM_MIN_UA) / 100000);
}

static int sgm41543d_set_vindpm_offset_os(struct sgm41543d_device *sgm, u8 os)
{
	int ret = sgm41543d_update_bits(sgm, REG_CTRL_F, VINDPM_OS_MASK, os);

	if (ret)
		pr_err("%s fail\n", __func__);
	return ret;
}

static int sgm41543d_set_input_volt_lim(struct sgm41543d_device *sgm, unsigned int vindpm)
{
	unsigned int offset;
	u8 os;
	int ret;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	if (vindpm < VINDPM_MIN_UV || vindpm > VINDPM_MAX_UV)
		return -EINVAL;

	if (vindpm < 5900000) {
		os = 0;
		offset = 3900000;
	} else if (vindpm < 7500000) {
		os = 1;
		offset = 5900000;
	} else if (vindpm < 10500000) {
		os = 2;
		offset = 7500000;
	} else {
		os = 3;
		offset = 10500000;
	}

	ret = sgm41543d_set_vindpm_offset_os(sgm, os);
	if (ret)
		return ret;
	return sgm41543d_update_bits(sgm, REG_CTRL_6, VINDPM_MASK, (vindpm - offset) / 100000);
}

static int sgm41543d_set_vac_ovp(struct sgm41543d_device *sgm)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	dev_notice(sgm->dev, "%s", __func__);
	return sgm41543d_update_bits(sgm, REG_CTRL_6, VAC_OVP_MASK, VAC_OVP_MASK);
}

static int sgm41543d_set_recharge_volt(struct sgm41543d_device *sgm, int mV)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	dev_notice(sgm->dev, "%s:%d", __func__, mV);
	return sgm41543d_update_bits(sgm, REG_CTRL_4, VRECHARGE, mV > 100 ? VRECHARGE : 0);
}

static int sgm41543d_set_hw_jeita_en(struct sgm41543d_device *sgm, bool en)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	dev_err(sgm->dev, "%s:%d", __func__, en);
	return sgm41543d_update_bits(sgm, REG_CTRL_D, JEITA_EN, en ? JEITA_EN : 0);
}

static int sgm41543d_set_hiz_en(struct sgm41543d_device *sgm, bool en)
{
	dev_err(sgm->dev, "%s:%d", __func__, en);
	return sgm41543d_update_bits(sgm, REG_CTRL_0, HIZ_EN, en ? HIZ_EN : 0);
}

static int sgm41543d_disable_charger(struct sgm41543d_device *sgm)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	pr_err("%s\n", __func__);
	return sgm41543d_update_bits(sgm, REG_CTRL_1, CHRG_EN, 0);
}

static int sgm41543d_enable_charger(struct sgm41543d_device *sgm)
{
	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	pr_err("%s\n", __func__);
	if (!sgm->charge_enabled) {
		pr_err("%s user discharging\n", __func__);
		return sgm41543d_disable_charger(sgm);
	}
	return sgm41543d_update_bits(sgm, REG_CTRL_1, CHRG_EN, CHRG_EN);
}

int sgm41543d_en_chg(bool en)
{
	if (!g_sgm) {
		pr_err("%s, g_sgm is NULL\n", __func__);
		return -1;
	}
	return en ? sgm41543d_enable_charger(g_sgm) : sgm41543d_disable_charger(g_sgm);
}
EXPORT_SYMBOL(sgm41543d_en_chg);

static int sgm41543d_get_state(struct sgm41543d_device *sgm, struct sgm41543d_state *st)
{
	int stat, fault, ctrl0, ctrl5, ctrla;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -1;
	}

	stat = sgm41543d_read_reg(sgm, REG_STAT);
	if (stat < 0)
		stat = sgm41543d_read_reg(sgm, REG_STAT);
	if (stat < 0) {
		pr_err("%s read SGM41543D_CHRG_STAT fail\n", __func__);
		return stat;
	}
	st->chrg_type = stat & VBUS_STAT_MASK;
	st->vbus_status = stat & VBUS_STAT_MASK;
	st->chrg_stat = stat & CHG_STAT_MASK;
	st->online = !!(stat & PG_STAT);
	st->therm_stat = !!(stat & THERM_STAT);
	st->vsys_stat = !!(stat & VSYS_STAT);
	pr_info("%s: reg8:0x%x, chrg_type:0x%x, vbus_status:0x%x, chrg_stat:%d, online:%d, therm_stat:%d\n",
		__func__, stat & 0xff, st->chrg_type, st->vbus_status, st->chrg_stat,
		st->online, st->therm_stat);

	fault = sgm41543d_read_reg(sgm, REG_FAULT);
	if (fault < 0) {
		pr_err("%s read SGM41543D_CHRG_FAULT fail\n", __func__);
		return fault;
	}
	st->chrg_fault = fault & 0xff;
	st->ntc_fault = fault & 0x7;
	st->health = fault & 0x7;

	ctrl0 = sgm41543d_read_reg(sgm, REG_CTRL_0);
	if (ctrl0 < 0) {
		pr_err("%s read SGM41543D_CHRG_CTRL_0 fail\n", __func__);
		return ctrl0;
	}
	st->hiz_en = !!(ctrl0 & HIZ_EN);

	ctrl5 = sgm41543d_read_reg(sgm, REG_CTRL_5);
	if (ctrl5 < 0) {
		pr_err("%s read SGM41543D_CHRG_CTRL_5 fail\n", __func__);
		return ctrl5;
	}
	st->term_en = !!(ctrl5 & BIT(7));

	ctrla = sgm41543d_read_reg(sgm, REG_CTRL_A);
	if (ctrla < 0) {
		pr_err("%s read SGM41543D_CHRG_CTRL_a fail\n", __func__);
		return ctrla;
	}
	st->vbus_gd = !!(ctrla & VBUS_GOOD);
	pr_info("%s: reg0:0x%x, reg5:0x%x, reg9:0x%x, reg10:0x%x\n", __func__,
		ctrl0 & 0xff, ctrl5 & 0xff, fault & 0xff, ctrla & 0xff);
	return 0;
}

static int sgm41543d_dump_register(struct sgm41543d_device *sgm)
{
	struct sgm41513_device *sub = get_subcharger();
	int i, ret;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	for (i = 0; i < 16; i++) {
		ret = sgm41543d_read_reg(sgm, i);
		if (ret < 0)
			continue;
		dev_info(sgm->dev, "reg%d = 0x%x\n", i, ret & 0xff);
	}
	if (sub)
		sgm41513_dump_register(sub);
	return 0;
}

/* --------------------------------------------------------- QC / DPDM */

static int qcom_request_dpdm(struct sgm41543d_device *sgm, bool enable)
{
	int rc = 0;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	if (!sgm->dpdm_reg) {
		dev_err(sgm->dev, "%s: sgm->dpdm_reg is NULL\n", __func__);
		return -EINVAL;
	}

	mutex_lock(&sgm->dpdm_lock);
	if (enable && !sgm->dpdm_enabled) {
		dev_info(sgm->dev, "%s: enabling DPDM regulator\n", __func__);
		rc = regulator_enable(sgm->dpdm_reg);
		if (rc < 0)
			dev_err(sgm->dev, "%s: Couldn't enable dpdm regulator rc=%d\n",
				__func__, rc);
		else
			sgm->dpdm_enabled = true;
	} else if (!enable && sgm->dpdm_enabled) {
		dev_info(sgm->dev, "%s: disabling DPDM regulator\n", __func__);
		rc = regulator_disable(sgm->dpdm_reg);
		if (rc < 0)
			dev_err(sgm->dev, "%s: Couldn't disable dpdm regulator rc=%d\n",
				__func__, rc);
		else
			sgm->dpdm_enabled = false;
	}
	mutex_unlock(&sgm->dpdm_lock);
	return rc;
}

static int sgm41543d_enable_qc20_hvdcp_9v(struct sgm41543d_device *sgm)
{
	int ret;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	/* DP 0.6V, DM HiZ, hold 1.5s, then DP 3.3V / DM 0.6V selects 9V */
	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DP_VSEL_MASK, 0x10);
	if (ret) {
		pr_err("sgm qc fail%s dp_val:0x%x\n", __func__, 0x10);
		return ret;
	}
	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DM_VSEL_MASK, 0);
	if (ret) {
		pr_err("sgm qc fail%s dm_val:0x%x\n", __func__, 0);
		return ret;
	}
	pr_err("sgm qc dpdm %s dp_val:0x%x, dm_val:0x%x\n", __func__, 0x10, 0);
	mdelay(1500);

	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DP_VSEL_MASK, 0x18);
	if (ret) {
		pr_err("sgm qc dp 3.3 fail%s dp_val:0x%x\n", __func__, 0x18);
		return ret;
	}
	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DM_VSEL_MASK, 0x04);
	if (ret) {
		pr_err("sgm qc dm 0.6v fail%s dm_val:0x%x\n", __func__, 0x04);
		return ret;
	}
	pr_err("sgm qc dpdm %s dp_val:0x%x, dm_val:0x%x\n", __func__, 0x18, 0x04);
	return 0;
}

static int sgm41543d_disable_qc20_hvdcp_9v(struct sgm41543d_device *sgm)
{
	int ret;

	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DM_VSEL_MASK, 0);
	if (ret) {
		pr_err("sgm qc fail%s dm_val:0x%x\n", __func__, 0);
		return ret;
	}
	mdelay(1500);
	ret = sgm41543d_update_bits(sgm, REG_CTRL_D, DP_VSEL_MASK, 0);
	if (ret) {
		pr_err("sgm qc dp fail%s dp_val:0x%x\n", __func__, 0);
		return ret;
	}
	pr_err("sgm qc dpdm %s dp_val:0x%x, dm_val:0x%x\n", __func__, 0, 0);
	return 0;
}

/* ----------------------------------------------------- charger type */

static const int vbus_psy_type[] = {
	POWER_SUPPLY_TYPE_USB, POWER_SUPPLY_TYPE_USB_CDP, POWER_SUPPLY_TYPE_USB_DCP,
	POWER_SUPPLY_TYPE_UNKNOWN, POWER_SUPPLY_TYPE_UNKNOWN, POWER_SUPPLY_TYPE_UNKNOWN,
};

static const int vbus_usb_type[] = {
	POWER_SUPPLY_USB_TYPE_SDP, POWER_SUPPLY_USB_TYPE_CDP, POWER_SUPPLY_USB_TYPE_DCP,
	POWER_SUPPLY_USB_TYPE_UNKNOWN, POWER_SUPPLY_USB_TYPE_UNKNOWN,
	POWER_SUPPLY_USB_TYPE_APPLE_BRICK_ID,
};

static struct power_supply_desc sgm41543d_power_supply_desc;

static int get_charger_type(struct sgm41543d_device *sgm, int *usb_type)
{
	unsigned int idx = (sgm->state.vbus_status >> 5) - 1;
	int type = POWER_SUPPLY_TYPE_UNKNOWN;
	int utype = POWER_SUPPLY_USB_TYPE_UNKNOWN;

	if (idx < ARRAY_SIZE(vbus_psy_type)) {
		type = vbus_psy_type[idx];
		utype = vbus_usb_type[idx];
	}
	if (sgm->pd_active)
		type = POWER_SUPPLY_TYPE_USB_PD;
	sgm41543d_power_supply_desc.type = type;
	pr_info("%s: type:%d, usb_type:%d, pd_active:%d online:%d\n", __func__,
		type, utype, sgm->pd_active, sgm->state.online);

	if (sgm->state.online && sgm->state.vbus_status == VBUS_UNKNOWN) {
		pr_err("%s why here\n", __func__);
		sgm41543d_power_supply_desc.type = POWER_SUPPLY_TYPE_USB_PD_DRP;
	}
	if (usb_type)
		*usb_type = utype;
	return sgm41543d_power_supply_desc.type;
}

static void sgm41543d_apply_limits(struct sgm41543d_device *sgm, int ilim, int ichg)
{
	struct sgm41513_device *sub = get_subcharger();
	union power_supply_propval val;

	if (sgm->pd_active == 1 && sub) {
		/* split between main and slave charger */
		sgm41513_enable_charger(sub);
		if (ilim >= 200000)
			sgm41543d_set_input_curr_lim(sgm, ilim / 2);
		sgm41543d_set_ichrg_curr(sgm, ichg / 2);

		sgm->sub_psy = power_supply_get_by_name("sgm41513-charger");
		if (!sgm->sub_psy) {
			pr_err("sgm41513-charger supply not found, defer probe\n");
			return;
		}
		val.intval = ilim / 2 / 1000;
		power_supply_set_property(sgm->sub_psy, POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT, &val);
		val.intval = ichg / 2 / 1000;
		power_supply_set_property(sgm->sub_psy, POWER_SUPPLY_PROP_CURRENT_NOW, &val);
		power_supply_put(sgm->sub_psy);
		return;
	}

	if (ilim >= IINDPM_MIN_UA && ilim <= 1600000)
		sgm41543d_set_input_curr_lim(sgm, ilim);
	sgm41543d_set_ichrg_curr(sgm, ichg);
}

static void charger_detect_work_func(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(to_delayed_work(work),
					struct sgm41543d_device, charge_detect_work);
	struct sgm41513_device *sub = get_subcharger();
	int ilim = 500000, ichg = 500000;
	int ret, ctrla;

	if (!sgm) {
		pr_err("%s: sgm is NULL\n", __func__);
		return;
	}

	ret = sgm41543d_get_state(sgm, &sgm->state);
	mutex_lock(&sgm->lock);
	mutex_unlock(&sgm->lock);
	if (ret)
		return;
	get_charger_type(sgm, NULL);

	if (!sgm->state.vbus_gd) {
		if (sub)
			sgm41513_disable_charger(sub);
		dev_err(sgm->dev, "sgm Vbus not present, disable charge\n");
		fast_charging = false;
		sgm41543d_disable_charger(sgm);
		if (sgm->jeita_st)
			cancel_delayed_work_sync(&sgm->jeita_work);
		sgm->pd_active = 0;
		__pm_relax(sgm->charger_wakelock);
		goto out;
	}
	if (!sgm->state.online) {
		dev_err(sgm->dev, "sgm Vbus not online\n");
		fast_charging = false;
		__pm_relax(sgm->charger_wakelock);
		goto out;
	}

	__pm_stay_awake(sgm->charger_wakelock);

	if (sgm->pd_active) {
		pr_err("SGM41543D charger type: PD\n");
		ilim = 2200000;
		ichg = 6000000;
		fast_charging = true;
		queue_delayed_work(system_wq, &sgm->exit_fastcharging_work,
				   msecs_to_jiffies(10000));
	} else {
		switch (sgm->state.vbus_status) {
		case VBUS_SDP:
			pr_err("SGM41543D charger type: SDP\n");
			ilim = 500000;
			ichg = 500000;
			break;
		case VBUS_CDP:
			pr_err("SGM41543D charger type: CDP\n");
			ilim = 1500000;
			ichg = 1500000;
			break;
		case VBUS_DCP:
			pr_err("SGM41543D charger type: DCP\n");
			ilim = 2000000;
			ichg = 2000000;
			ctrla = sgm41543d_read_reg(sgm, REG_CTRL_A);
			if (ctrla >= 0 && (ctrla & BIT(6))) {
				pr_err("SGM41543D hvdcp charger type: DCP can select up volt\n");
				if (!fast_charging) {
					fast_charging = false;
					if (sgm41543d_enable_qc20_hvdcp_9v(sgm))
						pr_err("sgm qc fail\n");
					else
						ilim = 2000000;
				}
			}
			break;
		case VBUS_UNKNOWN:
			pr_err("SGM41543D charger type: UNKNOWN\n");
			break;
		case VBUS_NONSTD:
			pr_err("SGM41543D charger type: NON_STANDARD\n");
			ilim = 1200000;
			ichg = 1500000;
			break;
		case VBUS_OTG:
			pr_err("SGM41543D OTG mode do nothing\n");
			goto out;
		default:
			pr_err("SGM41543D charger type: default\n");
			break;
		}
	}

	sgm41543d_apply_limits(sgm, ilim, ichg);
	queue_delayed_work(system_wq, &sgm->charge_monitor_work, msecs_to_jiffies(1000));
	if (sgm->jeita_st)
		queue_delayed_work(system_wq, &sgm->jeita_work, 0);
	sgm41543d_dump_register(sgm);
out:
	power_supply_changed(sgm->charger);
	power_supply_changed(sgm->usb);
	pr_err("%s zff.\n", __func__);
}

static void charger_monitor_work_func(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(to_delayed_work(work),
					struct sgm41543d_device, charge_monitor_work);

	if (!sgm) {
		pr_err("Cann't get sgm \n");
		return;
	}
	sgm41543d_dump_register(sgm);
	if (sgm41543d_get_state(sgm, &sgm->state))
		return;
	mutex_lock(&sgm->lock);
	mutex_unlock(&sgm->lock);
	get_charger_type(sgm, NULL);

	if (sgm->state.online && sgm->state.vbus_status != VBUS_OTG) {
		power_supply_changed(sgm->charger);
		power_supply_changed(sgm->usb);
	}
	if (sgm->state.vbus_gd)
		queue_delayed_work(system_wq, &sgm->charge_monitor_work,
				   msecs_to_jiffies(10000));
}

static void exit_fastcharging_work_func(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(to_delayed_work(work),
					struct sgm41543d_device, exit_fastcharging_work);
	union power_supply_propval val = {0};
	struct power_supply *batt;
	bool online = sgm->state.online;

	batt = power_supply_get_by_name("battery");
	if (!batt)
		return;
	power_supply_get_property(batt, POWER_SUPPLY_PROP_CAPACITY, &val);
	power_supply_put(batt);

	if (val.intval > 90 && fast_charging && sgm->pd_active != 1) {
		sgm41543d_disable_qc20_hvdcp_9v(sgm);
		fast_charging = false;
		pr_err("sgm41543d %s\n", __func__);
	}
	if (online)
		queue_delayed_work(system_wq, &sgm->exit_fastcharging_work,
				   msecs_to_jiffies(10000));
}

static void charger_probe_func(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(to_delayed_work(work),
					struct sgm41543d_device, charger_probe_work);

	pr_err("%s init\n", __func__);
	charger_detect_work_func(&sgm->charge_detect_work.work);
}

/* -------------------------------------------------------- SW JEITA */

static int nopmi_chg_jeita_set_charger_enabled(struct sgm41543d_device *sgm, bool en)
{
	int ret;

	ret = sgm41543d_en_chg(en);
	if (ret)
		goto err;
	if (!fast_charging && sgm->pd_active == 1) {
		ret = sgm41513_en_chg(en);
		if (ret)
			goto err;
	}
	pr_err("psw end %s:enabled is %d\n", __func__, en);
	return 0;
err:
	pr_err("couldn't set voltage enabled, ret=%d\n", ret);
	return ret;
}

static int nopmi_chg_set_cv(struct sgm41543d_device *sgm, int cv_mv)
{
	union power_supply_propval val = { .intval = cv_mv };
	int ret;

	sgm->main_psy = power_supply_get_by_name("sgm41543d-charger");
	if (!sgm->main_psy) {
		pr_err("sgm41543d-charger supply not found, defer probe\n");
		return -ENODEV;
	}
	ret = power_supply_set_property(sgm->main_psy, POWER_SUPPLY_PROP_VOLTAGE_NOW, &val);
	power_supply_put(sgm->main_psy);
	if (ret < 0)
		goto err;

	sgm->sub_psy = power_supply_get_by_name("sgm41513-charger");
	if (!sgm->sub_psy) {
		pr_err("sgm41513-charger supply not found, defer probe\n");
		return -ENODEV;
	}
	ret = power_supply_set_property(sgm->sub_psy, POWER_SUPPLY_PROP_VOLTAGE_NOW, &val);
	power_supply_put(sgm->sub_psy);
	if (ret >= 0)
		return 0;
err:
	pr_err("couldn't set voltage property, ret=%d\n", ret);
	return ret;
}

static int nopmi_chg_set_fcc(struct sgm41543d_device *sgm, int fcc_ma)
{
	union power_supply_propval val = { .intval = fcc_ma };
	int ret;

	if (!sgm->pd_active || fast_charging) {
		sgm->main_psy = power_supply_get_by_name("sgm41543d-charger");
		if (!sgm->main_psy) {
			pr_err("sgm41543d-charger supply not found, defer probe\n");
			return -ENODEV;
		}
		ret = power_supply_set_property(sgm->main_psy, POWER_SUPPLY_PROP_CURRENT_NOW, &val);
		power_supply_put(sgm->main_psy);
	} else {
		val.intval = fcc_ma / 2;
		sgm->main_psy = power_supply_get_by_name("sgm41543d-charger");
		if (!sgm->main_psy) {
			pr_err("sgm41543d-charger supply not found, defer probe\n");
			return -ENODEV;
		}
		ret = power_supply_set_property(sgm->main_psy, POWER_SUPPLY_PROP_CURRENT_NOW, &val);
		power_supply_put(sgm->main_psy);
		if (ret >= 0) {
			sgm->sub_psy = power_supply_get_by_name("sgm41513-charger");
			if (!sgm->sub_psy) {
				pr_err("sgm41513-charger supply not found, defer probe\n");
				return -ENODEV;
			}
			ret = power_supply_set_property(sgm->sub_psy,
							POWER_SUPPLY_PROP_CURRENT_NOW, &val);
			power_supply_put(sgm->sub_psy);
		}
	}
	if (ret < 0)
		pr_err("couldn't set current property, ret=%d\n", ret);
	return ret;
}

static void nopmi_chg_handle_jeita_current(struct sgm41543d_device *sgm)
{
	struct sgm41543d_jeita_cfg *cfg = &sgm->jeita;
	struct nopmi_chg_jeita_st *st = sgm->jeita_st;
	int temp = sgm->batt_temp;
	bool charging = true;
	int cv;

	if (!st) {
		pr_err("%s param point error !!\n", __func__);
		return;
	}
	st->pre_state = st->state;

	if (temp >= cfg->t4_thres) {
		pr_err("[SW_JEITA] Battery Over high Temperature(%d) !!\n", cfg->t4_thres);
		st->state = JEITA_HOT;
		charging = false;
	} else if (temp > cfg->t3_thres) {
		if (st->pre_state == JEITA_HOT && temp >= cfg->t4_thres_minus_x) {
			pr_err("[SW_JEITA] Battery Temperature between %d and %d,not allow charging yet!!\n",
			       cfg->t4_thres_minus_x, cfg->t4_thres);
			charging = false;
		} else {
			pr_err("[SW_JEITA] Battery Temperature between %d and %d !!\n",
			       cfg->t3_thres, cfg->t4_thres);
			st->state = JEITA_T3_T4;
			jeita_current_limit = cfg->t3_to_t4_fcc[1];
		}
	} else if (temp >= cfg->t2_thres) {
		if ((st->pre_state == JEITA_T3_T4 && temp >= cfg->t3_thres_minus_x) ||
		    (st->pre_state == JEITA_T1_T2 && temp <= cfg->t2_thres_plus_x)) {
			pr_err("[SW_JEITA] Battery Temperature not recovery to normal temperature charging mode yet!!\n");
		} else {
			pr_err("[SW_JEITA] Battery Normal Temperature between %d and %d !!\n",
			       cfg->t2_thres, cfg->t3_thres);
			st->state = JEITA_NORMAL;
			jeita_current_limit = cfg->t2_to_t3_fcc[1];
		}
	} else if (temp >= cfg->t1_thres) {
		if (st->pre_state == JEITA_COLD && temp <= cfg->t1_thres_plus_x) {
			pr_err("[SW_JEITA] Battery Temperature between %d and %d,not allow charging yet!!\n",
			       cfg->t1_thres, cfg->t1_thres_plus_x);
			charging = false;
		} else {
			pr_err("[SW_JEITA] Battery Temperature between %d and %d !!\n",
			       cfg->t1_thres, cfg->t2_thres);
			st->state = JEITA_T1_T2;
			jeita_current_limit = cfg->t1_to_t2_fcc[1];
		}
	} else {
		pr_err("[SW_JEITA] Battery below low Temperature(%d) !!\n", cfg->t1_thres);
		st->state = JEITA_COLD;
		charging = false;
	}

	if (charging && jeita_current_limit > 0)
		nopmi_chg_set_fcc(sgm, jeita_current_limit);

	switch (st->state) {
	case JEITA_T1_T2:
		cv = cfg->t1_to_t2_cv;
		break;
	case JEITA_NORMAL:
		cv = cfg->normal_cv;
		break;
	case JEITA_T3_T4:
		cv = cfg->t3_to_t4_cv;
		break;
	case JEITA_HOT:
		cv = cfg->above_t4_cv;
		break;
	default:
		cv = cfg->t2_to_t3_cv;
		break;
	}
	st->cv = cv;
	if (nopmi_chg_set_cv(sgm, cv))
		pr_err("Couldn't set cv to %d, rc:%d\n", cv, -EINVAL);

	pr_err("[SW_JEITA]preState:%d newState:%d tmp:%d cv:%d,%d jeita_current_limit:%d\n",
	       st->pre_state, st->state, temp, cv, st->cv, jeita_current_limit);

	if (charging != st->charging) {
		if (!nopmi_chg_jeita_set_charger_enabled(sgm, charging))
			st->charging = charging;
	}
}

static void nopmi_chg_jeita_workfunc(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(to_delayed_work(work),
					struct sgm41543d_device, jeita_work);
	union power_supply_propval val = {0};
	int ret;

	pr_err("2024.07.16 psw %s:\n", __func__);
	if (!sgm->jeita_st) {
		pr_err("%s chg_jeita point error !!\n", __func__);
		return;
	}

	sgm->bms_psy = power_supply_get_by_name("battery");
	if (!sgm->bms_psy) {
		pr_err("bms supply not found, defer probe\n");
		goto requeue;
	}
	ret = power_supply_get_property(sgm->bms_psy, POWER_SUPPLY_PROP_TEMP, &val);
	power_supply_put(sgm->bms_psy);
	if (ret < 0) {
		pr_err("couldn't read temperature property, ret=%d\n", ret);
		goto requeue;
	}
	sgm->batt_temp = val.intval / 10;
	nopmi_chg_handle_jeita_current(sgm);
requeue:
	queue_delayed_work(system_wq, &sgm->jeita_work, msecs_to_jiffies(10000));
}

static void nopmi_chg_jeita_init(struct sgm41543d_device *sgm)
{
	pr_err("2022.01.17 psw %s : start\n", __func__);
	if (sgm->jeita_st)
		return;
	sgm->jeita_st = kzalloc(sizeof(*sgm->jeita_st), GFP_KERNEL);
	if (!sgm->jeita_st) {
		pr_err(" nopmi_chg_jeita_init Failed to allocate memory\n");
		return;
	}
	sgm->jeita_st->state = JEITA_NORMAL;
	sgm->jeita_st->charging = true;
	INIT_DELAYED_WORK(&sgm->jeita_work, nopmi_chg_jeita_workfunc);
}

static void nopmi_chg_jeita_deinit(struct sgm41543d_device *sgm)
{
	pr_err("2022.01.17 psw %s : start\n", __func__);
	if (!sgm->jeita_st)
		return;
	cancel_delayed_work_sync(&sgm->jeita_work);
	kfree(sgm->jeita_st);
	sgm->jeita_st = NULL;
}

/* ----------------------------------------------------- notifiers/irq */

static void sgm41543d_usb_work(struct work_struct *work)
{
	struct sgm41543d_device *sgm = container_of(work, struct sgm41543d_device, usb_work);

	if (!sgm->usb_event)
		power_supply_changed(sgm->charger);
	else
		dev_err(sgm->dev, "Error switching to charger mode.\n");
}

static int sgm41543d_usb_notifier(struct notifier_block *nb, unsigned long val, void *priv)
{
	struct sgm41543d_device *sgm = container_of(nb, struct sgm41543d_device, usb_nb);

	sgm->usb_event = val;
	queue_work(system_power_efficient_wq, &sgm->usb_work);
	return NOTIFY_OK;
}

static irqreturn_t sgm41543d_irq_handler_thread(int irq, void *private)
{
	struct sgm41543d_device *sgm = private;
	bool vbus_gd, det_done = false;
	int ret;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return IRQ_HANDLED;
	}

	ret = sgm41543d_read_reg(sgm, REG_CTRL_A);
	if (ret < 0)
		return IRQ_HANDLED;
	vbus_gd = !!(ret & VBUS_GOOD);

	if (vbus_gd != vbus_good_bak) {
		if (qcom_request_dpdm(sgm, vbus_gd) < 0)
			dev_err(sgm->dev, vbus_gd ? "%s: enable dpdm fail\n" :
				"%s: disable dpdm fail\n", __func__);
	}
	vbus_good_bak = vbus_gd;

	ret = sgm41543d_read_reg(sgm, REG_INPUT_DET);
	if (ret >= 0)
		det_done = !(ret & INPUT_DET_DONE);
	dev_info(sgm->dev, "%s: vbus_gd:%d, input_det_done = %d vbus_good_bak:%d\n",
		 __func__, vbus_gd, det_done, vbus_good_bak);

	if (!sgm->sgm_suspend_flag && (det_done || !vbus_gd))
		queue_delayed_work(system_wq, &sgm->charge_detect_work, msecs_to_jiffies(1000));
	return IRQ_HANDLED;
}

static int sgm41543d_suspend_notifier(struct notifier_block *nb, unsigned long event,
				      void *dummy)
{
	struct sgm41543d_device *sgm = container_of(nb, struct sgm41543d_device, pm_nb);

	switch (event) {
	case PM_SUSPEND_PREPARE:
		pr_err("sgm41543d PM_SUSPEND \n");
		cancel_delayed_work_sync(&sgm->charge_monitor_work);
		sgm->sgm_suspend_flag = true;
		return NOTIFY_OK;
	case PM_POST_SUSPEND:
		pr_err("sgm41543d PM_RESUME \n");
		queue_delayed_work(system_wq, &sgm->charge_monitor_work, 0);
		sgm->sgm_suspend_flag = false;
		return NOTIFY_OK;
	default:
		return NOTIFY_DONE;
	}
}

/* -------------------------------------------------------- debugfs */

static int dump_reg_show(struct seq_file *m, void *data)
{
	struct sgm41543d_device *sgm = m->private;
	int i, ret;

	for (i = 0; i < 12; i++) {
		ret = sgm41543d_read_reg(sgm, i);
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

static void create_debugfs_entry(struct sgm41543d_device *sgm)
{
	sgm->debug_root = debugfs_create_dir("sgm41543d", NULL);
	if (!sgm->debug_root) {
		dev_err(sgm->dev, "Failed to create debug dir\n");
		return;
	}
	debugfs_create_file("dump_reg", 0444, sgm->debug_root, sgm, &dump_reg_ops);
}

/* ------------------------------------------------------- OTG vbus */

static int sgm41543d_enable_vbus(struct regulator_dev *rdev)
{
	struct sgm41543d_device *sgm = rdev_get_drvdata(rdev);
	struct sgm41513_device *sub = get_subcharger();

	if (sub)
		sgm41513_disable_charger(sub);
	return sgm41543d_update_bits(sgm, REG_CTRL_1, OTG_EN, OTG_EN);
}

static int sgm41543d_disable_vbus(struct regulator_dev *rdev)
{
	struct sgm41543d_device *sgm = rdev_get_drvdata(rdev);
	struct sgm41513_device *sub = get_subcharger();
	int ret;

	ret = sgm41543d_update_bits(sgm, REG_CTRL_1, OTG_EN, 0);
	if (sub)
		sgm41513_enable_charger(sub);
	return ret;
}

static int sgm41543d_is_enabled_vbus(struct regulator_dev *rdev)
{
	struct sgm41543d_device *sgm = rdev_get_drvdata(rdev);
	int ret = sgm41543d_read_reg(sgm, REG_CTRL_1);

	if (ret < 0)
		return ret;
	return !!(ret & OTG_EN);
}

static const struct regulator_ops sgm41543d_vbus_ops = {
	.enable = sgm41543d_enable_vbus,
	.disable = sgm41543d_disable_vbus,
	.is_enabled = sgm41543d_is_enabled_vbus,
};

static struct regulator_desc sgm41543d_otg_rdesc = {
	.of_match = "usb-otg-vbus",
	.name = "usb-otg-vbus",
	.ops = &sgm41543d_vbus_ops,
	.owner = THIS_MODULE,
	.type = REGULATOR_VOLTAGE,
	.fixed_uV = 5000000,
	.n_voltages = 1,
};

static int sgm41543d_vbus_regulator_register(struct sgm41543d_device *sgm)
{
	struct regulator_config config = {
		.dev = sgm->dev,
		.driver_data = sgm,
	};

	sgm->otg_rdev = devm_regulator_register(sgm->dev, &sgm41543d_otg_rdesc, &config);
	if (IS_ERR(sgm->otg_rdev)) {
		pr_info("%s: register otg regulator failed (%d)\n", __func__,
			(int)PTR_ERR(sgm->otg_rdev));
		return PTR_ERR(sgm->otg_rdev);
	}
	sgm->otg_rdev->constraints->valid_ops_mask |= REGULATOR_CHANGE_STATUS;
	return 0;
}

/* -------------------------------------------------- power supplies */

static enum power_supply_property sgm41543d_power_supply_props[] = {
	POWER_SUPPLY_PROP_STATUS,
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_CURRENT_MAX,
	POWER_SUPPLY_PROP_CURRENT_NOW,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX,
	POWER_SUPPLY_PROP_INPUT_POWER_LIMIT,
};

static int sgm41543d_charger_get_property(struct power_supply *psy,
					  enum power_supply_property psp,
					  union power_supply_propval *val)
{
	struct sgm41543d_device *sgm = power_supply_get_drvdata(psy);
	struct sgm41543d_state st;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	mutex_lock(&sgm->lock);
	st = sgm->state;
	mutex_unlock(&sgm->lock);

	switch (psp) {
	case POWER_SUPPLY_PROP_STATUS:
		if (!st.vbus_status || st.vbus_status == VBUS_OTG)
			val->intval = POWER_SUPPLY_STATUS_DISCHARGING;
		else if (st.chrg_stat == CHG_TERM ||
			 sgm41513_get_charger_full_status())
			val->intval = POWER_SUPPLY_STATUS_FULL;
		else if (!st.chrg_stat)
			val->intval = POWER_SUPPLY_STATUS_NOT_CHARGING;
		else
			val->intval = POWER_SUPPLY_STATUS_CHARGING;
		break;
	case POWER_SUPPLY_PROP_ONLINE:
		val->intval = sgm->charge_enabled ? st.online : 0;
		break;
	case POWER_SUPPLY_PROP_PRESENT:
		val->intval = st.vbus_gd;
		break;
	case POWER_SUPPLY_PROP_CURRENT_MAX:
		val->intval = sgm->pd_active ? 2200000 : 1500000;
		break;
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		val->intval = 2500;
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX:
		val->intval = sgm->pd_active ? 9000000 : 5000000;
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
	case POWER_SUPPLY_PROP_TYPE:
		val->intval = sgm41543d_power_supply_desc.type;
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static int sgm41543d_charger_set_property(struct power_supply *psy,
					  enum power_supply_property psp,
					  const union power_supply_propval *val)
{
	struct sgm41543d_device *sgm = power_supply_get_drvdata(psy);

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}

	switch (psp) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
		return sgm41543d_set_chrg_volt(sgm, val->intval * 1000);
	case POWER_SUPPLY_PROP_CURRENT_NOW:
		if (val->intval < 0)
			return -EINVAL;
		return sgm41543d_set_ichrg_curr(sgm, val->intval * 1000);
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX:
		if (val->intval * 1000 >= 3854000 && sgm->state.vbus_status == VBUS_SDP)
			return 0;
		return sgm41543d_set_ichrg_curr(sgm, val->intval * 1000);
	case POWER_SUPPLY_PROP_INPUT_POWER_LIMIT:
		sgm->charge_enabled = val->intval;
		return val->intval ? sgm41543d_enable_charger(sgm) :
				     sgm41543d_disable_charger(sgm);
	default:
		return -EINVAL;
	}
}

static int sgm41543d_property_is_writeable(struct power_supply *psy,
					   enum power_supply_property psp)
{
	switch (psp) {
	case POWER_SUPPLY_PROP_VOLTAGE_NOW:
	case POWER_SUPPLY_PROP_CURRENT_NOW:
	case POWER_SUPPLY_PROP_CONSTANT_CHARGE_CURRENT_MAX:
	case POWER_SUPPLY_PROP_INPUT_POWER_LIMIT:
		return 1;
	default:
		return 0;
	}
}

static struct power_supply_desc sgm41543d_power_supply_desc = {
	.name = "sgm41543d-charger",
	.type = POWER_SUPPLY_TYPE_UNKNOWN,
	.properties = sgm41543d_power_supply_props,
	.num_properties = ARRAY_SIZE(sgm41543d_power_supply_props),
	.get_property = sgm41543d_charger_get_property,
	.set_property = sgm41543d_charger_set_property,
	.property_is_writeable = sgm41543d_property_is_writeable,
};

static enum power_supply_usb_type sgm41543d_usb_types[] = {
	POWER_SUPPLY_USB_TYPE_UNKNOWN,
	POWER_SUPPLY_USB_TYPE_SDP,
	POWER_SUPPLY_USB_TYPE_DCP,
	POWER_SUPPLY_USB_TYPE_CDP,
	POWER_SUPPLY_USB_TYPE_ACA,
};

static enum power_supply_property sgm41543d_usb_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
	POWER_SUPPLY_PROP_USB_TYPE,
	POWER_SUPPLY_PROP_CURRENT_MAX,
	POWER_SUPPLY_PROP_VOLTAGE_MAX,
	POWER_SUPPLY_PROP_TEMP_AMBIENT,			/* pd_active (rt_pd_manager) */
	POWER_SUPPLY_PROP_TEMP_AMBIENT_ALERT_MIN,	/* CC polarity */
};

static int sgm41543d_usb_get_property(struct power_supply *psy,
				      enum power_supply_property psp,
				      union power_supply_propval *val)
{
	struct sgm41543d_device *sgm = power_supply_get_drvdata(psy);
	struct tcpc_device *tcpc = tcpc_dev_get_by_name("type_c_port0");
	u8 vbus;

	if (!sgm || !tcpc) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	mutex_lock(&sgm->lock);
	vbus = sgm->state.vbus_status;
	mutex_unlock(&sgm->lock);

	switch (psp) {
	case POWER_SUPPLY_PROP_ONLINE:
		if (!sgm->charge_enabled)
			val->intval = 0;
		else
			val->intval = (vbus == VBUS_SDP || vbus == VBUS_CDP);
		break;
	case POWER_SUPPLY_PROP_VOLTAGE_MAX:
		val->intval = 5000000;
		break;
	case POWER_SUPPLY_PROP_CURRENT_MAX:
		val->intval = 500000;
		break;
	case POWER_SUPPLY_PROP_TEMP_AMBIENT:
		val->intval = sgm->pd_active;
		break;
	case POWER_SUPPLY_PROP_TEMP_AMBIENT_ALERT_MIN:
		val->intval = tcpm_inquire_cc_polarity(tcpc) & 1;
		break;
	case POWER_SUPPLY_PROP_USB_TYPE:
		get_charger_type(sgm, &val->intval);
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static int sgm41543d_usb_set_property(struct power_supply *psy,
				      enum power_supply_property psp,
				      const union power_supply_propval *val)
{
	struct sgm41543d_device *sgm = power_supply_get_drvdata(psy);

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	if (psp != POWER_SUPPLY_PROP_TEMP_AMBIENT)
		return -EINVAL;
	pr_err("%s pd_active:%d\n", __func__, val->intval);
	sgm->pd_active = val->intval;
	return 0;
}

static int sgm41543d_usb_property_is_writeable(struct power_supply *psy,
					       enum power_supply_property psp)
{
	return psp == POWER_SUPPLY_PROP_TEMP_AMBIENT;
}

static const struct power_supply_desc sgm41543d_usb_desc = {
	.name = "usb",
	.type = POWER_SUPPLY_TYPE_USB,
	.usb_types = sgm41543d_usb_types,
	.num_usb_types = ARRAY_SIZE(sgm41543d_usb_types),
	.properties = sgm41543d_usb_props,
	.num_properties = ARRAY_SIZE(sgm41543d_usb_props),
	.get_property = sgm41543d_usb_get_property,
	.set_property = sgm41543d_usb_set_property,
	.property_is_writeable = sgm41543d_usb_property_is_writeable,
};

static enum power_supply_property sgm41543d_ac_props[] = {
	POWER_SUPPLY_PROP_ONLINE,
};

static int sgm41543d_ac_get_property(struct power_supply *psy,
				     enum power_supply_property psp,
				     union power_supply_propval *val)
{
	struct sgm41543d_device *sgm = power_supply_get_drvdata(psy);
	u8 vbus;

	if (!sgm) {
		pr_err("%s param point error !!\n", __func__);
		return -EINVAL;
	}
	mutex_lock(&sgm->lock);
	vbus = sgm->state.vbus_status;
	mutex_unlock(&sgm->lock);

	if (psp != POWER_SUPPLY_PROP_ONLINE)
		return -EINVAL;
	if (!sgm->charge_enabled)
		val->intval = 0;
	else
		val->intval = vbus && vbus != VBUS_OTG && vbus != VBUS_CDP &&
			      vbus != VBUS_SDP;
	return 0;
}

static struct power_supply_desc sgm41543d_ac_desc = {
	.name = "ac",
	.type = POWER_SUPPLY_TYPE_MAINS,
	.properties = sgm41543d_ac_props,
	.num_properties = ARRAY_SIZE(sgm41543d_ac_props),
	.get_property = sgm41543d_ac_get_property,
};

static char *sgm41543d_supplied_to[] = { "battery" };

static int sgm41543d_power_supply_init(struct sgm41543d_device *sgm)
{
	struct power_supply_config cfg = {
		.drv_data = sgm,
		.of_node = sgm->dev->of_node,
		.supplied_to = sgm41543d_supplied_to,
		.num_supplicants = ARRAY_SIZE(sgm41543d_supplied_to),
	};

	sgm->charger = power_supply_register(sgm->dev, &sgm41543d_power_supply_desc, &cfg);
	if (IS_ERR(sgm->charger))
		goto err;
	sgm->usb = power_supply_register(sgm->dev, &sgm41543d_usb_desc, &cfg);
	if (IS_ERR(sgm->usb))
		goto err;
	sgm->ac = power_supply_register(sgm->dev, &sgm41543d_ac_desc, &cfg);
	if (IS_ERR(sgm->ac))
		goto err;
	return 0;
err:
	dev_err(sgm->dev, "wph:Failed to register power supply\n");
	return -EINVAL;
}

/* --------------------------------------------------------------- DT */

#define JEITA_PROP(name, field, def, label)					\
	do {									\
		if (device_property_read_u32(sgm->dev, name, &v) < 0) {		\
			pr_err("use default " label ":%d\n", def);		\
			v = def;						\
		}								\
		cfg->field = v;							\
	} while (0)

#define JEITA_FCC(name, field, def, label)					\
	do {									\
		if (of_property_read_u32_array(np, name, cfg->field, 2) < 0) {	\
			pr_err("use default " label ":%d\n", def);		\
			cfg->field[0] = cfg->field[1] = def;			\
		} else {							\
			pr_err(" %s --- " name "  var_array[%d] = %d\n",	\
			       __func__, 0, cfg->field[0]);			\
			pr_err(" %s --- " name "  var_array[%d] = %d\n",	\
			       __func__, 1, cfg->field[1]);			\
		}								\
	} while (0)

static void sgm41543d_parse_dt_jeita(struct sgm41543d_device *sgm)
{
	struct sgm41543d_jeita_cfg *cfg = &sgm->jeita;
	struct device_node *np = sgm->dev->of_node;
	u32 v;

	cfg->enable_sw_jeita = device_property_present(sgm->dev, "enable_sw_jeita");
	JEITA_PROP("jeita_temp_above_t4_cv", above_t4_cv, 4240, "JEITA_TEMP_ABOVE_T4_CV");
	JEITA_PROP("jeita_temp_t3_to_t4_cv", t3_to_t4_cv, 4240, "JEITA_TEMP_T3_TO_T4_CV");
	JEITA_PROP("jeita_temp_t2_to_t3_cv", t2_to_t3_cv, 4340, "JEITA_TEMP_T2_TO_T3_CV");
	JEITA_PROP("jeita_temp_t1_to_t2_cv", t1_to_t2_cv, 4040, "JEITA_TEMP_T1_TO_T2_CV");
	JEITA_PROP("normal-charge-voltage", normal_cv, 4450, "JEITA_TEMP_NORMAL_VOLTAGE");
	JEITA_PROP("temp_t4_thres", t4_thres, 50, "TEMP_T4_THRES");
	JEITA_PROP("temp_t4_thres_minus_x_degree", t4_thres_minus_x, 47,
		   "TEMP_T4_THRES_MINUS_X_DEGREE");
	JEITA_PROP("temp_t3_thres", t3_thres, 45, "TEMP_T3_THRES");
	JEITA_PROP("temp_t3_thres_minus_x_degree", t3_thres_minus_x, 39,
		   "TEMP_T3_THRES_MINUS_X_DEGREE");
	JEITA_PROP("temp_t2_thres", t2_thres, 10, "TEMP_T2_THRES");
	JEITA_PROP("temp_t2_thres_plus_x_degree", t2_thres_plus_x, 16,
		   "TEMP_T2_THRES_PLUS_X_DEGREE");
	JEITA_PROP("temp_t1_thres", t1_thres, 0, "TEMP_T1_THRES");
	JEITA_PROP("temp_t1_thres_plus_x_degree", t1_thres_plus_x, 6,
		   "TEMP_T1_THRES_PLUS_X_DEGREE");
	JEITA_FCC("temp_t3_to_t4_fcc", t3_to_t4_fcc, 2210, "TEMP_T3_TO_T4_FCC");
	JEITA_FCC("temp_t2_to_t3_fcc", t2_to_t3_fcc, 4000, "TEMP_T2_TO_T3_FCC");
	JEITA_FCC("temp_t1_to_t2_fcc", t1_to_t2_fcc, 4000, "TEMP_T1_TO_T2_FCC");
	JEITA_PROP("vbat_high_thers", vbat_high_thres, 4200, "TEMP_VBAT_HIGH_THERS");
}

static int sgm41543d_parse_dt(struct sgm41543d_device *sgm)
{
	int ret, irq;

	ret = device_property_read_u32(sgm->dev, "input-voltage-limit-microvolt",
				       &sgm->init_data.vlim);
	if (ret)
		sgm->init_data.vlim = 4500000;
	else if (sgm->init_data.vlim < VINDPM_MIN_UV || sgm->init_data.vlim > VINDPM_MAX_UV)
		return -EINVAL;

	ret = device_property_read_u32(sgm->dev, "input-current-limit-microamp",
				       &sgm->init_data.ilim);
	if (ret)
		sgm->init_data.ilim = 1000000;
	else if (sgm->init_data.ilim < IINDPM_MIN_UA || sgm->init_data.ilim > IINDPM_MAX_UA)
		return -EINVAL;

	sgm->irq_gpio = of_get_named_gpio(sgm->dev->of_node, "sgm,irq-gpio", 0);
	if (!gpio_is_valid(sgm->irq_gpio))
		goto get_failed;
	ret = gpio_request(sgm->irq_gpio, "sgm41543d irq pin");
	if (ret)
		goto request_failed;
	gpio_direction_input(sgm->irq_gpio);
	irq = gpio_to_irq(sgm->irq_gpio);
	if (irq < 0) {
		dev_err(sgm->dev, "%s:%d gpio_to_irq failed\n", __func__, irq);
		return irq;
	}
	sgm->client->irq = irq;

	sgm->chg_en_gpio = of_get_named_gpio(sgm->dev->of_node, "sgm,chg-en-gpio", 0);
	if (!gpio_is_valid(sgm->chg_en_gpio))
		goto get_failed;
	ret = gpio_request(sgm->chg_en_gpio, "sgm chg en pin");
	if (ret)
		goto request_failed;
	gpio_direction_output(sgm->chg_en_gpio, 0);

	if (of_get_property(sgm->dev->of_node, "dpdm-supply", NULL)) {
		sgm->dpdm_reg = devm_regulator_get(sgm->dev, "dpdm");
		if (IS_ERR(sgm->dpdm_reg)) {
			ret = PTR_ERR(sgm->dpdm_reg);
			dev_err(sgm->dev, "Couldn't get dpdm regulator rc=%d\n", ret);
			sgm->dpdm_reg = NULL;
			return ret;
		}
	}

	sgm41543d_parse_dt_jeita(sgm);
	return 0;

get_failed:
	dev_err(sgm->dev, "%s: %d gpio get failed\n", __func__, 0);
	return -EINVAL;
request_failed:
	dev_err(sgm->dev, "%s: %d gpio request failed\n", __func__, ret);
	return ret;
}

static int sgm41543d_hw_chipid_detect(struct sgm41543d_device *sgm)
{
	int ret = sgm41543d_read_reg(sgm, REG_CTRL_B);

	if (ret < 0) {
		pr_info("[%s] read SGM41543D_CHRG_CTRL_b fail\n", __func__);
		return ret;
	}
	pr_info("[%s] Reg[0x0B]=0x%x\n", __func__, ret & 0xff);
	return (ret & PN_MASK) == PN_ID ? 0 : -ENODEV;
}

static int sgm41543d_hw_init(struct sgm41543d_device *sgm)
{
	int ret;

	sgm->init_data.max_ichg = 3780000;
	sgm->init_data.max_vreg = 4624000;

	sgm41543d_update_bits(sgm, REG_CTRL_5, WDT_TIMER_MASK, 0);
	sgm41543d_update_bits(sgm, REG_CTRL_D, 0xfe, 0);
	sgm41543d_update_bits(sgm, REG_CTRL_7, TMR2X_EN, TMR2X_EN);

	ret = sgm41543d_set_ichrg_curr(sgm, 2400000);
	if (ret)
		goto err;
	ret = sgm41543d_update_bits(sgm, REG_CTRL_3, PRECHRG_MASK, 0x20);
	if (ret)
		goto err;
	ret = sgm41543d_set_chrg_volt(sgm, 4400000);
	if (ret)
		goto err;
	ret = sgm41543d_update_bits(sgm, REG_CTRL_3, TERMCHRG_MASK, 1);
	if (ret)
		goto err;
	ret = sgm41543d_set_input_volt_lim(sgm, sgm->init_data.vlim);
	if (ret)
		goto err;
	ret = sgm41543d_set_input_curr_lim(sgm, sgm->init_data.ilim);
	if (ret)
		goto err;
	ret = sgm41543d_set_vac_ovp(sgm);
	if (ret)
		goto err;
	ret = sgm41543d_set_recharge_volt(sgm, 200);
	if (ret)
		goto err;
	ret = sgm41543d_set_hw_jeita_en(sgm, false);
	if (ret)
		goto err;
	ret = sgm41543d_update_bits(sgm, REG_CTRL_2, BOOST_LIM, 0);
	if (ret)
		goto err;
	sgm41543d_update_bits(sgm, REG_CTRL_A, VINDPM_INT_MASK | IINDPM_INT_MASK,
			      VINDPM_INT_MASK | IINDPM_INT_MASK);
	sgm41543d_enable_charger(sgm);

	dev_err(sgm->dev, "ichrg_curr:%d prechrg_curr:%d chrg_vol:%d term_curr:%d input_curr_lim:%d",
		2400000, 180000, 4400000, 120000, sgm->init_data.ilim);
	sgm->pd_active = 0;
	return 0;
err:
	return ret;
}

/* ------------------------------------------------------------ probe */

static int sgm41543d_probe(struct i2c_client *client, const struct i2c_device_id *id)
{
	struct device *dev = &client->dev;
	struct sgm41543d_device *sgm;
	int ret;

	pr_info("%s\n", __func__);
	sgm = devm_kzalloc(dev, sizeof(*sgm), GFP_KERNEL);
	if (!sgm)
		return -ENOMEM;

	sgm->client = client;
	sgm->dev = dev;
	mutex_init(&sgm->lock);
	mutex_init(&sgm->i2c_rw_lock);
	mutex_init(&sgm->dpdm_lock);
	i2c_set_clientdata(client, sgm);

	ret = sgm41543d_parse_dt(sgm);
	if (ret) {
		dev_err(dev, "wph:Failed to read device tree properties%d\n", ret);
		return ret;
	}

	ret = sgm41543d_hw_chipid_detect(sgm);
	if (ret) {
		pr_err("wph:[%s] device not found !!!\n", __func__);
		return -ENODEV;
	}

	sgm->charge_enabled = 1;
	ret = sgm41543d_hw_init(sgm);
	if (ret) {
		dev_err(dev, "wph:Cannot initialize the chip.\n");
		return ret;
	}

	if (sgm->jeita.enable_sw_jeita)
		nopmi_chg_jeita_init(sgm);

	sgm->usb2_phy = devm_usb_get_phy(dev, USB_PHY_TYPE_USB2);
	if (!IS_ERR_OR_NULL(sgm->usb2_phy)) {
		INIT_WORK(&sgm->usb_work, sgm41543d_usb_work);
		sgm->usb_nb.notifier_call = sgm41543d_usb_notifier;
		usb_register_notifier(sgm->usb2_phy, &sgm->usb_nb);
	}

	INIT_DELAYED_WORK(&sgm->charge_detect_work, charger_detect_work_func);
	INIT_DELAYED_WORK(&sgm->charge_monitor_work, charger_monitor_work_func);
	INIT_DELAYED_WORK(&sgm->exit_fastcharging_work, exit_fastcharging_work_func);
	INIT_DELAYED_WORK(&sgm->charger_probe_work, charger_probe_func);
	sgm->dpdm_enabled = false;

	if (client->irq) {
		ret = devm_request_threaded_irq(dev, client->irq, NULL,
						sgm41543d_irq_handler_thread,
						IRQF_TRIGGER_FALLING | IRQF_ONESHOT,
						dev_name(dev), sgm);
		if (ret)
			goto err_phy;
		enable_irq_wake(client->irq);
	}

	sgm->pm_nb.notifier_call = sgm41543d_suspend_notifier;
	ret = sgm41543d_power_supply_init(sgm);
	if (ret)
		goto err_phy;

	ret = sgm41543d_vbus_regulator_register(sgm);
	if (ret)
		goto err_phy;

	ret = sgm41543d_read_reg(sgm, REG_CTRL_A);
	if (ret < 0) {
		pr_err("%s read SGM41543D_CHRG_CTRL_a fail\n", __func__);
		goto err_phy;
	}
	vbus_good_bak = !!(ret & VBUS_GOOD);

	sgm41543d_update_bits(sgm, REG_CTRL_7, IINDET_EN, IINDET_EN);
	queue_delayed_work(system_wq, &sgm->charger_probe_work, msecs_to_jiffies(1000));
	create_debugfs_entry(sgm);
	g_sgm = sgm;

	sgm->charger_wakelock = wakeup_source_register(NULL, "sgm41543d");
	if (!sgm->charger_wakelock) {
		pr_err("%s wakeup_source_register fail\n", __func__);
		ret = -ENOMEM;
		goto err_phy;
	}

	pr_info("%s ok\n", __func__);
	return 0;

err_phy:
	if (!IS_ERR_OR_NULL(sgm->usb2_phy))
		usb_unregister_notifier(sgm->usb2_phy, &sgm->usb_nb);
	return ret;
}

static int sgm41543d_charger_remove(struct i2c_client *client)
{
	struct sgm41543d_device *sgm = i2c_get_clientdata(client);

	cancel_delayed_work_sync(&sgm->charge_monitor_work);
	regulator_unregister(sgm->otg_rdev);
	power_supply_unregister(sgm->charger);
	return 0;
}

static void sgm41543d_charger_shutdown(struct i2c_client *client)
{
	struct sgm41543d_device *sgm = i2c_get_clientdata(client);
	int ret;

	ret = sgm41543d_disable_charger(sgm);
	if (ret)
		pr_err("Failed to disable charger, ret = %d\n", ret);
	if (sgm) {
		sgm41543d_set_hiz_en(sgm, false);
		g_sgm = NULL;
		nopmi_chg_jeita_deinit(sgm);
	}
	pr_info("sgm41543d_charger_shutdown\n");
}

static const struct i2c_device_id sgm41543d_i2c_ids[] = {
	{ "sgm41542", 0 },
	{ },
};
MODULE_DEVICE_TABLE(i2c, sgm41543d_i2c_ids);

static const struct of_device_id sgm41543d_of_match[] = {
	{ .compatible = "sgm,sgm41542", },
	{ },
};
MODULE_DEVICE_TABLE(of, sgm41543d_of_match);

static struct i2c_driver sgm41543d_driver = {
	.driver = {
		.name = "sgm41543d-charger",
		.of_match_table = sgm41543d_of_match,
	},
	.probe = sgm41543d_probe,
	.remove = sgm41543d_charger_remove,
	.shutdown = sgm41543d_charger_shutdown,
	.id_table = sgm41543d_i2c_ids,
};

static int __init sgm41543d_init(void)
{
	pr_info("%s\n", __func__);
	return i2c_add_driver(&sgm41543d_driver);
}
module_init(sgm41543d_init);

static void __exit sgm41543d_exit(void)
{
	i2c_del_driver(&sgm41543d_driver);
}
module_exit(sgm41543d_exit);

MODULE_DESCRIPTION("SGM41543D main charger driver (onn.)");
MODULE_LICENSE("GPL v2");

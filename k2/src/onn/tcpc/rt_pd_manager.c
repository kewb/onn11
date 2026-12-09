// SPDX-License-Identifier: GPL-2.0
/*
 * Copyright (C) 2020 Richtek Inc.
 *
 * rt_pd_manager as shipped by onn. (BOE) for the onn. 11 Tablet Pro (SM6225).
 *
 * Reconstructed for K2 from the stock vendor_dlkm rt_pd_manager.ko ("1.0.8"):
 * the MediaTek-flavour Richtek PD manager 1.0.8 (typec class glue and typec
 * operations) combined with a Qualcomm-style USB role path (extcon EXTCON_USB /
 * EXTCON_USB_HOST driven from a delayed work, the "usb" power supply polled for
 * its USB type), an "usb-otg-vbus" regulator for OTG source VBUS, and the
 * fsa4480 analog-audio switch (set_usb_audio_sel_pin) on audio accessory
 * attach/detach. Interface-equivalent to stock; needs device test.
 */

#include <linux/delay.h>
#include <linux/extcon-provider.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>
#include <linux/regulator/consumer.h>
#include <linux/usb/typec.h>
#include <linux/usb/typec_mux.h>

#include "inc/tcpci_typec.h"

#define RT_PD_MANAGER_VERSION	"1.0.8"

#define PROBE_CNT_MAX			2
#define USB_TYPE_POLLING_INTERVAL	3	/* jiffies */
#define USB_TYPE_POLLING_CNT_MAX	100

/* local copy, as in MediaTek's 1.0.8 driver: drvdata of the port device */
struct typec_port {
	unsigned int			id;
	struct device			dev;
	struct ida			mode_ids;

	int				prefer_role;
	enum typec_data_role		data_role;
	enum typec_role			pwr_role;
	enum typec_role			vconn_role;
	enum typec_pwr_opmode		pwr_opmode;
	enum typec_port_type		port_type;
	struct mutex			port_type_lock;

	enum typec_orientation		orientation;
	struct typec_switch		*sw;
	struct typec_mux		*mux;

	const struct typec_capability	*cap;
	const struct typec_operations   *ops;
};

enum dr {
	DR_IDLE,
	DR_DEVICE,
	DR_HOST,
	DR_DEVICE_TO_HOST,
	DR_HOST_TO_DEVICE,
	DR_MAX,
};

static char *dr_names[DR_MAX] = {
	"Idle", "Device", "Host", "Device to Host", "Host to Device",
};

struct rt_pd_manager_data {
	struct device *dev;
	struct power_supply *usb_psy;
	struct delayed_work psy_dwork;
	struct notifier_block psy_nb;
	struct regulator *vbus_reg;
	bool otg_vbus_on;
	struct extcon_dev *extcon;
	enum dr usb_dr;
	int usb_type_polling_cnt;
	struct delayed_work usb_dwork;
	struct tcpc_device *tcpc;
	struct notifier_block pd_nb;
	int sink_mv_new;
	int sink_ma_new;
	int sink_mv_old;
	int sink_ma_old;

	struct typec_capability typec_caps;
	struct typec_port *typec_port;
	struct typec_partner *partner;
	struct typec_partner_desc partner_desc;
	struct usb_pd_identity partner_identity;
};

extern void set_usb_audio_sel_pin(int enable);
extern int tcpc_class_complete_init(void);

static int probe_cnt;

static const unsigned int rpm_extcon_cable[] = {
	EXTCON_USB,
	EXTCON_USB_HOST,
	EXTCON_NONE,
};

void __attribute__((weak)) usb_dpdm_pulldown(bool enable)
{
	pr_notice("%s is not defined\n", __func__);
}

static int extcon_init(struct rt_pd_manager_data *rpmd)
{
	int ret = 0;

	pr_err("%s rt_pd_manager!\n", __func__);
	rpmd->extcon = devm_extcon_dev_allocate(rpmd->dev, rpm_extcon_cable);
	if (IS_ERR(rpmd->extcon)) {
		ret = PTR_ERR(rpmd->extcon);
		dev_err(rpmd->dev, "%s extcon dev alloc fail(%d)\n", __func__, ret);
		return ret;
	}

	ret = devm_extcon_dev_register(rpmd->dev, rpmd->extcon);
	if (ret) {
		dev_err(rpmd->dev, "%s extcon dev reg fail(%d)\n", __func__, ret);
		return ret;
	}

	extcon_set_property_capability(rpmd->extcon, EXTCON_USB,
				       EXTCON_PROP_USB_TYPEC_POLARITY);
	extcon_set_property_capability(rpmd->extcon, EXTCON_USB,
				       EXTCON_PROP_USB_SS);
	extcon_set_property_capability(rpmd->extcon, EXTCON_USB_HOST,
				       EXTCON_PROP_USB_TYPEC_POLARITY);
	extcon_set_property_capability(rpmd->extcon, EXTCON_USB_HOST,
				       EXTCON_PROP_USB_SS);
	return 0;
}

static inline void stop_usb_host(struct rt_pd_manager_data *rpmd)
{
	extcon_set_state_sync(rpmd->extcon, EXTCON_USB_HOST, false);
}

static inline void start_usb_host(struct rt_pd_manager_data *rpmd)
{
	union extcon_property_value val = {.intval = 0};

	pr_err("rt_pd_manager %s!\n", __func__);
	val.intval = tcpm_inquire_cc_polarity(rpmd->tcpc);
	extcon_set_property(rpmd->extcon, EXTCON_USB_HOST,
			    EXTCON_PROP_USB_TYPEC_POLARITY, val);
	val.intval = 1;
	extcon_set_property(rpmd->extcon, EXTCON_USB_HOST, EXTCON_PROP_USB_SS, val);
	extcon_set_state_sync(rpmd->extcon, EXTCON_USB_HOST, true);
}

static inline void stop_usb_peripheral(struct rt_pd_manager_data *rpmd)
{
	extcon_set_state_sync(rpmd->extcon, EXTCON_USB, false);
}

static inline void start_usb_peripheral(struct rt_pd_manager_data *rpmd)
{
	union extcon_property_value val = {.intval = 0};

	pr_err("rt_pd_manager %s!\n", __func__);
	val.intval = tcpm_inquire_cc_polarity(rpmd->tcpc);
	extcon_set_property(rpmd->extcon, EXTCON_USB,
			    EXTCON_PROP_USB_TYPEC_POLARITY, val);
	val.intval = 1;
	extcon_set_property(rpmd->extcon, EXTCON_USB, EXTCON_PROP_USB_SS, val);
	extcon_set_state_sync(rpmd->extcon, EXTCON_USB, true);
}

static void usb_dwork_handler(struct work_struct *work)
{
	int ret;
	struct delayed_work *dwork = to_delayed_work(work);
	struct rt_pd_manager_data *rpmd =
		container_of(dwork, struct rt_pd_manager_data, usb_dwork);
	enum dr usb_dr = rpmd->usb_dr;
	union power_supply_propval val = {.intval = 0};

	if (usb_dr < DR_IDLE || usb_dr >= DR_MAX) {
		dev_err(rpmd->dev, "%s invalid usb_dr = %d\n", __func__, usb_dr);
		return;
	}

	dev_info(rpmd->dev, "%s %s\n", __func__, dr_names[usb_dr]);

	switch (usb_dr) {
	case DR_IDLE:
	case DR_MAX:
		stop_usb_peripheral(rpmd);
		stop_usb_host(rpmd);
		break;
	case DR_DEVICE:
		/* stock asks the charger through set_property(USB_TYPE) */
		ret = power_supply_set_property(rpmd->usb_psy,
						POWER_SUPPLY_PROP_USB_TYPE, &val);
		dev_info(rpmd->dev, "%s polling_cnt = %d, ret = %d type = %d\n",
			 __func__, ++rpmd->usb_type_polling_cnt, ret, val.intval);
		if (ret < 0 || val.intval == POWER_SUPPLY_TYPE_UNKNOWN) {
			if (rpmd->usb_type_polling_cnt < USB_TYPE_POLLING_CNT_MAX) {
				schedule_delayed_work(&rpmd->usb_dwork,
						      USB_TYPE_POLLING_INTERVAL);
				break;
			}
		} else if (val.intval != POWER_SUPPLY_TYPE_USB &&
			   val.intval != POWER_SUPPLY_TYPE_USB_CDP &&
			   val.intval != POWER_SUPPLY_TYPE_USB_PD) {
			break;
		}
		fallthrough;
	case DR_HOST_TO_DEVICE:
		stop_usb_host(rpmd);
		start_usb_peripheral(rpmd);
		break;
	case DR_HOST:
	case DR_DEVICE_TO_HOST:
		stop_usb_peripheral(rpmd);
		start_usb_host(rpmd);
		break;
	}
}

static void usb_psy_detector(struct work_struct *work)
{
	struct delayed_work *dwork = to_delayed_work(work);
	struct rt_pd_manager_data *rpmd =
		container_of(dwork, struct rt_pd_manager_data, psy_dwork);
	union power_supply_propval online = {.intval = 0}, type = {.intval = 0};
	int ret;

	ret = power_supply_get_property(rpmd->usb_psy,
					POWER_SUPPLY_PROP_ONLINE, &online);
	if (ret < 0) {
		dev_info(rpmd->dev, "failed to get online prop\n");
		return;
	}
	ret = power_supply_get_property(rpmd->usb_psy,
					POWER_SUPPLY_PROP_USB_TYPE, &type);
	if (ret < 0) {
		dev_info(rpmd->dev, "failed to get usb type\n");
		return;
	}
	dev_info(rpmd->dev, "online=%d, usb_type=%d, usb_dr=%d\n",
		 online.intval, type.intval, rpmd->usb_dr);
	if (online.intval &&
	    (type.intval == POWER_SUPPLY_USB_TYPE_SDP ||
	     type.intval == POWER_SUPPLY_USB_TYPE_CDP) &&
	    rpmd->usb_dr == DR_DEVICE)
		schedule_delayed_work(&rpmd->usb_dwork, 0);
}

static int usb_psy_notifier(struct notifier_block *nb,
			    unsigned long evt, void *ptr)
{
	struct rt_pd_manager_data *rpmd =
		container_of(nb, struct rt_pd_manager_data, psy_nb);

	if (evt == PSY_EVENT_PROP_CHANGED && ptr == rpmd->usb_psy)
		queue_delayed_work(system_power_efficient_wq, &rpmd->psy_dwork, 0);
	return NOTIFY_OK;
}

static int usb_psy_init(struct rt_pd_manager_data *rpmd)
{
	int ret;

	rpmd->usb_psy = power_supply_get_by_name("usb");
	if (!rpmd->usb_psy) {
		dev_err(rpmd->dev, "%s get usb psy fail\n", __func__);
		return -EINVAL;
	}
	INIT_DELAYED_WORK(&rpmd->psy_dwork, usb_psy_detector);
	rpmd->psy_nb.notifier_call = usb_psy_notifier;
	ret = power_supply_reg_notifier(&rpmd->psy_nb);
	if (ret)
		dev_err(rpmd->dev, "%s: fail to register notifer\n", __func__);
	return ret;
}

static void rpmd_set_usb_dr(struct rt_pd_manager_data *rpmd, enum dr dr)
{
	cancel_delayed_work_sync(&rpmd->usb_dwork);
	rpmd->usb_dr = dr;
	rpmd->usb_type_polling_cnt = 0;
	schedule_delayed_work(&rpmd->usb_dwork, 0);
}

static int pd_tcp_notifier_call(struct notifier_block *nb,
				unsigned long event, void *data)
{
	int ret = 0;
	struct tcp_notify *noti = data;
	struct rt_pd_manager_data *rpmd =
		container_of(nb, struct rt_pd_manager_data, pd_nb);
	uint8_t old_state = TYPEC_UNATTACHED, new_state = TYPEC_UNATTACHED;
	enum typec_pwr_opmode opmode = TYPEC_PWR_MODE_USB;
	uint32_t partner_vdos[VDO_MAX_NR];
	struct typec_mux_state state;
	union power_supply_propval val = {.intval = 0};

	switch (event) {
	case TCP_NOTIFY_SOURCE_VBUS:
		dev_info(rpmd->dev, "%s source vbus %dmV %dmA type(0x%02X)\n",
			 __func__, noti->vbus_state.mv, noti->vbus_state.ma,
			 noti->vbus_state.type);
		if (noti->vbus_state.mv) {
			if (rpmd->otg_vbus_on)
				break;
			ret = regulator_enable(rpmd->vbus_reg);
			if (ret) {
				dev_err(rpmd->dev, "%s source vbus fail(%d)\n",
					__func__, ret);
				break;
			}
			rpmd->otg_vbus_on = true;
		} else if (rpmd->otg_vbus_on) {
			regulator_disable(rpmd->vbus_reg);
			rpmd->otg_vbus_on = false;
		}
		break;
	case TCP_NOTIFY_SINK_VBUS:
		dev_info(rpmd->dev, "%s sink vbus %dmV %dmA type(0x%02X)\n",
			 __func__, noti->vbus_state.mv, noti->vbus_state.ma,
			 noti->vbus_state.type);
		break;
	case TCP_NOTIFY_TYPEC_STATE:
		old_state = noti->typec_state.old_state;
		new_state = noti->typec_state.new_state;

		state.data = noti;
		state.mode = TCP_NOTIFY_TYPEC_STATE;
		typec_mux_set(rpmd->typec_port->mux, &state);

		if (old_state == TYPEC_UNATTACHED &&
		    (new_state == TYPEC_ATTACHED_SNK ||
		     new_state == TYPEC_ATTACHED_NORP_SRC ||
		     new_state == TYPEC_ATTACHED_CUSTOM_SRC ||
		     new_state == TYPEC_ATTACHED_DBGACC_SNK)) {
			dev_info(rpmd->dev,
				 "%s Charger plug in, polarity = %d\n",
				 __func__, noti->typec_state.polarity);
			/* device role; the psy detector starts the peripheral */
			rpmd->usb_dr = DR_DEVICE;
			rpmd->usb_type_polling_cnt = 0;
			typec_set_data_role(rpmd->typec_port, TYPEC_DEVICE);
			typec_set_pwr_role(rpmd->typec_port, TYPEC_SINK);
			typec_set_pwr_opmode(rpmd->typec_port,
					     noti->typec_state.rp_level -
					     TYPEC_CC_VOLT_SNK_DFT);
			typec_set_vconn_role(rpmd->typec_port, TYPEC_SINK);
			typec_set_orientation(rpmd->typec_port,
					      noti->typec_state.polarity ?
					      TYPEC_ORIENTATION_REVERSE :
					      TYPEC_ORIENTATION_NORMAL);
		} else if ((old_state == TYPEC_ATTACHED_SNK ||
			    old_state == TYPEC_ATTACHED_NORP_SRC ||
			    old_state == TYPEC_ATTACHED_CUSTOM_SRC ||
			    old_state == TYPEC_ATTACHED_DBGACC_SNK) &&
			    new_state == TYPEC_UNATTACHED) {
			dev_info(rpmd->dev, "%s Charger plug out\n", __func__);
			rpmd_set_usb_dr(rpmd, DR_IDLE);
		} else if (old_state == TYPEC_UNATTACHED &&
			   (new_state == TYPEC_ATTACHED_SRC ||
			    new_state == TYPEC_ATTACHED_DEBUG)) {
			dev_info(rpmd->dev,
				 "%s OTG plug in, polarity = %d\n",
				 __func__, noti->typec_state.polarity);
			rpmd_set_usb_dr(rpmd, DR_HOST);
			typec_set_data_role(rpmd->typec_port, TYPEC_HOST);
			typec_set_pwr_role(rpmd->typec_port, TYPEC_SOURCE);
			switch (noti->typec_state.local_rp_level) {
			case TYPEC_CC_RP_3_0:
				opmode = TYPEC_PWR_MODE_3_0A;
				break;
			case TYPEC_CC_RP_1_5:
				opmode = TYPEC_PWR_MODE_1_5A;
				break;
			case TYPEC_CC_RP_DFT:
			default:
				opmode = TYPEC_PWR_MODE_USB;
				break;
			}
			typec_set_pwr_opmode(rpmd->typec_port, opmode);
			typec_set_vconn_role(rpmd->typec_port, TYPEC_SOURCE);
			typec_set_orientation(rpmd->typec_port,
					      noti->typec_state.polarity ?
					      TYPEC_ORIENTATION_REVERSE :
					      TYPEC_ORIENTATION_NORMAL);
		} else if ((old_state == TYPEC_ATTACHED_SRC ||
			    old_state == TYPEC_ATTACHED_DEBUG) &&
			    new_state == TYPEC_UNATTACHED) {
			dev_info(rpmd->dev, "%s OTG plug out\n", __func__);
			rpmd_set_usb_dr(rpmd, DR_IDLE);
		} else if (old_state == TYPEC_UNATTACHED &&
			   new_state == TYPEC_ATTACHED_AUDIO) {
			dev_info(rpmd->dev, "%s Audio plug in\n", __func__);
			set_usb_audio_sel_pin(1);
			dev_info(rpmd->dev, "===>boe,%s Audio plug in,set mode to 1\n",
				 __func__);
		} else if (old_state == TYPEC_ATTACHED_AUDIO &&
			   new_state == TYPEC_UNATTACHED) {
			dev_info(rpmd->dev, "%s Audio plug out\n", __func__);
			set_usb_audio_sel_pin(0);
			dev_info(rpmd->dev, "===>boe,%s Audio plug out,set mode to 0\n",
				 __func__);
		}

		if (new_state == TYPEC_UNATTACHED) {
			typec_unregister_partner(rpmd->partner);
			rpmd->partner = NULL;
			typec_set_orientation(rpmd->typec_port,
					      TYPEC_ORIENTATION_NONE);
			if (rpmd->typec_caps.prefer_role == TYPEC_SOURCE) {
				typec_set_data_role(rpmd->typec_port, TYPEC_HOST);
				typec_set_pwr_role(rpmd->typec_port, TYPEC_SOURCE);
				typec_set_pwr_opmode(rpmd->typec_port,
						     TYPEC_PWR_MODE_USB);
				typec_set_vconn_role(rpmd->typec_port, TYPEC_SOURCE);
			} else {
				typec_set_data_role(rpmd->typec_port, TYPEC_DEVICE);
				typec_set_pwr_role(rpmd->typec_port, TYPEC_SINK);
				typec_set_pwr_opmode(rpmd->typec_port,
						     TYPEC_PWR_MODE_USB);
				typec_set_vconn_role(rpmd->typec_port, TYPEC_SINK);
			}
		} else if (!rpmd->partner) {
			memset(&rpmd->partner_identity, 0,
			       sizeof(rpmd->partner_identity));
			rpmd->partner_desc.usb_pd = false;
			switch (new_state) {
			case TYPEC_ATTACHED_AUDIO:
				rpmd->partner_desc.accessory = TYPEC_ACCESSORY_AUDIO;
				break;
			case TYPEC_ATTACHED_DEBUG:
			case TYPEC_ATTACHED_DBGACC_SNK:
			case TYPEC_ATTACHED_CUSTOM_SRC:
				rpmd->partner_desc.accessory = TYPEC_ACCESSORY_DEBUG;
				break;
			default:
				rpmd->partner_desc.accessory = TYPEC_ACCESSORY_NONE;
				break;
			}
			rpmd->partner = typec_register_partner(rpmd->typec_port,
							       &rpmd->partner_desc);
			if (IS_ERR(rpmd->partner)) {
				ret = PTR_ERR(rpmd->partner);
				dev_notice(rpmd->dev,
					   "%s typec register partner fail(%d)\n",
					   __func__, ret);
			}
		}
		break;
	case TCP_NOTIFY_PR_SWAP:
		dev_info(rpmd->dev, "%s power role swap, new role = %d\n",
			 __func__, noti->swap_state.new_role);
		if (noti->swap_state.new_role == PD_ROLE_SINK) {
			dev_info(rpmd->dev, "%s swap power role to sink\n", __func__);
			typec_set_pwr_role(rpmd->typec_port, TYPEC_SINK);
		} else if (noti->swap_state.new_role == PD_ROLE_SOURCE) {
			dev_info(rpmd->dev, "%s swap power role to source\n", __func__);
			typec_set_pwr_role(rpmd->typec_port, TYPEC_SOURCE);
		}
		break;
	case TCP_NOTIFY_DR_SWAP:
		dev_info(rpmd->dev, "%s data role swap, new role = %d\n",
			 __func__, noti->swap_state.new_role);
		if (noti->swap_state.new_role == PD_ROLE_UFP) {
			dev_info(rpmd->dev, "%s swap data role to device\n", __func__);
			rpmd_set_usb_dr(rpmd, DR_HOST_TO_DEVICE);
			typec_set_data_role(rpmd->typec_port, TYPEC_DEVICE);
		} else if (noti->swap_state.new_role == PD_ROLE_DFP) {
			dev_info(rpmd->dev, "%s swap data role to host\n", __func__);
			rpmd_set_usb_dr(rpmd, DR_DEVICE_TO_HOST);
			typec_set_data_role(rpmd->typec_port, TYPEC_HOST);
		}
		break;
	case TCP_NOTIFY_VCONN_SWAP:
		dev_info(rpmd->dev, "%s vconn role swap, new role = %d\n",
			 __func__, noti->swap_state.new_role);
		if (noti->swap_state.new_role) {
			dev_info(rpmd->dev, "%s swap vconn role to on\n", __func__);
			typec_set_vconn_role(rpmd->typec_port, TYPEC_SOURCE);
		} else {
			dev_info(rpmd->dev, "%s swap vconn role to off\n", __func__);
			typec_set_vconn_role(rpmd->typec_port, TYPEC_SINK);
		}
		break;
	case TCP_NOTIFY_EXT_DISCHARGE:
		dev_info(rpmd->dev, "%s ext discharge = %d\n",
			 __func__, noti->en_state.en);
		break;
	case TCP_NOTIFY_PD_STATE:
		dev_info(rpmd->dev, "%s pd state = %d\n",
			 __func__, noti->pd_state.connected);
		switch (noti->pd_state.connected) {
		case PD_CONNECT_NONE:
			/* stock reports PD state to the charger via TEMP_AMBIENT */
			val.intval = 0;
			power_supply_set_property(rpmd->usb_psy,
						  POWER_SUPPLY_PROP_TEMP_AMBIENT, &val);
			break;
		case PD_CONNECT_PE_READY_SNK:
		case PD_CONNECT_PE_READY_SNK_PD30:
		case PD_CONNECT_PE_READY_SNK_APDO:
			val.intval = 1;
			power_supply_set_property(rpmd->usb_psy,
						  POWER_SUPPLY_PROP_TEMP_AMBIENT, &val);
			fallthrough;
		case PD_CONNECT_PE_READY_SRC:
		case PD_CONNECT_PE_READY_SRC_PD30:
			typec_set_pwr_opmode(rpmd->typec_port, TYPEC_PWR_MODE_PD);
			if (!rpmd->partner)
				break;
			ret = tcpm_inquire_pd_partner_inform(rpmd->tcpc, partner_vdos);
			if (ret != TCPM_SUCCESS)
				break;
			rpmd->partner_identity.id_header = partner_vdos[0];
			rpmd->partner_identity.cert_stat = partner_vdos[1];
			rpmd->partner_identity.product = partner_vdos[2];
			typec_partner_set_identity(rpmd->partner);
			break;
		default:
			break;
		}
		break;
	case TCP_NOTIFY_CABLE_TYPE:
		dev_info(rpmd->dev, "%s cable type = %d\n",
			 __func__, noti->cable_type.type);
		break;
	case TCP_NOTIFY_AMA_DP_HPD_STATE:
		state.data = noti;
		state.mode = TCP_NOTIFY_AMA_DP_HPD_STATE;
		typec_mux_set(rpmd->typec_port->mux, &state);
		break;
	case TCP_NOTIFY_AMA_DP_STATE:
		state.mode = TCP_NOTIFY_AMA_DP_STATE;
		state.data = noti;
		typec_mux_set(rpmd->typec_port->mux, &state);
		break;
	default:
		break;
	}
	return NOTIFY_OK;
}

static int tcpc_typec_try_role(struct typec_port *port, int role)
{
	struct rt_pd_manager_data *rpmd = dev_get_drvdata(&port->dev);
	uint8_t typec_role = TYPEC_ROLE_UNKNOWN;

	dev_info(rpmd->dev, "%s role = %d\n", __func__, role);

	switch (role) {
	case TYPEC_NO_PREFERRED_ROLE:
		typec_role = TYPEC_ROLE_DRP;
		break;
	case TYPEC_SINK:
		typec_role = TYPEC_ROLE_TRY_SNK;
		break;
	case TYPEC_SOURCE:
		typec_role = TYPEC_ROLE_TRY_SRC;
		break;
	default:
		return 0;
	}

	return tcpm_typec_change_role_postpone(rpmd->tcpc, typec_role, true);
}

static int tcpc_typec_dr_set(struct typec_port *port, enum typec_data_role role)
{
	int ret = 0;
	struct rt_pd_manager_data *rpmd = dev_get_drvdata(&port->dev);
	uint8_t data_role = tcpm_inquire_pd_data_role(rpmd->tcpc);
	bool do_swap = false;

	dev_info(rpmd->dev, "%s role = %d\n", __func__, role);

	if (role == TYPEC_HOST) {
		if (data_role == PD_ROLE_UFP) {
			do_swap = true;
			data_role = PD_ROLE_DFP;
		}
	} else if (role == TYPEC_DEVICE) {
		if (data_role == PD_ROLE_DFP) {
			do_swap = true;
			data_role = PD_ROLE_UFP;
		}
	} else {
		dev_notice(rpmd->dev, "%s invalid role\n", __func__);
		return -EINVAL;
	}

	if (do_swap) {
		ret = tcpm_dpm_pd_data_swap(rpmd->tcpc, data_role, NULL);
		if (ret != TCPM_SUCCESS) {
			dev_notice(rpmd->dev, "%s data role swap fail(%d)\n",
					      __func__, ret);
			return -EPERM;
		}
	}

	return 0;
}

static int tcpc_typec_pr_set(struct typec_port *port, enum typec_role role)
{
	int ret = 0;
	struct rt_pd_manager_data *rpmd = dev_get_drvdata(&port->dev);
	uint8_t power_role = tcpm_inquire_pd_power_role(rpmd->tcpc);
	bool do_swap = false;

	dev_info(rpmd->dev, "%s role = %d\n", __func__, role);

	if (role == TYPEC_SOURCE) {
		if (power_role == PD_ROLE_SINK) {
			do_swap = true;
			power_role = PD_ROLE_SOURCE;
		}
	} else if (role == TYPEC_SINK) {
		if (power_role == PD_ROLE_SOURCE) {
			do_swap = true;
			power_role = PD_ROLE_SINK;
		}
	} else {
		dev_notice(rpmd->dev, "%s invalid role\n", __func__);
		return -EINVAL;
	}

	if (do_swap) {
		ret = tcpm_dpm_pd_power_swap(rpmd->tcpc, power_role, NULL);
		if (ret == TCPM_ERROR_NO_PD_CONNECTED)
			ret = tcpm_typec_role_swap(rpmd->tcpc);
		if (ret != TCPM_SUCCESS) {
			dev_notice(rpmd->dev, "%s power role swap fail(%d)\n",
					      __func__, ret);
			return -EPERM;
		}
	}

	return 0;
}

static int tcpc_typec_vconn_set(struct typec_port *port, enum typec_role role)
{
	int ret = 0;
	struct rt_pd_manager_data *rpmd = dev_get_drvdata(&port->dev);
	uint8_t vconn_role = tcpm_inquire_pd_vconn_role(rpmd->tcpc);
	bool do_swap = false;

	dev_info(rpmd->dev, "%s role = %d\n", __func__, role);

	if (role == TYPEC_SOURCE) {
		if (vconn_role == PD_ROLE_VCONN_OFF) {
			do_swap = true;
			vconn_role = PD_ROLE_VCONN_ON;
		}
	} else if (role == TYPEC_SINK) {
		if (vconn_role == PD_ROLE_VCONN_ON) {
			do_swap = true;
			vconn_role = PD_ROLE_VCONN_OFF;
		}
	} else {
		dev_notice(rpmd->dev, "%s invalid role\n", __func__);
		return -EINVAL;
	}

	if (do_swap) {
		ret = tcpm_dpm_pd_vconn_swap(rpmd->tcpc, vconn_role, NULL);
		if (ret != TCPM_SUCCESS) {
			dev_notice(rpmd->dev, "%s vconn role swap fail(%d)\n",
					      __func__, ret);
			return -EPERM;
		}
	}

	return 0;
}

static int tcpc_typec_port_type_set(struct typec_port *port, enum typec_port_type type)
{
	struct rt_pd_manager_data *rpmd = dev_get_drvdata(&port->dev);
	bool as_sink = tcpc_typec_is_act_as_sink_role(rpmd->tcpc);
	uint8_t typec_role = TYPEC_ROLE_UNKNOWN;

	dev_info(rpmd->dev, "%s type = %d, as_sink = %d\n",
			    __func__, type, as_sink);

	switch (type) {
	case TYPEC_PORT_SNK:
		if (as_sink)
			return 0;
		break;
	case TYPEC_PORT_SRC:
		if (!as_sink)
			return 0;
		break;
	case TYPEC_PORT_DRP:
		if (rpmd->typec_caps.prefer_role == TYPEC_SOURCE)
			typec_role = TYPEC_ROLE_TRY_SRC;
		else if (rpmd->typec_caps.prefer_role == TYPEC_SINK)
			typec_role = TYPEC_ROLE_TRY_SNK;
		else
			typec_role = TYPEC_ROLE_DRP;
		return tcpm_typec_change_role(rpmd->tcpc, typec_role);
	default:
		return 0;
	}

	return tcpm_typec_role_swap(rpmd->tcpc);
}

static const struct typec_operations rt_pd_ops = {
	.try_role = tcpc_typec_try_role,
	.dr_set = tcpc_typec_dr_set,
	.pr_set = tcpc_typec_pr_set,
	.vconn_set = tcpc_typec_vconn_set,
	.port_type_set = tcpc_typec_port_type_set
};


static int typec_init(struct rt_pd_manager_data *rpmd)
{
	int ret = 0;

	rpmd->typec_caps.type = TYPEC_PORT_DRP;
	rpmd->typec_caps.data = TYPEC_PORT_DRD;
	rpmd->typec_caps.revision = 0x0120;
	rpmd->typec_caps.pd_revision = 0x0300;
	rpmd->typec_caps.driver_data = rpmd;
	rpmd->typec_caps.fwnode = rpmd->tcpc->dev.parent->fwnode;
	switch (rpmd->tcpc->desc.role_def) {
	case TYPEC_ROLE_SRC:
	case TYPEC_ROLE_TRY_SRC:
		rpmd->typec_caps.prefer_role = TYPEC_SOURCE;
		break;
	case TYPEC_ROLE_SNK:
	case TYPEC_ROLE_TRY_SNK:
		rpmd->typec_caps.prefer_role = TYPEC_SINK;
		break;
	default:
		rpmd->typec_caps.prefer_role = TYPEC_NO_PREFERRED_ROLE;
		break;
	}
	rpmd->typec_caps.ops = &rt_pd_ops;

	rpmd->typec_port = typec_register_port(rpmd->dev, &rpmd->typec_caps);
	ret = PTR_ERR_OR_ZERO(rpmd->typec_port);
	if (ret) {
		dev_notice(rpmd->dev, "%s typec register port fail(%d)\n",
			   __func__, ret);
		rpmd->typec_port = NULL;
		return -EINVAL;
	}

	rpmd->partner_desc.identity = &rpmd->partner_identity;
	return ret;
}

static int rt_pd_manager_probe(struct platform_device *pdev)
{
	int ret = 0;
	struct rt_pd_manager_data *rpmd = NULL;

	dev_info(&pdev->dev, "%s (%s) probe_cnt = %d\n",
		 __func__, RT_PD_MANAGER_VERSION, ++probe_cnt);
	msleep(3000);

	rpmd = devm_kzalloc(&pdev->dev, sizeof(*rpmd), GFP_KERNEL);
	if (!rpmd)
		return -ENOMEM;

	rpmd->dev = &pdev->dev;

	ret = extcon_init(rpmd);
	if (ret) {
		dev_err(rpmd->dev, "%s init extcon fail(%d)\n", __func__, ret);
		goto err_init_extcon;
	}

	rpmd->vbus_reg = devm_regulator_get(rpmd->dev, "usb-otg-vbus");
	if (IS_ERR(rpmd->vbus_reg)) {
		ret = PTR_ERR(rpmd->vbus_reg);
		dev_err(rpmd->dev, "%s get vbus reg fail(%d)\n", __func__, ret);
		goto err_init_extcon;
	}
	rpmd->otg_vbus_on = false;

	ret = usb_psy_init(rpmd);
	if (ret < 0) {
		dev_err(rpmd->dev, "%s: usb_psy_init fail\n", __func__);
		if (probe_cnt > PROBE_CNT_MAX)
			goto out;
	}

	rpmd->tcpc = tcpc_dev_get_by_name("type_c_port0");
	if (!rpmd->tcpc) {
		dev_err(rpmd->dev, "%s get tcpc dev fail\n", __func__);
		ret = -ENODEV;
		goto err_get_tcpc_dev;
	}

	INIT_DELAYED_WORK(&rpmd->usb_dwork, usb_dwork_handler);
	rpmd->usb_dr = DR_IDLE;
	rpmd->usb_type_polling_cnt = 0;
	rpmd->sink_mv_old = -1;
	rpmd->sink_ma_old = -1;

	ret = typec_init(rpmd);
	if (ret < 0) {
		dev_err(rpmd->dev, "%s init typec fail(%d)\n", __func__, ret);
		goto err_init_typec;
	}

	rpmd->pd_nb.notifier_call = pd_tcp_notifier_call;
	ret = register_tcp_dev_notifier(rpmd->tcpc, &rpmd->pd_nb,
					TCP_NOTIFY_TYPE_ALL);
	if (ret < 0) {
		dev_err(rpmd->dev, "%s register tcpc notifier fail(%d)\n",
			__func__, ret);
		goto err_reg_tcpc_notifier;
	}

	ret = tcpc_class_complete_init();
	if (ret < 0)
		dev_err(rpmd->dev, "%s: tcpc_class_complete_init() failed\n",
			__func__);
out:
	platform_set_drvdata(pdev, rpmd);
	dev_info(rpmd->dev, "%s %s!!\n", __func__, "OK");
	return 0;

err_reg_tcpc_notifier:
	if (probe_cnt > PROBE_CNT_MAX)
		goto over_cnt;
	typec_unregister_port(rpmd->typec_port);
	goto err_get_tcpc_dev;
err_init_typec:
	if (probe_cnt > PROBE_CNT_MAX)
		goto over_cnt;
err_get_tcpc_dev:
	if (probe_cnt > PROBE_CNT_MAX)
		goto over_cnt;
	if (rpmd->usb_psy)
		power_supply_put(rpmd->usb_psy);
	return -EPROBE_DEFER;
err_init_extcon:
	if (probe_cnt > PROBE_CNT_MAX)
		goto over_cnt;
	return -EPROBE_DEFER;
over_cnt:
	platform_set_drvdata(pdev, rpmd);
	dev_info(rpmd->dev, "%s %s!!\n", __func__, "Over probe cnt max");
	return 0;
}

static int rt_pd_manager_remove(struct platform_device *pdev)
{
	int ret = 0;
	struct rt_pd_manager_data *rpmd = platform_get_drvdata(pdev);

	if (!rpmd)
		return -EINVAL;

	ret = unregister_tcp_dev_notifier(rpmd->tcpc, &rpmd->pd_nb,
					  TCP_NOTIFY_TYPE_ALL);
	if (ret < 0)
		dev_notice(rpmd->dev, "%s unregister tcpc notifier fail(%d)\n",
			   __func__, ret);
	typec_unregister_port(rpmd->typec_port);
	return ret;
}

static const struct of_device_id rt_pd_manager_of_match[] = {
	{ .compatible = "mediatek,rt-pd-manager" },
	{ }
};
MODULE_DEVICE_TABLE(of, rt_pd_manager_of_match);

static struct platform_driver rt_pd_manager_driver = {
	.driver = {
		.name = "rt-pd-manager",
		.of_match_table = of_match_ptr(rt_pd_manager_of_match),
	},
	.probe = rt_pd_manager_probe,
	.remove = rt_pd_manager_remove,
};

static int __init rt_pd_manager_init(void)
{
	pr_info("%s\n", __func__);
	return platform_driver_register(&rt_pd_manager_driver);
}
module_init(rt_pd_manager_init);

static void __exit rt_pd_manager_exit(void)
{
	platform_driver_unregister(&rt_pd_manager_driver);
}
module_exit(rt_pd_manager_exit);

MODULE_AUTHOR("Jeff Chang");
MODULE_DESCRIPTION("Richtek pd manager driver");
MODULE_LICENSE("GPL");
MODULE_VERSION(RT_PD_MANAGER_VERSION);

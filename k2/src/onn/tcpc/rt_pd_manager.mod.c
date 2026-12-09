#include <linux/module.h>
#define INCLUDE_VERMAGIC
#include <linux/build-salt.h>
#include <linux/elfnote-lto.h>
#include <linux/vermagic.h>
#include <linux/compiler.h>

BUILD_SALT;
BUILD_LTO_INFO;

MODULE_INFO(vermagic, VERMAGIC_STRING);
MODULE_INFO(name, KBUILD_MODNAME);

__visible struct module __this_module
__section(".gnu.linkonce.this_module") = {
	.name = KBUILD_MODNAME,
	.init = init_module,
#ifdef CONFIG_MODULE_UNLOAD
	.exit = cleanup_module,
#endif
	.arch = MODULE_ARCH_INIT,
};

#ifdef CONFIG_RETPOLINE
MODULE_INFO(retpoline, "Y");
#endif

static const struct modversion_info ____versions[]
__used __section("__versions") = {
	{ 0x222dd63, "module_layout" },
	{ 0xc2c193d2, "__stack_chk_fail" },
	{ 0x47884890, "system_power_efficient_wq" },
	{ 0x2d3385d3, "system_wq" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0xb68b66dd, "platform_driver_unregister" },
	{ 0xdde5bc5d, "unregister_tcp_dev_notifier" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0xf43ea2f6, "typec_partner_set_identity" },
	{ 0x306ccffd, "tcpm_inquire_pd_partner_inform" },
	{ 0xc734b488, "typec_register_partner" },
	{ 0xfde7f61e, "typec_unregister_partner" },
	{ 0x8738d34a, "set_usb_audio_sel_pin" },
	{ 0xd1269118, "typec_set_orientation" },
	{ 0xc9e79b4a, "typec_set_vconn_role" },
	{ 0xb3e23c17, "typec_set_pwr_opmode" },
	{ 0xdc42cbea, "typec_set_pwr_role" },
	{ 0x280c9244, "typec_set_data_role" },
	{ 0x2c352458, "typec_mux_set" },
	{ 0x4eec1779, "regulator_disable" },
	{ 0xa27d944, "regulator_enable" },
	{ 0xa55cf61f, "tcpm_typec_change_role" },
	{ 0x1a0974af, "tcpc_typec_is_act_as_sink_role" },
	{ 0x5a03e798, "tcpm_dpm_pd_vconn_swap" },
	{ 0x53ed9e0e, "tcpm_inquire_pd_vconn_role" },
	{ 0x4af61e5a, "tcpm_typec_role_swap" },
	{ 0x825ecfa7, "tcpm_dpm_pd_power_swap" },
	{ 0x3fb43ece, "tcpm_inquire_pd_power_role" },
	{ 0xbc252878, "tcpm_dpm_pd_data_swap" },
	{ 0xe7a2cb4c, "tcpm_inquire_pd_data_role" },
	{ 0xef81f61b, "tcpm_typec_change_role_postpone" },
	{ 0xce82ef75, "_dev_notice" },
	{ 0xe1db87f5, "typec_register_port" },
	{ 0xc6a03612, "extcon_set_property" },
	{ 0x7858a1c4, "tcpm_inquire_cc_polarity" },
	{ 0xf004c76e, "extcon_set_state_sync" },
	{ 0xd9495a81, "power_supply_set_property" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0x136209db, "power_supply_reg_notifier" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0xa8a72470, "extcon_set_property_capability" },
	{ 0x2cca347f, "devm_extcon_dev_register" },
	{ 0x5f6196f6, "devm_extcon_dev_allocate" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x9c330032, "power_supply_put" },
	{ 0xd52a658d, "typec_unregister_port" },
	{ 0xaac6bf59, "tcpc_class_complete_init" },
	{ 0xdb023102, "register_tcp_dev_notifier" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0xf6bc50f9, "tcpc_dev_get_by_name" },
	{ 0x4adae8ee, "devm_regulator_get" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0xf9a482f9, "msleep" },
	{ 0x6aefebc3, "_dev_info" },
	{ 0xfc45e713, "__platform_driver_register" },
	{ 0x92997ed8, "_printk" },
};

MODULE_INFO(depends, "tcpc_class,fsa4480-i2c");

MODULE_ALIAS("of:N*T*Cmediatek,rt-pd-manager");
MODULE_ALIAS("of:N*T*Cmediatek,rt-pd-managerC*");

MODULE_INFO(srcversion, "ECBC451A4CC72E1C0665A21");

MODULE_INFO(scmversion, "gec389ae37b33-dirty");

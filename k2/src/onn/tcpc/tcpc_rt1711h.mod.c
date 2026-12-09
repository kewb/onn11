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
	{ 0x4829a47e, "memcpy" },
	{ 0xc2c193d2, "__stack_chk_fail" },
	{ 0xd14fef22, "cpu_hwcap_keys" },
	{ 0x14b89635, "arm64_const_caps_ready" },
	{ 0x2d3385d3, "system_wq" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0x2cc98f97, "i2c_del_driver" },
	{ 0xafc088af, "i2c_smbus_write_byte_data" },
	{ 0xfb025172, "tcpm_shutdown" },
	{ 0x3ce4ca6f, "disable_irq" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0xce2840e7, "irq_set_irq_wake" },
	{ 0xfd257921, "pm_wakeup_ws_event" },
	{ 0x50d3eb08, "kthread_queue_work" },
	{ 0x92d5838e, "request_threaded_irq" },
	{ 0xcf2a6966, "up" },
	{ 0x1c336e9e, "tcpci_alert" },
	{ 0x6626afca, "down" },
	{ 0x90a8bed2, "gpiod_get_raw_value" },
	{ 0x5344c6e4, "gpiod_to_irq" },
	{ 0xb01f1abd, "gpio_to_desc" },
	{ 0xb1a37bd4, "gpiod_direction_input" },
	{ 0xac32689f, "sched_setscheduler" },
	{ 0x4addd462, "wake_up_process" },
	{ 0x955b0e2e, "kthread_worker_fn" },
	{ 0x15f9ecee, "kthread_create_on_node" },
	{ 0xc0117038, "__kthread_init_worker" },
	{ 0xb78ed138, "devm_gpio_request" },
	{ 0x656e4a6e, "snprintf" },
	{ 0xce82ef75, "_dev_notice" },
	{ 0xdc56ac1d, "tcpci_alert_status_clear" },
	{ 0xeb233a45, "__kmalloc" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0x30b6ac9a, "tcpc_device_register" },
	{ 0x5792f848, "strlcpy" },
	{ 0x98cf60b3, "strlen" },
	{ 0x87326190, "of_property_read_string" },
	{ 0x6aefebc3, "_dev_info" },
	{ 0x310f491c, "tcpci_unlock_typec" },
	{ 0x35e5f171, "tcpci_lock_typec" },
	{ 0xf17c4a7d, "of_get_named_gpio_flags" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x48fb7437, "pd_dbg_info" },
	{ 0xc3055d20, "usleep_range_state" },
	{ 0xf9a482f9, "msleep" },
	{ 0x4411a445, "__cfi_slowpath_diag" },
	{ 0x2baef3ed, "wakeup_source_unregister" },
	{ 0x40b26492, "tcpc_device_unregister" },
	{ 0xd57aa404, "tcpc_schedule_init_work" },
	{ 0x51bd64fa, "wakeup_source_register" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0xecadd3b, "i2c_smbus_read_i2c_block_data" },
	{ 0xd653b126, "sched_clock" },
	{ 0xeae3dfd6, "__const_udelay" },
	{ 0xa0f16db8, "i2c_smbus_write_i2c_block_data" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0xe92344bb, "tcpci_set_vconn" },
	{ 0xbdb05ee6, "tcpc_get_dev_data" },
};

MODULE_INFO(depends, "tcpc_class");

MODULE_ALIAS("i2c:rt1711h");
MODULE_ALIAS("i2c:rt1715");
MODULE_ALIAS("i2c:rt1716");
MODULE_ALIAS("i2c:cps8851");

MODULE_INFO(srcversion, "4405659E8237EB1F6E2B70B");

MODULE_INFO(scmversion, "gec389ae37b33-dirty");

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
	{ 0xdcb764ad, "memset" },
	{ 0x4829a47e, "memcpy" },
	{ 0xc2c193d2, "__stack_chk_fail" },
	{ 0x263c3152, "bcmp" },
	{ 0x93a5e727, "class_remove_file_ns" },
	{ 0xe182eaef, "class_unregister" },
	{ 0x82ac9013, "class_create_file_ns" },
	{ 0x8e212945, "__class_register" },
	{ 0xf15e728e, "del_timer_sync" },
	{ 0x2d3385d3, "system_wq" },
	{ 0x2cc98f97, "i2c_del_driver" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0x8c05688, "sysfs_remove_group" },
	{ 0xf0a627ac, "input_free_device" },
	{ 0x6b8866fb, "input_unregister_device" },
	{ 0xdd007012, "input_event" },
	{ 0xeba2a98f, "input_register_device" },
	{ 0x420c430d, "input_set_abs_params" },
	{ 0x9e3bb8f1, "input_allocate_device" },
	{ 0xb01f1abd, "gpio_to_desc" },
	{ 0x5344c6e4, "gpiod_to_irq" },
	{ 0x694339ce, "devm_request_threaded_irq" },
	{ 0x32e96165, "devm_gpio_request_one" },
	{ 0x98cf60b3, "strlen" },
	{ 0xbcab6ee6, "sscanf" },
	{ 0x53cc1237, "devm_kfree" },
	{ 0x1da5bdd1, "sysfs_create_group" },
	{ 0x5f9785d0, "devm_pinctrl_put" },
	{ 0x6312796c, "pinctrl_lookup_state" },
	{ 0x9d7c6324, "devm_pinctrl_get" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0x732ac580, "queue_work_on" },
	{ 0x5a921311, "strncmp" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0x136209db, "power_supply_reg_notifier" },
	{ 0xa571f6b0, "__mutex_init" },
	{ 0x6b81c38b, "power_supply_unreg_notifier" },
	{ 0x14315d1, "regulator_get_voltage" },
	{ 0x4eec1779, "regulator_disable" },
	{ 0xa27d944, "regulator_enable" },
	{ 0x9a45b209, "regulator_put" },
	{ 0x3095dd01, "regulator_set_voltage" },
	{ 0x6a40ac26, "regulator_count_voltages" },
	{ 0x7e5ef82f, "regulator_get" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x49cd25ed, "alloc_workqueue" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0xed55cabd, "mutex_unlock" },
	{ 0xd5977bfb, "mutex_lock" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0xf9a482f9, "msleep" },
	{ 0xb97233e8, "of_property_read_string_helper" },
	{ 0xba82ac8f, "of_find_property" },
	{ 0xf17c4a7d, "of_get_named_gpio_flags" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0xeb233a45, "__kmalloc" },
	{ 0xc6d09aa9, "release_firmware" },
	{ 0x37a0cba, "kfree" },
	{ 0x66cabad1, "pinctrl_select_state" },
	{ 0x656e4a6e, "snprintf" },
	{ 0x4411a445, "__cfi_slowpath_diag" },
	{ 0x6aefebc3, "_dev_info" },
	{ 0x2e2682d1, "request_firmware" },
	{ 0xfcec0987, "enable_irq" },
	{ 0x3ce4ca6f, "disable_irq" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0xc3055d20, "usleep_range_state" },
	{ 0x3dff1f08, "i2c_transfer" },
	{ 0xeae3dfd6, "__const_udelay" },
	{ 0x92997ed8, "_printk" },
	{ 0xfb83a2a6, "_dev_err" },
};

MODULE_INFO(depends, "");

MODULE_ALIAS("i2c:awinic_sar");

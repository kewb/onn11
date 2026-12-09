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
	{ 0xea0fd5fe, "kmalloc_caches" },
	{ 0x2d3385d3, "system_wq" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0x2cc98f97, "i2c_del_driver" },
	{ 0x37a0cba, "kfree" },
	{ 0x761937dc, "power_supply_unregister" },
	{ 0x2ea63034, "regulator_unregister" },
	{ 0x7181db30, "atomic_notifier_chain_unregister" },
	{ 0x1e42c653, "seq_printf" },
	{ 0x739706ab, "single_open" },
	{ 0x5dc6186, "single_release" },
	{ 0x8d452a34, "seq_read" },
	{ 0x9efacf32, "seq_lseek" },
	{ 0xd2ca564a, "debugfs_create_file" },
	{ 0xeebe12e4, "debugfs_create_dir" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0x3300c65, "rdev_get_drvdata" },
	{ 0xc151236f, "devm_regulator_register" },
	{ 0x7858a1c4, "tcpm_inquire_cc_polarity" },
	{ 0xf6bc50f9, "tcpc_dev_get_by_name" },
	{ 0x230fe579, "power_supply_register" },
	{ 0xce2840e7, "irq_set_irq_wake" },
	{ 0x4eec1779, "regulator_disable" },
	{ 0xa27d944, "regulator_enable" },
	{ 0x58327b0d, "sgm41513_dump_register" },
	{ 0x6aefebc3, "_dev_info" },
	{ 0x16c7a0e9, "sgm41513_enable_charger" },
	{ 0xeae3dfd6, "__const_udelay" },
	{ 0x47cf5483, "sgm41513_get_charger_full_status" },
	{ 0x1341b492, "power_supply_get_drvdata" },
	{ 0xfea1e7b4, "__pm_stay_awake" },
	{ 0x3b6fa98a, "__pm_relax" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0x722cf740, "sgm41513_disable_charger" },
	{ 0x190f3550, "get_subcharger" },
	{ 0x2b9997fb, "atomic_notifier_chain_register" },
	{ 0x732ac580, "queue_work_on" },
	{ 0x19a6e0f2, "power_supply_changed" },
	{ 0x3dba977b, "sgm41513_en_chg" },
	{ 0xd9495a81, "power_supply_set_property" },
	{ 0x9c330032, "power_supply_put" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0x5239aaef, "kmem_cache_alloc_trace" },
	{ 0xce82ef75, "_dev_notice" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0x2ead6a7c, "device_property_present" },
	{ 0x73bca09f, "gpiod_direction_output_raw" },
	{ 0x5344c6e4, "gpiod_to_irq" },
	{ 0xb01f1abd, "gpio_to_desc" },
	{ 0xb1a37bd4, "gpiod_direction_input" },
	{ 0xf17c4a7d, "of_get_named_gpio_flags" },
	{ 0xa15d2592, "device_property_read_u32_array" },
	{ 0x4adae8ee, "devm_regulator_get" },
	{ 0x82bb0350, "of_get_property" },
	{ 0x47229b5c, "gpio_request" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x51bd64fa, "wakeup_source_register" },
	{ 0x694339ce, "devm_request_threaded_irq" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0x6c5a30a7, "devm_usb_get_phy" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0xa571f6b0, "__mutex_init" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0xafc088af, "i2c_smbus_write_byte_data" },
	{ 0xed55cabd, "mutex_unlock" },
	{ 0xa1d780f3, "i2c_smbus_read_byte_data" },
	{ 0xd5977bfb, "mutex_lock" },
	{ 0x92997ed8, "_printk" },
};

MODULE_INFO(depends, "tcpc_class,sgm41513_charger");

MODULE_ALIAS("i2c:sgm41542");
MODULE_ALIAS("of:N*T*Csgm,sgm41542");
MODULE_ALIAS("of:N*T*Csgm,sgm41542C*");

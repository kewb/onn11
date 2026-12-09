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
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0x2cc98f97, "i2c_del_driver" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0x1e42c653, "seq_printf" },
	{ 0x739706ab, "single_open" },
	{ 0x5dc6186, "single_release" },
	{ 0x8d452a34, "seq_read" },
	{ 0x9efacf32, "seq_lseek" },
	{ 0xd2ca564a, "debugfs_create_file" },
	{ 0xeebe12e4, "debugfs_create_dir" },
	{ 0x9c330032, "power_supply_put" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0x1341b492, "power_supply_get_drvdata" },
	{ 0x230fe579, "power_supply_register" },
	{ 0xce82ef75, "_dev_notice" },
	{ 0x90a8bed2, "gpiod_get_raw_value" },
	{ 0x73bca09f, "gpiod_direction_output_raw" },
	{ 0x5344c6e4, "gpiod_to_irq" },
	{ 0xb01f1abd, "gpio_to_desc" },
	{ 0xb1a37bd4, "gpiod_direction_input" },
	{ 0xf17c4a7d, "of_get_named_gpio_flags" },
	{ 0xa15d2592, "device_property_read_u32_array" },
	{ 0x47229b5c, "gpio_request" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0xa571f6b0, "__mutex_init" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0xafc088af, "i2c_smbus_write_byte_data" },
	{ 0xed55cabd, "mutex_unlock" },
	{ 0xa1d780f3, "i2c_smbus_read_byte_data" },
	{ 0xd5977bfb, "mutex_lock" },
	{ 0x3300c65, "rdev_get_drvdata" },
	{ 0x6aefebc3, "_dev_info" },
	{ 0x92997ed8, "_printk" },
};

MODULE_INFO(depends, "");

MODULE_ALIAS("i2c:sgm41513");
MODULE_ALIAS("of:N*T*Csgm,sgm41513");
MODULE_ALIAS("of:N*T*Csgm,sgm41513C*");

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
	{ 0x304dd2d6, "param_ops_string" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0x2cc98f97, "i2c_del_driver" },
	{ 0x7fe2eb19, "class_destroy" },
	{ 0x8c05688, "sysfs_remove_group" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0x73bca09f, "gpiod_direction_output_raw" },
	{ 0xf17c4a7d, "of_get_named_gpio_flags" },
	{ 0x53cc1237, "devm_kfree" },
	{ 0xfe990052, "gpio_free" },
	{ 0x47229b5c, "gpio_request" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x40af62cf, "device_destroy" },
	{ 0x1da5bdd1, "sysfs_create_group" },
	{ 0x4f34d4f1, "device_create" },
	{ 0x273a8095, "dev_driver_string" },
	{ 0x3c7941db, "devm_backlight_device_register" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0x98cf60b3, "strlen" },
	{ 0x5c4cffba, "__class_create" },
	{ 0xbcab6ee6, "sscanf" },
	{ 0xa1d780f3, "i2c_smbus_read_byte_data" },
	{ 0x656e4a6e, "snprintf" },
	{ 0x43c190e4, "i2c_put_adapter" },
	{ 0x3dff1f08, "i2c_transfer" },
	{ 0x8406409d, "i2c_get_adapter" },
	{ 0xafc088af, "i2c_smbus_write_byte_data" },
	{ 0xeae3dfd6, "__const_udelay" },
	{ 0xb01f1abd, "gpio_to_desc" },
	{ 0xd4da82c0, "gpiod_set_raw_value" },
	{ 0x4411a445, "__cfi_slowpath_diag" },
	{ 0x92997ed8, "_printk" },
};

MODULE_INFO(depends, "");

MODULE_ALIAS("i2c:boe_backlight_common");

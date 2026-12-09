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
	{ 0xda571594, "cancel_delayed_work" },
	{ 0x1b7a6504, "iio_channel_release" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0x19a6e0f2, "power_supply_changed" },
	{ 0x9c330032, "power_supply_put" },
	{ 0xd9495a81, "power_supply_set_property" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0x1341b492, "power_supply_get_drvdata" },
	{ 0x2435705d, "iio_read_channel_processed" },
	{ 0x4a80079, "devm_iio_channel_get" },
	{ 0x986124cd, "of_property_match_string" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0xba82ac8f, "of_find_property" },
	{ 0xecadd3b, "i2c_smbus_read_i2c_block_data" },
	{ 0xa0f16db8, "i2c_smbus_write_i2c_block_data" },
	{ 0xf9a482f9, "msleep" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0x761937dc, "power_supply_unregister" },
	{ 0x49cd25ed, "alloc_workqueue" },
	{ 0x230fe579, "power_supply_register" },
	{ 0xf2194178, "i2c_register_driver" },
	{ 0x92997ed8, "_printk" },
};

MODULE_INFO(depends, "");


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
	{ 0x8070288, "param_ops_bool" },
	{ 0x148653, "vsnprintf" },
	{ 0x79aa04a2, "get_random_bytes" },
	{ 0x7f24de73, "jiffies_to_usecs" },
	{ 0xf02aa937, "wait_for_completion_interruptible_timeout" },
	{ 0xaafdc258, "strcasecmp" },
	{ 0xa916b694, "strnlen" },
	{ 0xfea1e7b4, "__pm_stay_awake" },
	{ 0xba82ac8f, "of_find_property" },
	{ 0x87326190, "of_property_read_string" },
	{ 0xa3a83f8c, "of_property_read_variable_u32_array" },
	{ 0x51ae23ec, "of_find_node_by_name" },
	{ 0xd653b126, "sched_clock" },
	{ 0xea0fd5fe, "kmalloc_caches" },
	{ 0x732ac580, "queue_work_on" },
	{ 0xce9884d7, "srcu_notifier_call_chain" },
	{ 0x5239aaef, "kmem_cache_alloc_trace" },
	{ 0xeae3dfd6, "__const_udelay" },
	{ 0x7f02188f, "__msecs_to_jiffies" },
	{ 0x8ddd8aad, "schedule_timeout" },
	{ 0xd14fef22, "cpu_hwcap_keys" },
	{ 0x14b89635, "arm64_const_caps_ready" },
	{ 0x4b0a3f52, "gic_nonsecure_priorities" },
	{ 0x15ba50a6, "jiffies" },
	{ 0xfd257921, "pm_wakeup_ws_event" },
	{ 0x3b6fa98a, "__pm_relax" },
	{ 0x3eeb2322, "__wake_up" },
	{ 0xd35cce70, "_raw_spin_unlock_irqrestore" },
	{ 0x34db050b, "_raw_spin_lock_irqsave" },
	{ 0xce82ef75, "_dev_notice" },
	{ 0x92540fbf, "finish_wait" },
	{ 0x1000e51, "schedule" },
	{ 0x8c26d495, "prepare_to_wait_event" },
	{ 0xfe487975, "init_wait_entry" },
	{ 0xb3f7646e, "kthread_should_stop" },
	{ 0xac32689f, "sched_setscheduler" },
	{ 0xb5b54b34, "_raw_spin_unlock" },
	{ 0xba8fbd64, "_raw_spin_lock" },
	{ 0x939fc2ef, "hrtimer_start_range_ns" },
	{ 0xcf2a6966, "up" },
	{ 0x6626afca, "down" },
	{ 0x536e1fa7, "alarm_cancel" },
	{ 0xfeb6361a, "alarm_start_relative" },
	{ 0xf8beca97, "cancel_delayed_work_sync" },
	{ 0xb8c2d95d, "kthread_stop" },
	{ 0x1fbe3658, "alarm_init" },
	{ 0x3ebd5214, "hrtimer_init" },
	{ 0x4addd462, "wake_up_process" },
	{ 0x15f9ecee, "kthread_create_on_node" },
	{ 0xd9a5ea54, "__init_waitqueue_head" },
	{ 0xef93df4b, "hrtimer_try_to_cancel" },
	{ 0xf9a482f9, "msleep" },
	{ 0xc3055d20, "usleep_range_state" },
	{ 0x2d3385d3, "system_wq" },
	{ 0xdf7a4c69, "__ubsan_handle_cfi_check_fail_abort" },
	{ 0x7fe2eb19, "class_destroy" },
	{ 0x5c3c7387, "kstrtoull" },
	{ 0x85df9b6c, "strsep" },
	{ 0xfb83a2a6, "_dev_err" },
	{ 0x98cf60b3, "strlen" },
	{ 0x656e4a6e, "snprintf" },
	{ 0x5c4cffba, "__class_create" },
	{ 0x4411a445, "__cfi_slowpath_diag" },
	{ 0xf4cff926, "_dev_warn" },
	{ 0x53cc1237, "devm_kfree" },
	{ 0x91406f94, "power_supply_get_property" },
	{ 0x136209db, "power_supply_reg_notifier" },
	{ 0xfafc9995, "power_supply_get_by_name" },
	{ 0xbf57e89e, "queue_delayed_work_on" },
	{ 0x608741b5, "__init_swait_queue_head" },
	{ 0x8dbcad91, "devm_kmalloc" },
	{ 0xe2d5255a, "strcmp" },
	{ 0x70ae2e0e, "class_for_each_device" },
	{ 0xed55cabd, "mutex_unlock" },
	{ 0xd5977bfb, "mutex_lock" },
	{ 0xff2c916f, "device_unregister" },
	{ 0x2baef3ed, "wakeup_source_unregister" },
	{ 0x75dd14d2, "srcu_notifier_chain_unregister" },
	{ 0x4c1feec0, "srcu_notifier_chain_register" },
	{ 0x51bd64fa, "wakeup_source_register" },
	{ 0x253af43d, "delayed_work_timer_fn" },
	{ 0x79cf5987, "init_timer_key" },
	{ 0x37a0cba, "kfree" },
	{ 0x80f2140f, "device_register" },
	{ 0xb704ae68, "device_set_of_node_from_dev" },
	{ 0xd75566fd, "dev_set_name" },
	{ 0xa571f6b0, "__mutex_init" },
	{ 0xa02d239a, "srcu_init_notifier_head" },
	{ 0x49cd25ed, "alloc_workqueue" },
	{ 0x92997ed8, "_printk" },
	{ 0x94f212bd, "class_find_device" },
};

MODULE_INFO(depends, "");


MODULE_INFO(srcversion, "23211F247C14CB92E73775C");

MODULE_INFO(scmversion, "gec389ae37b33-dirty");

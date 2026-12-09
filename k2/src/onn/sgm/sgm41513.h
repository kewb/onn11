/* SPDX-License-Identifier: GPL-2.0 */
/* onn. SGM41513 slave charger: helpers exported to the SGM41543D main charger */
#ifndef _SGM41513_H
#define _SGM41513_H

#include <linux/types.h>

struct sgm41513_device;

struct sgm41513_device *get_subcharger(void);
int sgm41513_enable_charger(struct sgm41513_device *sgm);
int sgm41513_disable_charger(struct sgm41513_device *sgm);
int sgm41513_dump_register(struct sgm41513_device *sgm);
int sgm41513_en_chg(bool en);
int sgm41513_get_charger_full_status(void);
int sgm41513_enable_vbus(struct sgm41513_device *sgm);
int sgm41513_disable_vbus(struct sgm41513_device *sgm);
int sgm41513_set_otg_voltage(struct sgm41513_device *sgm, int uv);
int sgm41513_set_input_curr_lim(struct sgm41513_device *sgm, int iindpm);

#endif /* _SGM41513_H */

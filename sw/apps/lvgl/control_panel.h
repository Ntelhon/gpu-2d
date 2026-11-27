// SPDX-License-Identifier: Apache-2.0
#ifndef G2D_CONTROL_PANEL_H
#define G2D_CONTROL_PANEL_H

#include <stdint.h>

#include "lvgl.h"

/* The panel on `parent` (640 x 480: the screen, or a showcase page). */
void control_panel_create(lv_obj_t *parent);
void control_panel_update(uint32_t elapsed_ms);

#endif

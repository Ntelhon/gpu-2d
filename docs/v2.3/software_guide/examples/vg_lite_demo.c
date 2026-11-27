// SPDX-License-Identifier: Apache-2.0
/* Draw a 2 by 2 image into a 4 by 4 linear surface and check every pixel. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "generated/g2d_regs.h"
#include "vg_lite.h"

static int check(const char *name, vg_lite_error_t status)
{
    if (status == VG_LITE_SUCCESS)
        return 1;
    fprintf(stderr, "%s failed (%d)\n", name, (int)status);
    return 0;
}

int main(void)
{
    static uint8_t source_pixels[] = {
        0, 0, 255, 255,  0, 255, 0, 255,
        255, 0, 0, 255,  255, 255, 255, 255
    };
    static const uint8_t black[] = {0, 0, 0, 255};
    vg_lite_buffer_t source = { .width = 2, .height = 2,
                               .format = VG_LITE_BGRA8888 };
    vg_lite_buffer_t target = { .width = 4, .height = 4,
                               .format = VG_LITE_BGRA8888 };
    vg_lite_matrix_t transform;
    vg_lite_uint8_t *planes[3] = {source_pixels, NULL, NULL};
    vg_lite_uint32_t row_bytes[3] = {8, 0, 0};
    vg_lite_uint32_t id;
    int result = 1;

    if (!check("init", vg_lite_init(0, 0)))
        return 1;
    if (!check("read ID", vg_lite_get_register(G2D_CSR_ID, &id)))
        goto done;
    if (id != G2D_CSR_ID_RESET) {
        fprintf(stderr, "unexpected GPU identifier\n");
        goto done;
    }
    if (!check("allocate source", vg_lite_allocate(&source)) ||
        !check("allocate target", vg_lite_allocate(&target)) ||
        !check("upload source", vg_lite_upload_buffer(&source, planes, row_bytes)) ||
        !check("clear", vg_lite_clear(&target, NULL, 0xff000000u)) ||
        !check("identity", vg_lite_identity(&transform)) ||
        !check("translate", vg_lite_translate(1, 1, &transform)) ||
        !check("blit", vg_lite_blit(&target, &source, &transform,
                                    VG_LITE_BLEND_NONE, 0, VG_LITE_FILTER_POINT)) ||
        !check("flush", vg_lite_flush()) ||
        !check("finish", vg_lite_finish()))
        goto done;

    for (int y = 0; y < 4; ++y) {
        for (int x = 0; x < 4; ++x) {
            const uint8_t *actual = (const uint8_t *)target.memory + y * target.stride + 4 * x;
            const uint8_t *expected = black;
            if (x >= 1 && x <= 2 && y >= 1 && y <= 2)
                expected = source_pixels + 8 * (y - 1) + 4 * (x - 1);
            if (memcmp(actual, expected, sizeof black) != 0) {
                fprintf(stderr, "pixel mismatch at (%d, %d)\n", x, y);
                goto done;
            }
        }
    }
    result = 0;

done:
    if (target.handle && !check("free target", vg_lite_free(&target)))
        result = 1;
    if (source.handle && !check("free source", vg_lite_free(&source)))
        result = 1;
    if (!check("close", vg_lite_close()))
        result = 1;
    if (result == 0)
        puts("PASS: clear and translated blit (16 pixels)");
    return result;
}

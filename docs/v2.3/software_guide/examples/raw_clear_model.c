// SPDX-License-Identifier: Apache-2.0
/* Model HAL example. Own the command stream exclusively. */
#include <stdint.h>
#include <stdio.h>

#include "g2d_hal.h"
#include "generated/g2d_regs.h"

static uint32_t load_state(unsigned index, unsigned count)
{
    return (G2D_OP_LOAD_STATE << 24) | (count << 16) | index;
}

static uint32_t xy(unsigned x, unsigned y)
{
    return x | (y << 16);
}

static void put_le32(uint8_t *dst, uint32_t word)
{
    for (unsigned i = 0; i < 4; ++i)
        dst[i] = (uint8_t)(word >> (8 * i));
}

int main(void)
{
    const g2d_hal_t *hal = g2d_hal_open();
    enum { WIDTH = 4, HEIGHT = 2, STRIDE = 64 };
    void *cmd = NULL, *target = NULL;
    uint32_t cmd_addr, target_addr;
    int submitted = 0, complete = 0, result = 1;

    if (!hal)
        return 1;
    if (hal->reg_read(hal->ctx, G2D_CSR_ID) != G2D_CSR_ID_RESET ||
        hal->mem_alloc(hal->ctx, 128, 64, &cmd, &cmd_addr) ||
        hal->mem_alloc(hal->ctx, STRIDE * HEIGHT, 64, &target, &target_addr))
        goto done;

    const uint32_t words[] = {
        load_state(G2D_ST_TGT_ADDR, 4), target_addr, STRIDE,
            G2D_FIELD_SET(G2D_ST_TGT_SIZE_W, WIDTH) | G2D_FIELD_SET(G2D_ST_TGT_SIZE_H, HEIGHT),
            G2D_FIELD_SET(G2D_ST_TGT_FMT_FMT, G2D_FMT_BGRA8888),
        load_state(G2D_ST_CLIP_MIN, 2), xy(0, 0), xy(WIDTH, HEIGHT),
        load_state(G2D_ST_BLEND, 4), G2D_ST_BLEND_RESET, G2D_ST_ALPHA_CTRL_RESET,
            G2D_ST_PAINT_CTRL_RESET, 0xff0000ffu,
        G2D_OP_DRAW_RECT << 24, xy(0, 0), xy(WIDTH, HEIGHT),
        (G2D_OP_FENCE << 24) | 1u, 1u
    };
    for (unsigned i = 0; i < sizeof words / sizeof words[0]; ++i)
        put_le32((uint8_t *)cmd + 4 * i, words[i]);

    hal->reg_write(hal->ctx, G2D_CSR_IRQ_STATUS,
                   G2D_FIELD_SET(G2D_CSR_IRQ_STATUS_FENCE, 1));
    hal->reg_write(hal->ctx, G2D_CSR_IRQ_ENABLE,
                   G2D_FIELD_SET(G2D_CSR_IRQ_ENABLE_FENCE, 1));
    if (!G2D_FIELD_GET(G2D_CSR_STATUS_KICK_FREE, hal->reg_read(hal->ctx, G2D_CSR_STATUS)))
        goto done;
    hal->cache_clean(hal->ctx, cmd, sizeof words);
    hal->cache_clean(hal->ctx, target, STRIDE * HEIGHT);
    hal->reg_write(hal->ctx, G2D_CSR_CMD_ADDR, cmd_addr);
    hal->reg_write(hal->ctx, G2D_CSR_CMD_KICK, G2D_FIELD_SET(G2D_CSR_CMD_KICK_SIZE, sizeof words));
    submitted = 1;

    for (unsigned i = 0; i < 1000; ++i) {
        if (hal->reg_read(hal->ctx, G2D_CSR_FENCE_SEQ) == 1u) {
            complete = 1;
            break;
        }
        if (G2D_FIELD_GET(G2D_CSR_STATUS_HALTED, hal->reg_read(hal->ctx, G2D_CSR_STATUS)))
            break;
        hal->wait(hal->ctx, 100);
    }
    if (!complete ||
        !G2D_FIELD_GET(G2D_CSR_IRQ_STATUS_FENCE, hal->reg_read(hal->ctx, G2D_CSR_IRQ_STATUS)))
        goto done;
    hal->reg_write(hal->ctx, G2D_CSR_IRQ_STATUS,
                   G2D_FIELD_SET(G2D_CSR_IRQ_STATUS_FENCE, 1));
    hal->cache_invalidate(hal->ctx, target, STRIDE * HEIGHT);
    for (unsigned y = 0; y < HEIGHT; ++y) {
        for (unsigned x = 0; x < WIDTH; ++x) {
            const uint8_t *p = (const uint8_t *)target + y * STRIDE + 4 * x;
            if (p[0] != 255 || p[1] != 0 || p[2] != 0 || p[3] != 255)
                goto done;
        }
    }
    result = 0;

done:
    if (!submitted || complete) {
        if (target)
            hal->mem_free(hal->ctx, target, target_addr);
        if (cmd)
            hal->mem_free(hal->ctx, cmd, cmd_addr);
    }
    g2d_hal_close(hal);
    if (result)
        fputs("FAIL: raw model command stream\n", stderr);
    else
        puts("PASS: raw DRAW_RECT, fence interrupt status and 8 pixels");
    return result;
}

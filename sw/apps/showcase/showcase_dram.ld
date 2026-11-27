/* SPDX-License-Identifier: Apache-2.0 */
/* G2D feature showcase (bare metal on Cheshire, sw/apps/showcase/showcase_chs.c): follows Cheshire's sw/link/dram.ld
 * (Apache-2.0) with a 16 MB program region [0x8000_0000, 0x8100_0000) as DOOM's (sw/apps/doom/doom_dram.ld): code,
 * LVGL and the heap up to 0x80F0_0000 (showcase_chs.c), the stack at its top; the G2D pool (G2D_POOL_ADDR) follows
 * at 0x8100_0000, the three frame buffers lie at 0x8400_0000 (SC_FB_BASE). */

ENTRY(_start)

INCLUDE cheshire_addrs.ldh

MEMORY
{
  program (rwx) : ORIGIN = 0x80000000, LENGTH = 0x01000000
}

SECTIONS {
  /DISCARD/ : { *(.riscv.attributes) *(.comment) }

  __stack_pointer$ = ORIGIN(program) + LENGTH(program) - 8;

  .text : {
    *(.text._start)
    *(.text)
    *(.text.*)
  } > program

  .misc : ALIGN(16) {
    *(.rodata)
    *(.rodata.*)
    *(.data)
    *(.data.*)
    *(.srodata)
    *(.srodata.*)
    *(.sdata)
    *(.sdata.*)
  } > program

  __global_pointer$ = ADDR(.misc) + SIZEOF(.misc) / 2;

  .bss : ALIGN(16) {
    __bss_start = .;
    *(.bss)
    *(.bss.*)
    *(.sbss)
    *(.sbss.*)
    __bss_end = .;
  } > program

  .bulk : ALIGN(16) {
    *(.bulk)
    *(.bulk.*)
  } > program

  __axirtgrd_base_addr__ = 0x020C1ffc;
}

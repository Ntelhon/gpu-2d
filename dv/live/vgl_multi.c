/* SPDX-License-Identifier: Apache-2.0 */
/* Several vgl_scene scripts one after the other in one process, as the bare-metal FPGA test runs them
 * (sw/apps/baremetal/g2d_fpga_test.c run_scenes): vgl_scene.c built with G2D_BAREMETAL (dump prints a CRC,
 * buffers freed at the end of each script). With the live backend and G2D_LIVE_KEEP=1 the same GPU instance and
 * memory serve every script, so state one scene leaves behind reaches the next (Q-FPGA-10 sweep).
 * Usage: vgl_multi_live_<cfg> <script> [<script> ...]; prints "SCENE <n> <file>" before each script. */
#include <stdio.h>
#include <stdlib.h>

int vgl_scene_main(int argc, char **argv);

int main(int argc, char **argv)
{
    char arg0[] = "vgl_scene";
    char *av[] = {arg0, NULL};
    int i, fails = 0;
    FILE *in0 = stdin;
    for (i = 1; i < argc; i++) {
        FILE *f = fopen(argv[i], "r");
        if (!f) {
            fprintf(stderr, "vgl_multi: cannot open %s\n", argv[i]);
            return 2;
        }
        printf("SCENE %d %s\n", i - 1, argv[i]);
        fflush(stdout);
        stdin = f;
        if (vgl_scene_main(1, av))
            fails++;
        stdin = in0;
        fclose(f);
        printf("SCENE_END %d\n", i - 1);
        fflush(stdout);
    }
    return fails ? 1 : 0;
}

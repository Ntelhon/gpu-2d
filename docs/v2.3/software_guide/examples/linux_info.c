// SPDX-License-Identifier: Apache-2.0
/* Query the Linux device without submitting work. */
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "generated/g2d_regs.h"
#include "uapi/g2d_ioctl.h"

int main(int argc, char **argv)
{
    struct g2d_info info = {0};
    const char *device = argc > 1 ? argv[1] : "/dev/g2d";
    int fd = open(device, O_RDWR | O_CLOEXEC);

    if (fd < 0) {
        perror("open G2D");
        return 1;
    }
    if (ioctl(fd, G2D_IOC_INFO, &info) < 0) {
        perror("G2D_IOC_INFO");
        close(fd);
        return 1;
    }
    if (close(fd) < 0) {
        perror("close G2D");
        return 1;
    }
    if (info.ioctl_version != G2D_IOCTL_VERSION || info.id != G2D_CSR_ID_RESET) {
        fputs("G2D identity or ioctl version mismatch\n", stderr);
        return 1;
    }
    printf("G2D ABI %u, IP 0x%06x, HWCFG 0x%08x, pool %" PRIu64 " bytes\n",
           (unsigned)info.ioctl_version, (unsigned)info.version,
           (unsigned)info.hwcfg, (uint64_t)info.pool_size);
    return 0;
}

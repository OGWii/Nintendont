#include "rust_controller.h"

unsigned int nin_stage_gc_input(const unsigned char *report, int actual,
    unsigned int capacity, volatile unsigned char *packet)
{
    int connected;
    unsigned int port, offset, i;

    if (!report || !packet || actual != (int)NIN_RUST_GC_REPORT_BYTES ||
        capacity < NIN_RUST_GC_REPORT_BYTES)
        return 0;

    connected = nin_rust_gc_validate(report, (unsigned int)actual);
    if (connected < 0)
        return 0;

    /* Keep Nintendont's existing PPC input format and status/rumble bits.
     * A disconnected port has no live buttons or axes to pass to the game. */
    packet[0] = report[0];
    for (port = 0; port < 4; ++port) {
        offset = 1 + 9 * port;
        packet[offset] = report[offset];
        for (i = 1; i < 9; ++i)
            packet[offset + i] = (connected & (1 << port)) ? report[offset + i] : 0;
    }
    return NIN_RUST_GC_REPORT_BYTES;
}

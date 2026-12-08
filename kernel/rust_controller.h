#ifndef NIN_RUST_CONTROLLER_H
#define NIN_RUST_CONTROLLER_H

#define NIN_RUST_GC_REPORT_BYTES 37u

/* -1 means malformed; otherwise the low four bits are the connected ports. */
int nin_rust_gc_validate(const unsigned char *report, unsigned int length);

/* Return the number of bytes the caller should flush to shared memory.
 * A failed/short IOS transfer or malformed frame publishes nothing. */
unsigned int nin_stage_gc_input(const unsigned char *report, int actual,
    unsigned int capacity, volatile unsigned char *packet);

#endif

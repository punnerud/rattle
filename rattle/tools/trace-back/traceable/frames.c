// SPDX-License-Identifier: Apache-2.0
// What a development build adds: the return addresses on the stack, and the image's own code.
#include <mach-o/getsect.h>
#include <mach-o/ldsyms.h>
#include <stdint.h>
#include <string.h>

// Baseline and Quick code both keep x29 as a chain of frame records, which ends in 0.
__attribute__((noinline)) void trace_back_frames(uint64_t *out) {
    uint64_t *frame = __builtin_frame_address(0);
    for (int i = 0; i < 24 && frame; i++) {
        out[i] = frame[1] - (uint64_t)&_mh_execute_header;
        frame = (uint64_t *)frame[0];
    }
}

uint64_t trace_back_base(void) { return (uint64_t)&_mh_execute_header; }

// `at` counts from the image's start. It reads __text and nothing else.
uint64_t trace_back_code(uint64_t at, uint8_t *out, uint64_t size) {
    unsigned long length = 0;
    uint8_t *text = getsectiondata(&_mh_execute_header, "__TEXT", "__text", &length);
    uint64_t start = (uint64_t)text - (uint64_t)&_mh_execute_header;
    if (!text || at < start || at >= start + length) return 0;
    if (size > start + length - at) size = start + length - at;
    memcpy(out, text + (at - start), size);
    return size;
}

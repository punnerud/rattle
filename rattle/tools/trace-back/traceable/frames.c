// SPDX-License-Identifier: Apache-2.0
// What a development build adds: the return addresses on the stack, and the image's own code.
#include <mach-o/getsect.h>
#include <mach-o/ldsyms.h>
#include <stdint.h>
#include <string.h>

// Our code keeps x5 as a chain of frame records, which ends in 0. It calls C through the runtime's `_call_c`, whose own
// frame has x29 and x30, and then x3 and x5 as they were (compiler/backend/runtime/src/macos_arm64/pushed.rt).
enum { KEPT_X5 = 3 };

__attribute__((noinline)) void trace_back_frames(uint64_t *out) {
    uint64_t *frame = __builtin_frame_address(0);
    out[0] = frame[1] - (uint64_t)&_mh_execute_header;
    frame = (uint64_t *)((uint64_t *)frame[0])[KEPT_X5];
    for (int i = 1; i < 24 && frame; i++) {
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

// SPDX-License-Identifier: Apache-2.0
// Deterministic test of the Linux shim's handling of zero placeholders, and of what recvmsg writes back.
// Only the kernel reply is simulated. Run separately from real socket I/O.
#define _DARWIN_C_SOURCE 1
#include <assert.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <string.h>

static unsigned rights;
static int replies;
// The caller's header, which "another thread" changes while the call waits.
static unsigned char *shared_header;
static ssize_t placeholder(int fd, struct msghdr *msg, int flags) {
    if (shared_header) {
        memset(shared_header, 0xEE, 8);        // the address
        memset(shared_header + 12, 0xEE, 28);  // padding, the buffers and the control data's address
        memset(shared_header + 52, 0xEE, 4);   // padding
        msg->msg_controllen = 0;
        msg->msg_namelen = 0;
        msg->msg_flags = 0;
        return 1;
    }
    assert(fd == -1 && (flags & MSG_PEEK) && (flags & MSG_DONTWAIT));
    assert(msg->msg_iovlen == 1 && msg->msg_iov[0].iov_len == 1);
    assert(msg->msg_controllen >= CMSG_SPACE(rights * sizeof(int)));
    *(char *)msg->msg_iov[0].iov_base = 'm';
    msg->msg_controllen = CMSG_SPACE(rights * sizeof(int));
    memset(msg->msg_control, 0, msg->msg_controllen);
    struct cmsghdr *h = CMSG_FIRSTHDR(msg);
    assert(h);
    h->cmsg_level = SOL_SOCKET;
    h->cmsg_type = SCM_RIGHTS;
    h->cmsg_len = CMSG_LEN(rights * sizeof(int));
    msg->msg_flags = 0;
    replies++;
    return 1;
}

#define recvmsg(...) placeholder(__VA_ARGS__)
#include "../shim.c"
#undef recvmsg

int main(void) {
    // A leaked placeholder would expose, change the flags of, or close fd 0.
    assert(fcntl(0, F_SETFD, 0) == 0);
    const unsigned counts[] = {1, 64, 254};
    const unsigned rooms[] = {0, 19, 20, 24, 64};
    for (unsigned i = 0; i < sizeof counts / sizeof counts[0]; i++) {
        rights = counts[i];
        for (unsigned j = 0; j < sizeof rooms / sizeof rooms[0]; j++) {
            char data = 0;
            struct iovec iov = {&data, 1};
            unsigned char control[64], expected[64];
            memset(control, 0xaa, sizeof control);
            memcpy(expected, control, sizeof expected);
            struct lx_msghdr msg = {
                .iov = (uintptr_t)&iov, .iov_count = 1,
                .control = rooms[j] ? (uintptr_t)control : 0, .control_size = rooms[j]
            };
            assert(sys_recvmsg(-1, (long)&msg, 2 | 0x40 | 0x40000000, 0, 0, 0) == 1);
            assert(data == 'm' && msg.control_size == 0 && (msg.flags & 8));
            assert(memcmp(control, expected, sizeof control) == 0);
            assert(fcntl(0, F_GETFD) == 0);
        }
    }
    assert(replies == 15);
    puts("15 synthetic SCM_RIGHTS peek cases passed");

    // recvmsg writes back the address's size, the control data's size and the flags, and no other byte.
    for (int with_name = 0; with_name < 2; with_name++) {
        char data = 0, name[16];
        struct iovec iov = {&data, 1};
        struct lx_msghdr msg = {
            .name = with_name ? (uintptr_t)name : 0, .name_size = with_name ? sizeof name : 0,
            .iov = (uintptr_t)&iov, .iov_count = 1,
        };
        shared_header = (unsigned char *)&msg;
        assert(sys_recvmsg(-1, (long)&msg, 0, 0, 0, 0) == 1);
        shared_header = NULL;
        const unsigned char *h = (const unsigned char *)&msg;
        for (int at = 0; at < 56; at++)
            if (at < 8 || (at >= 12 && at < 40) || at >= 52) assert(h[at] == 0xEE);
        assert(msg.control_size == 0 && msg.flags == 0);
        if (!with_name) assert(msg.name_size == 0);
    }
    puts("2 recvmsg write-back cases passed");
    return 0;
}

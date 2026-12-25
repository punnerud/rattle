// SPDX-License-Identifier: Apache-2.0
//
// What `SystemCalls.antt` says `recvmsg` does with its header, held against the macOS that runs this: it may change
// bytes 8-11 (with a name) and 40-47, and every other byte, padding and fields that the call doesn't use among them,
// is as it was, after a success and after a failure. The header has 56 bytes here, as the table's row loads.
//
// msghdr [RANGE...]: the bytes that may change, as FIRST-END, by default 8-12 40-48. It fails also if macOS never
// changed a byte of one of the ranges, so that a range can't be there for nothing. A test of one Mac, not a proof.
#include <errno.h>
#include <netinet/in.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <unistd.h>

#define SIZE 56
static int ranges[8][2] = { { 8, 12 }, { 40, 48 } }, range_count = 2, used[8], faults;

static int range_of(int at) {
    for (int k = 0; k < range_count; k++) if (at >= ranges[k][0] && at < ranges[k][1]) return k;
    return -1;
}

#define PUT(offset, value) do { __typeof__(value) v_ = (value); memcpy(h + (offset), &v_, sizeof v_); } while (0)

enum outcome { SUCCESS, NOTHING_THERE, BAD_DESCRIPTOR, NO_BUFFERS, BAD_LIST };

// One call, on a header that is a pattern but for the fields that the call reads.
static void one(int with_name, int with_control, int room, int pattern, enum outcome outcome) {
    int got = socket(AF_INET, SOCK_DGRAM, 0), sends = socket(AF_INET, SOCK_DGRAM, 0), on = 1;
    struct sockaddr_in at = { .sin_len = sizeof at, .sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK) };
    socklen_t length = sizeof at;
    if (got < 0 || sends < 0 || bind(got, (void *)&at, sizeof at) || getsockname(got, (void *)&at, &length)) exit(2);
    if (with_control && setsockopt(got, IPPROTO_IP, IP_RECVDSTADDR, &on, sizeof on)) exit(2);
    if (outcome == SUCCESS && sendto(sends, "0123456789", 10, 0, (void *)&at, sizeof at) != 10) exit(2);
    if (outcome == SUCCESS) usleep(1000);

    unsigned char h[SIZE], before[SIZE], name[64], control[128], data[32];
    for (int i = 0; i < SIZE; i++) h[i] = (unsigned char)(pattern + 7 * i);
    struct iovec list = { data, (size_t)room };
    PUT(0, with_name ? (void *)name : NULL);
    if (with_name) PUT(8, (socklen_t)sizeof name);
    PUT(16, outcome == BAD_LIST ? (struct iovec *)8 : &list);
    PUT(24, outcome == NO_BUFFERS ? (int)0 : (int)1);
    PUT(32, with_control ? (void *)control : NULL);
    if (with_control) PUT(40, (socklen_t)sizeof control);
    memcpy(before, h, SIZE);

    ssize_t result = recvmsg(outcome == BAD_DESCRIPTOR ? -1 : got, (struct msghdr *)h, MSG_DONTWAIT);
    if ((result >= 0) != (outcome == SUCCESS)) {
        printf("FAIL the call of outcome %d answered %zd (errno %d)\n", outcome, result, errno);
        faults++;
    }
    for (int i = 0; i < SIZE; i++)
        if (h[i] != before[i]) {
            int k = range_of(i);
            if (result < 0 || k < 0 || (k >= 0 && i >= 8 && i < 12 && !with_name)) {
                printf("FAIL byte %d changed from %02x to %02x (name %d, control %d, outcome %d)\n",
                       i, before[i], h[i], with_name, with_control, outcome);
                faults++;
            } else {
                used[k] = 1;
            }
        }
    close(got);
    close(sends);
}

int main(int argc, char **argv) {
    _Static_assert(sizeof(struct msghdr) == 48 && offsetof(struct msghdr, msg_namelen) == 8
                   && offsetof(struct msghdr, msg_controllen) == 40 && offsetof(struct msghdr, msg_flags) == 44, "layout");
    if (argc > 1) {
        range_count = 0;
        for (int i = 1; i < argc && range_count < 8; i++, range_count++)
            if (sscanf(argv[i], "%d-%d", &ranges[range_count][0], &ranges[range_count][1]) != 2) return 2;
    }
    int calls = 0;
    for (int pattern = 0x35; pattern <= 0xc5; pattern += 0x90)
        for (int with_name = 0; with_name < 2; with_name++)
            for (int with_control = 0; with_control < 2; with_control++)
                for (int room = 4; room <= 32; room += 28)
                    for (enum outcome outcome = SUCCESS; outcome <= BAD_LIST; outcome++, calls++)
                        one(with_name, with_control, room, pattern, outcome);
    for (int k = 0; k < range_count; k++)
        if (!used[k]) {
            printf("FAIL no byte of %d-%d ever changed\n", ranges[k][0], ranges[k][1]);
            faults++;
        }
    printf("%d calls of recvmsg, %d faults\n", calls, faults);
    return faults != 0;
}

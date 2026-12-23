// SPDX-License-Identifier: Apache-2.0
// Compiled with start.c, a library whose runtime can't start.
#include <errno.h>
#include <pthread.h>
int rattle_build_start(int count, char **args, char **environment) { return 0; }
int fail_create(pthread_t *thread, const pthread_attr_t *attributes, void *(*start)(void *), void *argument) { return EAGAIN; }

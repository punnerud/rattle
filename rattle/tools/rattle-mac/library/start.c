// SPDX-License-Identifier: Apache-2.0
// Starts the runtime of a Rattle library for C. Each library has a runtime of its own. A program that links several has
// one `rattle_library_init`, whichever the linker found first, so that one starts all of them.
#include "rattle.h"
#include "library.h"
#include <crt_externs.h>
#include <dlfcn.h>
#include <errno.h>
#include <mach-o/dyld.h>
#include <mach-o/getsect.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern int rattle_build_start(int, char **, char **);

// How the libraries of a process find each other: each image has this in a section of its own. A later version may only
// add fields.
#define SEGMENT "__DATA"
#define SECTION "__rattle_lib"
#define MAGIC "rattle library"
struct library {
    char magic[16];
    int (*start)(void);
};

struct found {
    const struct library *library;
    struct found *next;
};

static pthread_once_t once = PTHREAD_ONCE_INIT;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static int ready;
static int error;

static pthread_once_t looked = PTHREAD_ONCE_INIT;
static pthread_mutex_t list_lock = PTHREAD_MUTEX_INITIALIZER;
static struct found *others;
static int look_error;

// A program can have several libraries and gets one error, so each says which one it is.
static void report(int status) {
    Dl_info info;
    const char *path = dladdr(&once, &info) ? info.dli_fname : "a Rattle library";
    char text[1280];
    int length = snprintf(text, sizeof text, "rattle: the runtime of %.1024s failed to start: %s\n", path, strerror(status));
    if (length > 0) write(STDERR_FILENO, text, (size_t)length);
}

static void finish(int status) {
    if (status) report(status);
    pthread_mutex_lock(&lock);
    error = status;
    ready = 1;
    rattle_library_state = status ? FAILED : STARTED;
    pthread_cond_broadcast(&changed);
    pthread_mutex_unlock(&lock);
}

// Called from Rattle main. Returning would terminate the host process.
void rattle_build_park(void) {
    finish(0);
    pthread_mutex_lock(&lock);
    for (;;) pthread_cond_wait(&changed, &lock);
}

static void *start(void *unused) {
    rattle_build_start(*_NSGetArgc(), *_NSGetArgv(), *_NSGetEnviron());
    finish(EIO);
    return NULL;
}

static void launch(void) {
    pthread_t thread;
    int status = pthread_create(&thread, NULL, start, NULL);
    if (status) finish(status);
    else pthread_detach(thread);
}

// Starts this library alone. Another library's `rattle_library_init` calls it too, so it must not start others.
static int start_this(void) {
    int status = pthread_once(&once, launch);
    if (status) return status;
    pthread_mutex_lock(&lock);
    while (!ready) pthread_cond_wait(&changed, &lock);
    status = error;
    pthread_mutex_unlock(&lock);
    return status;
}

__attribute__((used, section(SEGMENT "," SECTION))) static struct library this_library = {MAGIC, start_this};

__attribute__((constructor)) static void wait_for_init(void) {
    // Another image's constructor can have started this library already.
    int unknown = UNKNOWN;
    atomic_compare_exchange_strong(&rattle_library_state, &unknown, NOT_STARTED);
}

// dyld calls this for each image that is loaded, and later for each new one, before the image can be unloaded again.
// A Rattle library stays loaded for good (pin.c), so the pointer stays valid.
static void note(const struct mach_header *header, intptr_t slide) {
    unsigned long size = 0;
    const struct library *library =
        (const void *)getsectiondata((const struct mach_header_64 *)header, SEGMENT, SECTION, &size);
    if (!library || library == &this_library || size < sizeof *library) return;
    if (memcmp(library->magic, this_library.magic, sizeof library->magic)) return;
    struct found *found = malloc(sizeof *found);
    pthread_mutex_lock(&list_lock);
    if (found) {
        *found = (struct found){library, others};
        others = found;
    } else {
        look_error = ENOMEM;
    }
    pthread_mutex_unlock(&list_lock);
}

static void look(void) {
    _dyld_register_func_for_add_image(note);
}

static int start_all(void) {
    int first = start_this();
    int status = pthread_once(&looked, look);
    pthread_mutex_lock(&list_lock);
    if (!status) status = look_error;
    // Only the front of the list changes.
    struct found *found = others;
    pthread_mutex_unlock(&list_lock);
    if (!first) first = status;
    for (; found; found = found->next) {
        status = found->library->start();
        if (!first) first = status;
    }
    return first;
}

int rattle_library_init(void) {
    // Cancellation at cond_wait reacquires the mutex before unwinding.
    // Defer it until after unlock so other initializers cannot be stranded.
    int previous;
    int status = pthread_setcancelstate(PTHREAD_CANCEL_DISABLE, &previous);
    if (status) return status;
    status = start_all();
    pthread_setcancelstate(previous, NULL);
    return status;
}

// SPDX-License-Identifier: Apache-2.0
// loaded [own|other|threads|cross] FIRST SECOND: opens two libraries with dlopen.
#include <dlfcn.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef int start(void);
typedef uint64_t add(uint64_t);

static void *get(void *library, const char *name) {
    void *found = dlsym(library, name);
    if (!found) puts(dlerror());
    return found;
}

static void *call(void *init) {
    for (int i = 0; i < 1000; i++) {
        if (((start *)init)()) return init;
    }
    return NULL;
}

int main(int count, char **args) {
    if (count != 4) return 1;
    const char *how = args[1];
    void *first = dlopen(args[2], RTLD_NOW | RTLD_LOCAL);
    if (!first) return 2;
    start *init_first = (start *)get(first, "rattle_library_init");
    if (init_first() || ((add *)get(first, "first_add"))(1) != 2) return 3;
    void *second = dlopen(args[3], RTLD_NOW | RTLD_LOCAL);
    if (!second) return 4;
    start *init_second = (start *)get(second, "rattle_library_init");
    add *second_add = (add *)get(second, "second_add");
    if (!strcmp(how, "other")) {
        // The first library's init knows of the second one too, if it is called again.
        if (init_first()) return 5;
    } else if (!strcmp(how, "own")) {
        if (init_second()) return 5;
    } else if (!strcmp(how, "threads")) {
        pthread_t threads[8];
        for (int i = 0; i < 8; i++) pthread_create(&threads[i], NULL, call, i % 2 ? (void *)init_first : (void *)init_second);
        for (int i = 0; i < 8; i++) {
            void *failed;
            pthread_join(threads[i], &failed);
            if (failed) return 5;
        }
    }
    if (second_add(1) != 101) return 6;
    // It stays loaded, so its entry in the first library's list stays valid.
    if (dlclose(second) || init_first() || second_add(2) != 102) return 7;
    puts("ok");
    return 0;
}

// SPDX-License-Identifier: Apache-2.0
// both LIBRARY EARLY: the first init of a library, while dlopen runs a constructor that calls another library's.
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>

static void *load(void *path) {
    return dlopen(path, RTLD_NOW | RTLD_LOCAL);
}

int main(int count, char **args) {
    if (count != 3) return 1;
    void *library = dlopen(args[1], RTLD_NOW | RTLD_LOCAL);
    int (*init)(void) = library ? (int (*)(void))dlsym(library, "rattle_library_init") : NULL;
    if (!init) return 2;
    pthread_t thread;
    void *early;
    if (pthread_create(&thread, NULL, load, args[2])) return 3;
    if (init()) return 4;
    if (pthread_join(thread, &early) || !early) return 5;
    puts("ok");
    return 0;
}

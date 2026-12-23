// SPDX-License-Identifier: Apache-2.0
// linked [none|panic|threads]: calls each library that it is linked with. FAILS is what init has to give.
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
int rattle_library_init(void);
uint64_t first_add(uint64_t), second_add(uint64_t), first_item(size_t);
#ifdef THIRD
uint64_t third_add(uint64_t);
#endif

static void *init(void *status) {
    *(int *)status = rattle_library_init();
    return NULL;
}

int main(int count, char **args) {
    const char *how = count > 1 ? args[1] : "";
    if (!strcmp(how, "none")) return second_add(1) == 101 ? 0 : 1;
    if (!strcmp(how, "threads")) {
        pthread_t threads[8];
        int status[8];
        for (int i = 0; i < 8; i++) pthread_create(&threads[i], NULL, init, &status[i]);
        for (int i = 0; i < 8; i++) {
            pthread_join(threads[i], NULL);
            if (status[i]) return 2;
        }
    }
    int status = rattle_library_init();
    if (status != rattle_library_init()) return 3;
    if (status) {
        printf("init %d\n", status);
        return 4;
    }
    if (!strcmp(how, "panic")) return (int)first_item(5);
    if (first_add(1) != 2 || second_add(1) != 101) return 5;
#ifdef THIRD
    if (third_add(1) != 1001) return 6;
#endif
    puts("ok");
    return 0;
}

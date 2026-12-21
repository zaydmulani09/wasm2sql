#include <stdint.h>
#include <stdlib.h>

int __THREW__;
int __threwValue;
static uint32_t temp_ret0;
static uint32_t setjmp_id;

void setTempRet0(uint32_t v) {
    temp_ret0 = v;
}

uint32_t getTempRet0(void) {
    return temp_ret0;
}

__attribute__((export_name("setThrew"))) void setThrew(int threw, int value) {
    if (__THREW__ == 0) {
        __THREW__ = threw;
        __threwValue = value;
    }
}

typedef struct {
    uint32_t id;
    uint32_t label;
} entry_t;

entry_t *saveSetjmp(uint32_t *env, uint32_t label, entry_t *table, uint32_t size) {
    setjmp_id++;
    *env = setjmp_id;
    for (uint32_t i = 0; i < size; i++) {
        if (table[i].id == 0) {
            table[i].id = setjmp_id;
            table[i].label = label;
            table[i + 1].id = 0;
            setTempRet0(size);
            return table;
        }
    }
    size *= 2;
    table = realloc(table, sizeof(entry_t) * (size + 1));
    setjmp_id--;
    table = saveSetjmp(env, label, table, size);
    setTempRet0(size);
    return table;
}

uint32_t testSetjmp(uint32_t id, entry_t *table, uint32_t size) {
    for (uint32_t i = 0; i < size; i++) {
        uint32_t cur = table[i].id;
        if (cur == 0) {
            break;
        }
        if (cur == id) {
            return table[i].label;
        }
    }
    return 0;
}

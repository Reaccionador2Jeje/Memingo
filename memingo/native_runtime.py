"""C11 support for Memingo's native, memory-managed value types.

Kept as source so emitted C is self-contained and can be inspected or compiled
without Python. Only strings and homogeneous whole lists are heap values;
neither can refer to another heap value, so cycles cannot occur.
"""
RUNTIME = r'''
#include <stdint.h>
#include <stdbool.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
#include <string.h>
#include <math.h>

static void mgo_trap(const char *message) {
    fprintf(stderr, "Memingo native error: %s\n", message);
    exit(1);
}
static inline int64_t mgo_add(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_add_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_sub(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_sub_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_mul(int64_t a, int64_t b) {
    int64_t out;
    if (__builtin_mul_overflow(a, b, &out)) mgo_trap("whole overflow");
    return out;
}
static inline int64_t mgo_mod(int64_t a, int64_t b) {
    if (b == 0) mgo_trap("modulo by zero");
    if (a == INT64_MIN && b == -1) return 0;
    int64_t r = a % b;
    return (r != 0 && ((r < 0) != (b < 0))) ? r + b : r;
}
static inline double mgo_finite(double x) {
    if (!isfinite(x)) mgo_trap("party overflow or non-finite value");
    return x;
}
static inline double mgo_div(double a, double b) {
    if (b == 0.0) mgo_trap("division by zero");
    return mgo_finite(a / b);
}
static inline double mgo_fmod(double a, double b) {
    if (b == 0.0) mgo_trap("modulo by zero");
    double r = fmod(a, b);
    if (r == 0.0) return copysign(0.0, b);
    return mgo_finite((r < 0) != (b < 0) ? r + b : r);
}
static inline void mgo_spill_whole(int64_t v) { printf("%" PRId64 "\n", v); }
static inline void mgo_spill_based(bool v) { puts(v ? "based" : "cringe"); }
static inline void mgo_spill_party(double v) {
    /* Find a short round-trip spelling. Python's repr may still differ in edge cases. */
    char buffer[64];
    int precision;
    for (precision = 1; precision <= 17; ++precision) {
        snprintf(buffer, sizeof buffer, "%.*g", precision, v);
        if (strtod(buffer, NULL) == v) break;
    }
    char *exponent = strchr(buffer, 'e');
    if (exponent) {
        int e = atoi(exponent + 1);
        if (e >= -4 && e < 16) {
            int decimals = precision - 1 - e;
            snprintf(buffer, sizeof buffer, "%.*f", decimals > 0 ? decimals : 0, v);
        }
    }
    fputs(buffer, stdout);
    if (!strchr(buffer, '.') && !strchr(buffer, 'e') && !strchr(buffer, 'E')) fputs(".0", stdout);
    putchar('\n');
}
#ifdef MGO_VERIFY_HEAP
static size_t mgo_live_allocations;
#endif
static inline void *mgo_alloc(size_t size) {
    void *p = malloc(size ? size : 1);
    if (!p) mgo_trap("allocation failed");
#ifdef MGO_VERIFY_HEAP
    ++mgo_live_allocations;
#endif
    return p;
}
static inline void *mgo_realloc(void *old, size_t size) {
    bool new_allocation = old == NULL;
    void *p = realloc(old, size);
    if (!p) mgo_trap("allocation failed");
#ifdef MGO_VERIFY_HEAP
    if (new_allocation) ++mgo_live_allocations;
#else
    (void)new_allocation;
#endif
    return p;
}
static inline void mgo_free(void *p) {
#ifdef MGO_VERIFY_HEAP
    if (p) {
        if (!mgo_live_allocations) mgo_trap("heap accounting underflow");
        --mgo_live_allocations;
    }
#endif
    free(p);
}
static inline void mgo_verify_heap(void) {
#ifdef MGO_VERIFY_HEAP
    if (mgo_live_allocations != 0) mgo_trap("native heap has unreleased values");
#endif
}
static inline int64_t mgo_length(size_t n) {
    if (n > INT64_MAX) mgo_trap("length exceeds whole range");
    return (int64_t)n;
}
static inline size_t mgo_index(size_t len, int64_t i) {
    int64_t n = mgo_length(len);
    if (i < 0) {
        if (i < -n) mgo_trap("index out of bounds");
        i += n;
    }
    if (i < 0 || i >= n) mgo_trap("index out of bounds");
    return (size_t)i;
}

typedef struct { size_t refs, bytes; unsigned char data[]; } mgo_text;
static inline mgo_text *mgo_text_new(const unsigned char *bytes, size_t n) {
    if (n > SIZE_MAX - sizeof(mgo_text)) mgo_trap("text too large");
    mgo_length(n);
    mgo_text *p = mgo_alloc(sizeof *p + n);
    p->refs = 1; p->bytes = n;
    if (n && bytes) memcpy(p->data, bytes, n);
    return p;
}
static inline mgo_text *mgo_retain_caption(mgo_text *p) {
    if (p->refs == SIZE_MAX) mgo_trap("reference count overflow");
    ++p->refs; return p;
}
static inline void mgo_release_caption(mgo_text *p) {
    if (--p->refs == 0) mgo_free(p);
}
static inline mgo_text *mgo_text_concat(mgo_text *a, mgo_text *b) {
    if (a->bytes > SIZE_MAX - b->bytes) mgo_trap("text too large");
    mgo_text *p = mgo_text_new(NULL, a->bytes + b->bytes);
    memcpy(p->data, a->data, a->bytes);
    memcpy(p->data + a->bytes, b->data, b->bytes);
    return p;
}
static inline int mgo_text_compare(mgo_text *a, mgo_text *b) {
    size_t n = a->bytes < b->bytes ? a->bytes : b->bytes;
    int r = memcmp(a->data, b->data, n);
    if (r) return r;
    return (a->bytes > b->bytes) - (a->bytes < b->bytes);
}
static inline int64_t mgo_text_len(mgo_text *p) {
    size_t n = 0;
    for (size_t i = 0; i < p->bytes; ++i)
        if ((p->data[i] & 0xc0) != 0x80) ++n;
    return mgo_length(n);
}
static inline mgo_text *mgo_text_get(mgo_text *p, int64_t i) {
    size_t index = mgo_index((size_t)mgo_text_len(p), i), start = 0;
    while (index) {
        ++start;
        if (start == p->bytes || (p->data[start] & 0xc0) != 0x80) --index;
    }
    size_t end = start + 1;
    while (end < p->bytes && (p->data[end] & 0xc0) == 0x80) ++end;
    return mgo_text_new(p->data + start, end - start);
}
static inline bool mgo_text_contains(mgo_text *p, mgo_text *q) {
    if (q->bytes > p->bytes) return false;
    for (size_t i = 0; i <= p->bytes - q->bytes; ++i)
        if (memcmp(p->data + i, q->data, q->bytes) == 0) return true;
    return false;
}
static inline void mgo_spill_caption(mgo_text *p) {
    fwrite(p->data, 1, p->bytes, stdout); putchar('\n');
}


static inline size_t mgo_slice_index(size_t len, int64_t i) {
    int64_t n = mgo_length(len);
    if (i < 0) i = i < -n ? 0 : i + n;
    return (size_t)(i > n ? n : i);
}
static inline size_t mgo_text_offset(mgo_text *p, size_t n) {
    size_t i = 0;
    while (i < p->bytes && n) {
        ++i;
        if (i == p->bytes || (p->data[i] & 0xc0) != 0x80) --n;
    }
    return i;
}
static inline mgo_text *mgo_text_slice(mgo_text *p, int64_t start, int64_t end) {
    size_t len = (size_t)mgo_text_len(p);
    size_t a = mgo_text_offset(p, mgo_slice_index(len, start));
    size_t b = mgo_text_offset(p, mgo_slice_index(len, end));
    return mgo_text_new(p->data + a, b > a ? b - a : 0);
}
static inline mgo_text *mgo_text_repeat(mgo_text *p, int64_t n) {
    if (n < 0) mgo_trap("repeat count must be nonnegative");
    if (!p->bytes || !n) return mgo_text_new(NULL, 0);
    if ((uint64_t)n > SIZE_MAX / p->bytes) mgo_trap("text too large");
    mgo_text *out = mgo_text_new(NULL, (size_t)n * p->bytes);
    for (size_t i = 0; i < out->bytes; i += p->bytes)
        memcpy(out->data + i, p->data, p->bytes);
    return out;
}
static inline mgo_text *mgo_text_reverse(mgo_text *p) {
    mgo_text *out = mgo_text_new(NULL, p->bytes);
    size_t end = p->bytes, offset = 0;
    while (end) {
        size_t start = end - 1;
        while (start && (p->data[start] & 0xc0) == 0x80) --start;
        memcpy(out->data + offset, p->data + start, end - start);
        offset += end - start;
        end = start;
    }
    return out;
}

typedef struct { size_t refs, len, capacity; int64_t *data; } mgo_list;
static inline mgo_list *mgo_list_new(void) {
    mgo_list *p = mgo_alloc(sizeof *p);
    *p = (mgo_list){1, 0, 0, NULL};
    return p;
}
static inline mgo_list *mgo_retain_list(mgo_list *p) {
    if (p->refs == SIZE_MAX) mgo_trap("reference count overflow");
    ++p->refs; return p;
}
static inline void mgo_release_list(mgo_list *p) {
    if (--p->refs == 0) { mgo_free(p->data); mgo_free(p); }
}
static inline int64_t mgo_list_push(mgo_list *p, int64_t v) {
    if (p->len == p->capacity) {
        if (p->capacity > SIZE_MAX / 2) mgo_trap("list capacity overflow");
        size_t cap = p->capacity ? p->capacity * 2 : 8;
        if (cap > SIZE_MAX / sizeof(int64_t) || cap > INT64_MAX)
            mgo_trap("list too large");
        int64_t *data = mgo_realloc(p->data, cap * sizeof(int64_t));
        if (!data) mgo_trap("allocation failed");
        p->data = data; p->capacity = cap;
    }
    p->data[p->len++] = v;
    return v;
}
static inline int64_t mgo_list_append(mgo_list *p, int64_t v) {
    mgo_list_push(p, v);
    return mgo_length(p->len);
}
static inline int64_t mgo_list_len(mgo_list *p) { return mgo_length(p->len); }
static inline int64_t mgo_list_get(mgo_list *p, int64_t i) { return p->data[mgo_index(p->len, i)]; }
static inline int64_t mgo_list_set(mgo_list *p, int64_t i, int64_t v) {
    p->data[mgo_index(p->len, i)] = v;
    return v;
}
static inline bool mgo_list_contains(mgo_list *p, int64_t v) {
    for (size_t i = 0; i < p->len; ++i) if (p->data[i] == v) return true;
    return false;
}
static inline int mgo_list_compare(mgo_list *a, mgo_list *b) {
    size_t n = a->len < b->len ? a->len : b->len;
    for (size_t i = 0; i < n; ++i)
        if (a->data[i] != b->data[i]) return a->data[i] > b->data[i] ? 1 : -1;
    return (a->len > b->len) - (a->len < b->len);
}
static inline int64_t mgo_list_sum(mgo_list *p) {
    int64_t sum = 0;
    for (size_t i = 0; i < p->len; ++i) sum = mgo_add(sum, p->data[i]);
    return sum;
}

static inline mgo_list *mgo_list_range(int64_t start, int64_t end, int64_t step) {
    if (!step) mgo_trap("range step cannot be zero");
    mgo_list *out = mgo_list_new();
    for (int64_t i = start; step > 0 ? i < end : i > end;) {
        mgo_list_push(out, i);
        int64_t next;
        if (__builtin_add_overflow(i, step, &next)) break;
        i = next;
    }
    return out;
}
static inline mgo_list *mgo_list_slice(mgo_list *p, int64_t start, int64_t end) {
    size_t a = mgo_slice_index(p->len, start), b = mgo_slice_index(p->len, end);
    mgo_list *out = mgo_list_new();
    for (size_t i = a; i < b; ++i) mgo_list_push(out, p->data[i]);
    return out;
}
static inline mgo_list *mgo_list_reverse(mgo_list *p) {
    mgo_list *out = mgo_list_new();
    for (size_t i = p->len; i > 0; --i) mgo_list_push(out, p->data[i - 1]);
    return out;
}
static int mgo_cmp_whole(const void *a, const void *b) {
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}
static int mgo_cmp_whole_desc(const void *a, const void *b) {
    return -mgo_cmp_whole(a, b);
}
static inline mgo_list *mgo_list_sort(mgo_list *p, bool desc) {
    mgo_list *out = mgo_list_slice(p, 0, INT64_MAX);
    if (out->len > 1) qsort(out->data, out->len, sizeof(int64_t),
                           desc ? mgo_cmp_whole_desc : mgo_cmp_whole);
    return out;
}
static inline void mgo_spill_list(mgo_list *p) {
    putchar('[');
    for (size_t i = 0; i < p->len; ++i) {
        if (i) fputs(", ", stdout);
        printf("%" PRId64, p->data[i]);
    }
    puts("]");
}
'''

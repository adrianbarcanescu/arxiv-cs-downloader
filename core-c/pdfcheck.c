#define PDFCHECK_BUILD
#include "pdfcheck.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>

#define CHUNK_SIZE 65536
#define TAIL_SIZE 1024

typedef struct {
    uint32_t state[8];
    uint64_t length;
    unsigned char block[64];
    size_t used;
} sha256_ctx;

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

static uint32_t rotr(uint32_t x, int n)
{
    return (x >> n) | (x << (32 - n));
}

static void sha256_transform(sha256_ctx *ctx, const unsigned char block[64])
{
    uint32_t w[64];
    for (int i = 0; i < 16; i++) {
        w[i] = ((uint32_t)block[4 * i] << 24) | ((uint32_t)block[4 * i + 1] << 16) |
               ((uint32_t)block[4 * i + 2] << 8) | (uint32_t)block[4 * i + 3];
    }
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }

    uint32_t a = ctx->state[0], b = ctx->state[1], c = ctx->state[2], d = ctx->state[3];
    uint32_t e = ctx->state[4], f = ctx->state[5], g = ctx->state[6], h = ctx->state[7];

    for (int i = 0; i < 64; i++) {
        uint32_t s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t t1 = h + s1 + ch + K[i] + w[i];
        uint32_t s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = s0 + maj;
        h = g;
        g = f;
        f = e;
        e = d + t1;
        d = c;
        c = b;
        b = a;
        a = t1 + t2;
    }

    ctx->state[0] += a;
    ctx->state[1] += b;
    ctx->state[2] += c;
    ctx->state[3] += d;
    ctx->state[4] += e;
    ctx->state[5] += f;
    ctx->state[6] += g;
    ctx->state[7] += h;
}

static void sha256_init(sha256_ctx *ctx)
{
    static const uint32_t initial[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    memcpy(ctx->state, initial, sizeof initial);
    ctx->length = 0;
    ctx->used = 0;
}

static void sha256_update(sha256_ctx *ctx, const unsigned char *data, size_t length)
{
    ctx->length += length;
    while (length > 0) {
        size_t take = 64 - ctx->used;
        if (take > length) {
            take = length;
        }
        memcpy(ctx->block + ctx->used, data, take);
        ctx->used += take;
        data += take;
        length -= take;
        if (ctx->used == 64) {
            sha256_transform(ctx, ctx->block);
            ctx->used = 0;
        }
    }
}

static void sha256_final(sha256_ctx *ctx, unsigned char digest[32])
{
    uint64_t bits = ctx->length * 8;
    unsigned char pad = 0x80;
    unsigned char zero = 0x00;
    unsigned char encoded[8];

    sha256_update(ctx, &pad, 1);
    while (ctx->used != 56) {
        sha256_update(ctx, &zero, 1);
    }
    for (int i = 0; i < 8; i++) {
        encoded[i] = (unsigned char)(bits >> (56 - 8 * i));
    }
    sha256_update(ctx, encoded, 8);

    for (int i = 0; i < 8; i++) {
        digest[4 * i] = (unsigned char)(ctx->state[i] >> 24);
        digest[4 * i + 1] = (unsigned char)(ctx->state[i] >> 16);
        digest[4 * i + 2] = (unsigned char)(ctx->state[i] >> 8);
        digest[4 * i + 3] = (unsigned char)ctx->state[i];
    }
}

void pdfcheck_sha256(const unsigned char *data, size_t length, unsigned char digest[32])
{
    sha256_ctx ctx;
    sha256_init(&ctx);
    sha256_update(&ctx, data, length);
    sha256_final(&ctx, digest);
}

static int tail_has_eof(const unsigned char *tail, size_t length)
{
    static const char marker[] = "%%EOF";
    const size_t marker_length = sizeof marker - 1;
    if (length < marker_length) {
        return 0;
    }
    for (size_t i = 0; i + marker_length <= length; i++) {
        if (memcmp(tail + i, marker, marker_length) == 0) {
            return 1;
        }
    }
    return 0;
}

int pdfcheck_verify(const wchar_t *path, unsigned char digest[32], long long *size)
{
    unsigned char tail[TAIL_SIZE];
    size_t tail_length = 0;
    long long total = 0;
    int header_ok = 0;
    sha256_ctx ctx;

    FILE *file = _wfopen(path, L"rb");
    if (file == NULL) {
        return PDFCHECK_ERR_OPEN;
    }
    unsigned char *chunk = malloc(CHUNK_SIZE);
    if (chunk == NULL) {
        fclose(file);
        return PDFCHECK_ERR_READ;
    }

    sha256_init(&ctx);
    for (;;) {
        size_t count = fread(chunk, 1, CHUNK_SIZE, file);
        if (count > 0) {
            if (total == 0) {
                header_ok = count >= 5 && memcmp(chunk, "%PDF-", 5) == 0;
            }
            sha256_update(&ctx, chunk, count);
            total += (long long)count;

            if (count >= TAIL_SIZE) {
                memcpy(tail, chunk + count - TAIL_SIZE, TAIL_SIZE);
                tail_length = TAIL_SIZE;
            } else {
                size_t keep = TAIL_SIZE - count;
                if (keep > tail_length) {
                    keep = tail_length;
                }
                memmove(tail, tail + tail_length - keep, keep);
                memcpy(tail + keep, chunk, count);
                tail_length = keep + count;
            }
        }
        if (count < CHUNK_SIZE) {
            break;
        }
    }

    int read_error = ferror(file);
    fclose(file);
    free(chunk);
    if (read_error) {
        return PDFCHECK_ERR_READ;
    }

    sha256_final(&ctx, digest);
    *size = total;

    if (!header_ok) {
        return PDFCHECK_ERR_HEADER;
    }
    if (!tail_has_eof(tail, tail_length)) {
        return PDFCHECK_ERR_EOF;
    }
    return PDFCHECK_OK;
}

int pdfcheck_rename(const wchar_t *source, const wchar_t *target, unsigned long *win_error)
{
    *win_error = 0;
    if (MoveFileExW(source, target, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        return PDFCHECK_OK;
    }
    *win_error = GetLastError();
    return PDFCHECK_ERR_RENAME;
}

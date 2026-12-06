#include <stdio.h>
#include <string.h>
#include <wchar.h>

#include "pdfcheck.h"

static int failures = 0;

static void expect(int condition, const char *name)
{
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", name);
        failures++;
    }
}

static void to_hex(const unsigned char digest[32], char out[65])
{
    static const char digits[] = "0123456789abcdef";
    for (int i = 0; i < 32; i++) {
        out[2 * i] = digits[digest[i] >> 4];
        out[2 * i + 1] = digits[digest[i] & 0x0f];
    }
    out[64] = '\0';
}

static void check_vector(const char *message, const char *expected)
{
    unsigned char digest[32];
    char hex[65];
    pdfcheck_sha256((const unsigned char *)message, strlen(message), digest);
    to_hex(digest, hex);
    expect(strcmp(hex, expected) == 0, message);
}

static void write_file(const wchar_t *path, const char *content)
{
    FILE *file = _wfopen(path, L"wb");
    if (file == NULL) {
        expect(0, "write_file");
        return;
    }
    fwrite(content, 1, strlen(content), file);
    fclose(file);
}

int main(void)
{
    check_vector("", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    check_vector("abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    check_vector("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq",
                 "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");

    unsigned char digest[32];
    long long size = 0;

    write_file(L"c_test_ok.part", "%PDF-1.5\nbody\n%%EOF\n");
    expect(pdfcheck_verify(L"c_test_ok.part", digest, &size) == PDFCHECK_OK, "verify ok");
    expect(size == 20, "size");

    write_file(L"c_test_bad.part", "<html></html>");
    expect(pdfcheck_verify(L"c_test_bad.part", digest, &size) == PDFCHECK_ERR_HEADER, "header");

    write_file(L"c_test_trunc.part", "%PDF-1.5\nbody");
    expect(pdfcheck_verify(L"c_test_trunc.part", digest, &size) == PDFCHECK_ERR_EOF, "eof");

    expect(pdfcheck_verify(L"c_test_absent.part", digest, &size) == PDFCHECK_ERR_OPEN, "open");

    unsigned long win_error = 0;
    expect(pdfcheck_rename(L"c_test_ok.part", L"c_test_ok.pdf", &win_error) == PDFCHECK_OK, "rename");
    expect(pdfcheck_rename(L"c_test_absent.part", L"c_test_x.pdf", &win_error) == PDFCHECK_ERR_RENAME,
           "rename missing");
    expect(win_error == 2, "win error file not found");
    expect(pdfcheck_verify(L"c_test_ok.pdf", digest, &size) == PDFCHECK_OK, "renamed ok");

    _wremove(L"c_test_ok.pdf");
    _wremove(L"c_test_bad.part");
    _wremove(L"c_test_trunc.part");

    if (failures == 0) {
        printf("OK\n");
    }
    return failures == 0 ? 0 : 1;
}

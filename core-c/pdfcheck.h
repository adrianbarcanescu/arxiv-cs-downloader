#ifndef PDFCHECK_H
#define PDFCHECK_H

#include <stddef.h>
#include <wchar.h>

#ifdef PDFCHECK_BUILD
#define PDFCHECK_API __declspec(dllexport)
#else
#define PDFCHECK_API
#endif

enum pdfcheck_status {
    PDFCHECK_OK = 0,
    PDFCHECK_ERR_OPEN = 1,
    PDFCHECK_ERR_READ = 2,
    PDFCHECK_ERR_HEADER = 3,
    PDFCHECK_ERR_EOF = 4,
    PDFCHECK_ERR_RENAME = 5
};

PDFCHECK_API void pdfcheck_sha256(const unsigned char *data, size_t length, unsigned char digest[32]);
PDFCHECK_API int pdfcheck_verify(const wchar_t *path, unsigned char digest[32], long long *size);
PDFCHECK_API int pdfcheck_rename(const wchar_t *source, const wchar_t *target,
                                 unsigned long *win_error);

#endif

/* C interface to the OCR engine (used by the ocrfs resource manager). */
#ifndef TQNX_OCR_C_H
#define TQNX_OCR_C_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct ocr_engine ocr_engine;

/* Returns NULL on failure, with a message in err. */
ocr_engine *ocr_create(const char *datapath, const char *lang, int psm, char *err,
                       size_t errlen);

/* Recognize an encoded image (PNG). *out is malloc()ed, NUL-terminated text
 * (or one JSON line if as_json); the caller frees it. Returns 0 on success. */
int ocr_run(ocr_engine *e, const unsigned char *data, size_t len, int as_json, char **out,
            size_t *outlen, double *ms);

/* Restrict recognition to a region of every image: x, y, w, h as fractions of
 * the image size (NULL = whole image). */
void ocr_set_roi(ocr_engine *e, const float roi[4]);

void ocr_destroy(ocr_engine *e);
const char *ocr_version(void);

#ifdef __cplusplus
}
#endif

#endif

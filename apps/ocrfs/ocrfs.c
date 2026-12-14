/*
 * ocrfs: Tesseract OCR as a QNX resource manager.
 *
 * ocrfs adopts two paths in the QNX pathname space:
 *
 *   /dev/ocr        write a PNG image, read back the recognized text
 *   /dev/ocr.json   same, but read back JSON with words, boxes and confidences
 *
 * Any process can use OCR with plain POSIX file I/O, in any language, with no
 * library linked in. From the shell:
 *
 *   cp label.png /dev/ocr && cat /dev/ocr          # last result
 *
 * or on one file descriptor, so concurrent clients never see each other's
 * results:
 *
 *   exec 3<>/dev/ocr; cat label.png >&3; cat <&3; exec 3<&-
 *
 * Each open() gets its own OCB (open control block) holding that client's
 * image and result. Every open(), write(), read() and close() is a QNX message
 * to ocrfs, and the receiving thread runs at the priority of the client that
 * sent it (QNX message-passing priority inheritance): a high-priority client's
 * OCR request is served at high priority, a background client's at its own.
 *
 * Usage (as root, from the bundle directory):
 *   bin/ocrfs [-d tessdata_dir] [-l lang] [-m psm] [-r x,y,w,h] [-p /dev/ocr] [-v] &
 *
 * -r limits OCR to a region of each image, as fractions of its size; for the
 * demo's carton labels: -r 0.03,0.40,0.68,0.45 (the printed lot/expiry/serial).
 */

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

struct ocr_ocb;
struct ocr_attr;
#define IOFUNC_OCB_T struct ocr_ocb
#define IOFUNC_ATTR_T struct ocr_attr
#define RESMGR_OCB_T struct ocr_ocb
#include <sys/dispatch.h>
#include <sys/iofunc.h>

#include "../common/ocr_c.h"

#define MAX_IMAGE_BYTES (32u * 1024u * 1024u)

/* Per-path attributes: the standard iofunc attribute plus our own state. */
struct ocr_attr {
    iofunc_attr_t attr; /* must be first */
    int as_json;
    char *last; /* most recent result on this path */
    size_t last_len;
};

/* Per-open state: the standard OCB plus this client's image and result. */
struct ocr_ocb {
    iofunc_ocb_t hdr; /* must be first */
    unsigned char *img;
    size_t img_len, img_cap;
    int processed;
    char *res;
    size_t res_len, rpos;
};

static ocr_engine *engine;
static int verbose;
static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t io_funcs;
static struct ocr_attr text_attr, json_attr;

/* OCB allocation hooks, so the iofunc layer allocates our extended OCB. */
static IOFUNC_OCB_T *ocb_calloc(resmgr_context_t *ctp, IOFUNC_ATTR_T *attr)
{
    (void)ctp;
    (void)attr;
    return calloc(1, sizeof(struct ocr_ocb));
}

static void ocb_free(IOFUNC_OCB_T *ocb)
{
    free(ocb->img);
    free(ocb->res);
    free(ocb);
}

static iofunc_funcs_t ocb_funcs;
static iofunc_mount_t mountpoint;

/* Run OCR on the image this client wrote. */
static void process(struct ocr_ocb *ocb)
{
    struct ocr_attr *a = (struct ocr_attr *)ocb->hdr.attr;
    char *out = NULL;
    size_t out_len = 0;
    double ms = 0;
    int rc = ocr_run(engine, ocb->img, ocb->img_len, a->as_json, &out, &out_len, &ms);
    if (!out) {
        out = strdup("error: out of memory\n");
        out_len = out ? strlen(out) : 0;
    }
    free(ocb->res);
    ocb->res = out;
    ocb->res_len = out_len;
    ocb->rpos = 0;
    ocb->processed = 1;

    /* Keep a copy as the path's "last result" for readers that wrote nothing. */
    char *copy = malloc(out_len + 1);
    if (copy) {
        memcpy(copy, out, out_len + 1);
        free(a->last);
        a->last = copy;
        a->last_len = out_len;
        a->attr.nbytes = out_len;
    }
    a->attr.flags |= IOFUNC_ATTR_MTIME | IOFUNC_ATTR_CTIME;
    if (verbose) {
        printf("ocrfs: %zu-byte image -> %zu bytes of %s in %.1f ms%s\n", ocb->img_len, out_len,
               a->as_json ? "JSON" : "text", ms, rc == 0 ? "" : " (error)");
        fflush(stdout);
    }
}

static int io_write(resmgr_context_t *ctp, io_write_t *msg, RESMGR_OCB_T *ocb)
{
    int status = iofunc_write_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return ENOSYS;
    }
    size_t nbytes = _IO_WRITE_GET_NBYTES(msg);
    if (ocb->processed) { /* a new image after a read: start over */
        ocb->img_len = 0;
        ocb->processed = 0;
    }
    if (ocb->img_len + nbytes > MAX_IMAGE_BYTES) {
        return EFBIG;
    }
    if (ocb->img_len + nbytes > ocb->img_cap) {
        size_t cap = ocb->img_cap ? ocb->img_cap : 65536;
        while (cap < ocb->img_len + nbytes) {
            cap *= 2;
        }
        unsigned char *p = realloc(ocb->img, cap);
        if (!p) {
            return ENOMEM;
        }
        ocb->img = p;
        ocb->img_cap = cap;
    }
    if (nbytes > 0) {
        /* The data follows the io_write header in the client's message. */
        if (resmgr_msgget(ctp, ocb->img + ocb->img_len, nbytes, sizeof(msg->i)) == -1) {
            return errno;
        }
        ocb->img_len += nbytes;
        ((struct ocr_attr *)ocb->hdr.attr)->attr.flags |= IOFUNC_ATTR_MTIME | IOFUNC_ATTR_CTIME;
    }
    _IO_SET_WRITE_NBYTES(ctp, nbytes);
    return _RESMGR_NPARTS(0);
}

static int io_read(resmgr_context_t *ctp, io_read_t *msg, RESMGR_OCB_T *ocb)
{
    int status = iofunc_read_verify(ctp, msg, &ocb->hdr, NULL);
    if (status != EOK) {
        return status;
    }
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE) {
        return ENOSYS;
    }
    if (ocb->img_len > 0 && !ocb->processed) {
        process(ocb); /* this client wrote an image: recognize it now */
    } else if (!ocb->res) {
        /* Nothing written on this descriptor: return the path's last result. */
        struct ocr_attr *a = (struct ocr_attr *)ocb->hdr.attr;
        const char *src = a->last ? a->last : "";
        ocb->res = strdup(src);
        ocb->res_len = ocb->res ? strlen(ocb->res) : 0;
        ocb->rpos = 0;
    }
    size_t left = ocb->res_len > ocb->rpos ? ocb->res_len - ocb->rpos : 0;
    size_t nbytes = _IO_READ_GET_NBYTES(msg);
    if (nbytes > left) {
        nbytes = left;
    }
    ((struct ocr_attr *)ocb->hdr.attr)->attr.flags |= IOFUNC_ATTR_ATIME;
    if (nbytes == 0) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    SETIOV(ctp->iov, ocb->res + ocb->rpos, nbytes);
    _IO_SET_READ_NBYTES(ctp, nbytes);
    ocb->rpos += nbytes;
    return _RESMGR_NPARTS(1);
}

static int io_close_ocb(resmgr_context_t *ctp, void *reserved, RESMGR_OCB_T *ocb)
{
    /* "cp label.png /dev/ocr": the image was written but never read on this
     * descriptor. Recognize it now so a later "cat /dev/ocr" gets the text. */
    if (ocb->img_len > 0 && !ocb->processed) {
        process(ocb);
    }
    return iofunc_close_ocb_default(ctp, reserved, &ocb->hdr);
}

static int attach(dispatch_t *dpp, resmgr_attr_t *rattr, const char *path, struct ocr_attr *a,
                  int as_json)
{
    iofunc_attr_init(&a->attr, S_IFCHR | 0666, NULL, NULL);
    a->attr.mount = &mountpoint;
    a->as_json = as_json;
    if (resmgr_attach(dpp, rattr, path, _FTYPE_ANY, 0, &connect_funcs, &io_funcs, a) == -1) {
        fprintf(stderr, "ocrfs: resmgr_attach(%s): %s%s\n", path, strerror(errno),
                errno == EPERM ? " (run as root)" : "");
        return -1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    const char *tessdata = "share/tessdata";
    const char *lang = "eng";
    const char *path = "/dev/ocr";
    int psm = 6;
    float roi[4];
    int has_roi = 0;
    int opt;
    while ((opt = getopt(argc, argv, "d:l:m:r:p:vh")) != -1) {
        switch (opt) {
        case 'd': tessdata = optarg; break;
        case 'l': lang = optarg; break;
        case 'm': psm = atoi(optarg); break;
        case 'r':
            if (sscanf(optarg, "%f,%f,%f,%f", &roi[0], &roi[1], &roi[2], &roi[3]) != 4) {
                fprintf(stderr, "ocrfs: -r wants x,y,w,h (fractions of the image)\n");
                return 2;
            }
            has_roi = 1;
            break;
        case 'p': path = optarg; break;
        case 'v': verbose = 1; break;
        default:
            fprintf(stderr, "usage: ocrfs [-d tessdata_dir] [-l lang] [-m psm] [-r x,y,w,h] [-p path] [-v]\n");
            return opt == 'h' ? 0 : 2;
        }
    }

    char err[256] = "";
    engine = ocr_create(tessdata, lang, psm, err, sizeof err);
    if (!engine) {
        fprintf(stderr, "ocrfs: %s\n", err);
        return 1;
    }
    if (has_roi)
        ocr_set_roi(engine, roi);

    dispatch_t *dpp = dispatch_create();
    if (!dpp) {
        perror("ocrfs: dispatch_create");
        return 1;
    }
    resmgr_attr_t rattr;
    memset(&rattr, 0, sizeof rattr);
    rattr.nparts_max = 1;
    rattr.msg_max_size = 4096;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs, _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.read = io_read;
    io_funcs.write = io_write;
    io_funcs.close_ocb = io_close_ocb;

    memset(&ocb_funcs, 0, sizeof ocb_funcs);
    ocb_funcs.nfuncs = _IOFUNC_NFUNCS;
    ocb_funcs.ocb_calloc = ocb_calloc;
    ocb_funcs.ocb_free = ocb_free;
    memset(&mountpoint, 0, sizeof mountpoint);
    mountpoint.funcs = &ocb_funcs;

    char json_path[256];
    snprintf(json_path, sizeof json_path, "%s.json", path);
    if (attach(dpp, &rattr, path, &text_attr, 0) == -1 ||
        attach(dpp, &rattr, json_path, &json_attr, 1) == -1) {
        return 1;
    }
    printf("ocrfs: Tesseract %s serving %s and %s\n", ocr_version(), path, json_path);
    fflush(stdout);

    dispatch_context_t *ctp = dispatch_context_alloc(dpp);
    for (;;) {
        ctp = dispatch_block(ctp);
        if (!ctp) {
            perror("ocrfs: dispatch_block");
            return 1;
        }
        dispatch_handler(ctp);
    }
}

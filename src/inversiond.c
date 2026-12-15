// Read-only QNX resource manager for the last completed run.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>

#define DEVICE "/dev/inversion"

static const char *report_path;

struct snapshot {
    iofunc_ocb_t base;
    int fd;
    int error;
};

// The runner publishes by rename. Keeping this descriptor open pins one
// version for every read, even if the pathname changes between requests.
static iofunc_ocb_t *snapshot_open(resmgr_context_t *ctp, iofunc_attr_t *attr)
{
    (void)ctp;
    (void)attr;
    struct snapshot *s = calloc(1, sizeof(*s));
    if (!s)
        return NULL;

    struct stat st;
    s->fd = open(report_path, O_RDONLY | O_NONBLOCK | O_NOFOLLOW);
    if (s->fd < 0 || fstat(s->fd, &st) < 0)
        s->error = errno;
    else if (!S_ISREG(st.st_mode))
        s->error = EINVAL;
    return &s->base;
}

static void snapshot_close(iofunc_ocb_t *ocb)
{
    struct snapshot *s = (struct snapshot *)ocb;
    if (s->fd >= 0)
        close(s->fd);
    free(s);
}

static int device_open(resmgr_context_t *ctp, io_open_t *msg,
                       iofunc_attr_t *attr, void *extra)
{
    if (msg->connect.ioflag & (_IO_FLAG_WR | O_TRUNC))
        return EROFS;
    return iofunc_open_default(ctp, msg, attr, extra);
}

static int device_read(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb)
{
    // Single dispatch thread. The reply must outlive this callback.
    static char buffer[8192];
    struct snapshot *s = (struct snapshot *)ocb;
    int status = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (status != EOK)
        return status;
    if ((msg->i.xtype & _IO_XTYPE_MASK) != _IO_XTYPE_NONE)
        return ENOSYS;
    if (s->error)
        return s->error;

    size_t count = msg->i.nbytes;
    if (msg->i64.nbytes_hi || count > sizeof(buffer))
        count = sizeof(buffer);
    ssize_t n;
    do {
        n = read(s->fd, buffer, count);
    } while (n < 0 && errno == EINTR);
    if (n < 0)
        return errno;

    _IO_SET_READ_NBYTES(ctp, n);
    if (!n)
        return EOK;
    ocb->offset += n;
    return _RESMGR_PTR(ctp, buffer, n);
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: inversiond <path-to-latest-report>\n");
        return EXIT_FAILURE;
    }
    report_path = argv[1];

    dispatch_t *dispatch = dispatch_create();
    if (!dispatch) {
        perror("dispatch_create");
        return EXIT_FAILURE;
    }

    resmgr_connect_funcs_t connect;
    resmgr_io_funcs_t io;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    connect.open = device_open;
    io.read = device_read;

    iofunc_funcs_t funcs = {
        .nfuncs = _IOFUNC_NFUNCS,
        .ocb_calloc = snapshot_open,
        .ocb_free = snapshot_close
    };
    iofunc_mount_t mount = { .funcs = &funcs };
    iofunc_attr_t attr;
    iofunc_attr_init(&attr, S_IFCHR | 0444, NULL, NULL);
    attr.mount = &mount;

    if (resmgr_attach(dispatch, NULL, DEVICE, _FTYPE_ANY, 0,
                      &connect, &io, &attr) < 0) {
        perror("resmgr_attach " DEVICE);
        return EXIT_FAILURE;
    }
    dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
    if (!ctx) {
        perror("dispatch_context_alloc");
        return EXIT_FAILURE;
    }
    for (;;) {
        dispatch_context_t *next = dispatch_block(ctx);
        if (!next) {
            if (errno == EINTR)
                continue;
            perror("dispatch_block");
            return EXIT_FAILURE;
        }
        ctx = next;
        if (dispatch_handler(ctx) < 0)
            perror("dispatch_handler");
    }
}

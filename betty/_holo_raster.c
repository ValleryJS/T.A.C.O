/* Small dependency-free CPU depth rasterizer for SENTINEL's bundled meshes.
 * Receives projected triangles, never accesses game memory or graphics APIs.
 * Keep calls bounded and release the GIL during rasterization.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <math.h>
#include <string.h>

#define MAX_TRIANGLES 24000
#define MAX_DIMENSION 768

static int clamp_int(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static float min3(float a, float b, float c) { return fminf(a, fminf(b, c)); }
static float max3(float a, float b, float c) { return fmaxf(a, fmaxf(b, c)); }

static PyObject *rasterize(PyObject *self, PyObject *args) {
    PyObject *xo, *yo, *zo, *so, *result = NULL;
    Py_buffer x = {0}, y = {0}, z = {0}, s = {0};
    int w, h;
    if (!PyArg_ParseTuple(args, "OOOOii", &xo, &yo, &zo, &so, &w, &h)) return NULL;
    if (w < 1 || h < 1 || w > MAX_DIMENSION || h > MAX_DIMENSION) {
        PyErr_SetString(PyExc_ValueError, "Invalid hologram raster size");
        return NULL;
    }
    if (PyObject_GetBuffer(xo, &x, PyBUF_CONTIG_RO | PyBUF_FORMAT) < 0 ||
        PyObject_GetBuffer(yo, &y, PyBUF_CONTIG_RO | PyBUF_FORMAT) < 0 ||
        PyObject_GetBuffer(zo, &z, PyBUF_CONTIG_RO | PyBUF_FORMAT) < 0 ||
        PyObject_GetBuffer(so, &s, PyBUF_CONTIG_RO | PyBUF_FORMAT) < 0) goto cleanup;
    if (x.itemsize != 4 || y.itemsize != 4 || z.itemsize != 4 || s.itemsize != 4 ||
        strcmp(x.format, "f") || strcmp(y.format, "f") || strcmp(z.format, "f") ||
        (strcmp(s.format, "i") && strcmp(s.format, "l")) ||
        x.len != y.len || x.len != z.len || x.len % 12 || x.len / 12 > MAX_TRIANGLES ||
        x.len / 3 != s.len) {
        PyErr_SetString(PyExc_ValueError, "Invalid projected hologram arrays");
        goto cleanup;
    }
    result = PyBytes_FromStringAndSize(NULL, (Py_ssize_t)w * h * 4);
    if (!result) goto cleanup;
    int32_t *buffer = (int32_t *)PyBytes_AS_STRING(result);
    memset(buffer, 0, (size_t)w * h * 4);
    const float *tx = (const float *)x.buf, *ty = (const float *)y.buf, *tz = (const float *)z.buf;
    const int32_t *shade = (const int32_t *)s.buf;
    Py_ssize_t n = x.len / 12;
    Py_BEGIN_ALLOW_THREADS
    for (Py_ssize_t i = 0; i < n; ++i) {
        const float *a = tx + 3*i, *b = ty + 3*i, *c = tz + 3*i;
        /* The normal caller supplies finite, bounded orthographic coordinates.
         * Guard conversions even if called directly with malformed buffers. */
        if (!isfinite(a[0]) || !isfinite(a[1]) || !isfinite(a[2]) ||
            !isfinite(b[0]) || !isfinite(b[1]) || !isfinite(b[2]) ||
            !isfinite(c[0]) || !isfinite(c[1]) || !isfinite(c[2]) ||
            fabsf(c[0])>10.f || fabsf(c[1])>10.f || fabsf(c[2])>10.f) continue;
        float lx = min3(a[0], a[1], a[2]), hx = max3(a[0], a[1], a[2]);
        float ly = min3(b[0], b[1], b[2]), hy = max3(b[0], b[1], b[2]);
        if (hx < 0 || hy < 0 || lx > w || ly > h ||
            lx < -10000 || ly < -10000 || hx > 10000 || hy > 10000) continue;
        int xmin = clamp_int((int)floorf(lx), 0, w-1), xmax = clamp_int((int)ceilf(hx), 0, w-1);
        int ymin = clamp_int((int)floorf(ly), 0, h-1), ymax = clamp_int((int)ceilf(hy), 0, h-1);
        float dx1 = a[1]-a[0], dx2 = a[2]-a[0], dy1 = b[1]-b[0], dy2 = b[2]-b[0];
        float det = dx1*dy2-dx2*dy1;
        if (fabsf(det) < 1e-8f || !isfinite(det)) continue;
        float inv = 1.f / det, dz1 = c[1]-c[0], dz2 = c[2]-c[0];
        uint32_t color = (uint32_t)clamp_int(shade[i], 0, 255);
        for (int iy = ymin; iy <= ymax; ++iy) {
            float by = (float)iy+.5f-b[0];
            int32_t *row = buffer+(size_t)iy*w;
            for (int ix = xmin; ix <= xmax; ++ix) {
                float ax = (float)ix+.5f-a[0];
                float u = (ax*dy2-by*dx2)*inv, v = (by*dx1-ax*dy1)*inv;
                if (u < -1e-5f || v < -1e-5f || u+v > 1.00001f) continue;
                float depth = (c[0]+u*dz1+v*dz2+2.f)*15000.f;
                uint32_t d = (uint32_t)(depth < 1.f ? 1.f : (depth > 65535.f ? 65535.f : depth));
                int32_t rank = (int32_t)((d << 8) | color);
                if (rank > row[ix]) row[ix] = rank;
            }
        }
    }
    Py_END_ALLOW_THREADS
cleanup:
    if (x.obj) PyBuffer_Release(&x);
    if (y.obj) PyBuffer_Release(&y);
    if (z.obj) PyBuffer_Release(&z);
    if (s.obj) PyBuffer_Release(&s);
    return result;
}

static PyMethodDef methods[] = {
    {"rasterize", rasterize, METH_VARARGS, "Return a packed per-pixel depth and shade buffer."},
    {NULL, NULL, 0, NULL}
};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_holo_raster", NULL, -1, methods};
PyMODINIT_FUNC PyInit__holo_raster(void) { return PyModule_Create(&module); }

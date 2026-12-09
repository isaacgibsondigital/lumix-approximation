"""16-bit linear RGB RAW decoding. rawpy preferred; Linux LibRaw C API fallback."""
from pathlib import Path
import ctypes as C
import ctypes.util
import numpy as np


def decode_raw(path):
    try:
        import rawpy
    except ImportError:
        return _decode_libraw(path)
    with Path(path).open("rb") as stream, rawpy.imread(stream) as raw:
        return raw.postprocess(use_camera_wb=True, use_auto_wb=False,
            no_auto_bright=True, output_color=rawpy.ColorSpace.sRGB,
            output_bps=16, gamma=(1, 1), highlight_mode=rawpy.HighlightMode.Clip,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD)


class _Image(C.Structure):
    _fields_ = [('type',C.c_int),('height',C.c_ushort),('width',C.c_ushort),
                ('colors',C.c_ushort),('bits',C.c_ushort),('data_size',C.c_uint),
                ('data',C.c_ubyte*1)]


def _decode_libraw(path):
    name=ctypes.util.find_library('raw') or ctypes.util.find_library('raw_r')
    if not name:
        import glob
        name=next(iter(glob.glob('/usr/lib/*/libraw.so.*')),None)
    if not name:
        raise RuntimeError('RAW decoder unavailable. Install rawpy (see README).')
    lib=C.CDLL(name)
    def fn(name, restype, *args):
        f=getattr(lib,'libraw_'+name); f.restype=restype; f.argtypes=args; return f
    p=C.c_void_p; i=C.c_int; f=C.c_float
    init=fn('init',p,C.c_uint); close=fn('close',None,p)
    ctx=init(0)
    if not ctx: raise RuntimeError('LibRaw initialization failed')
    def check(code):
        if code: raise RuntimeError(f'LibRaw error {code}: {path}')
    try:
        check(fn('open_file',i,p,C.c_char_p)(ctx,str(Path(path)).encode()))
        check(fn('unpack',i,p)(ctx))
        cam=fn('get_cam_mul',f,p,i); mul=fn('set_user_mul',None,p,i,f)
        for k in range(4): mul(ctx,k,cam(ctx,k))
        for key,val in [('output_bps',16),('output_color',1),('no_auto_bright',1),('highlight',0),('demosaic',3)]:
            fn('set_'+key,None,p,i)(ctx,val)
        gamma=fn('set_gamma',None,p,i,f); gamma(ctx,0,1.); gamma(ctx,1,1.)
        check(fn('dcraw_process',i,p)(ctx))
        err=i(); make=fn('dcraw_make_mem_image',C.POINTER(_Image),p,C.POINTER(i)); img=make(ctx,C.byref(err))
        if not img: check(err.value); raise RuntimeError('LibRaw produced no image')
        try:
            h=img.contents
            if h.bits!=16 or h.colors!=3: raise RuntimeError('Unexpected RAW image format')
            b=C.string_at(C.addressof(h)+_Image.data.offset,h.data_size)
            return np.frombuffer(b,dtype=np.uint16).reshape(h.height,h.width,3).copy()
        finally: fn('dcraw_clear_mem',None,C.POINTER(_Image))(img)
    finally: close(ctx)

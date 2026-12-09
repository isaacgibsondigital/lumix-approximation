"""RAW to jpeg: modular, offline Lumix-style rendering engine."""
from pathlib import Path
import json
import numpy as np
import cv2
from PIL import Image, ImageCms, ImageOps
from raw_decode import decode_raw
from calibrate import L, srgb, resize, gain

LEVELS={'I':1.0,'II':1.5,'III':2.0}
PROFILE=Path(__file__).with_name('lumix_profile.json')

def linear(a):
    return np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4).astype(np.float32)

def load_profile(path=PROFILE):
    with open(path,encoding='utf-8') as f: return json.load(f)

def decode(path):
    path=Path(path)
    if path.suffix.lower()=='.cr2':return decode_raw(path)
    with Image.open(path) as im:
        im=ImageOps.exif_transpose(im).convert('RGB')
        if im.info.get('icc_profile'):
            import io
            im=ImageCms.profileToProfile(im,ImageCms.ImageCmsProfile(io.BytesIO(im.info['icc_profile'])),ImageCms.createProfile('sRGB'),outputMode='RGB')
        return np.uint16(np.rint(linear(np.asarray(im,dtype=np.float32)/255)*65535))

def render_array(raw,level='I',profile=None):
    """Return uint8 sRGB RGB; input must be uint16 linear sRGB RGB."""
    if raw.dtype!=np.uint16 or raw.ndim!=3 or raw.shape[2]!=3:raise ValueError('Expected uint16 linear RGB array')
    p=load_profile() if profile is None else profile; s=LEVELS[level]; h,w=raw.shape[:2]
    exposure=gain(resize(raw).astype(np.float32)/65535)
    mat=np.asarray(p['chroma_matrix'],np.float32); mat=np.eye(3,dtype=np.float32)+s*(mat-np.eye(3,dtype=np.float32))
    x=np.asarray(p['tone_x'],np.float32); y=np.asarray(p['tone_y'],np.float32)
    # Additional visual style, explicitly separate from fitted tone/chroma coefficients.
    y=y+np.asarray(p.get('style_tone_delta',[0]*len(x)),np.float32)
    y=np.maximum.accumulate(np.clip(x+min(s,1.6)*(y-x),0,1))
    saturation=1+min(s,1.65)*float(p.get('style_saturation_delta',0))
    # Compute low-resolution diffusion from the same exposure-normalized scene.
    small=np.clip(resize(raw,900).astype(np.float32)*(exposure/65535),0,1); small_y=small@L
    threshold=float(p['bloom_threshold']); mask=np.clip((small_y-threshold)/(1-threshold),0,1)**1.5
    # Achromatic and colored light components mixed to avoid exaggerated color fringes.
    light=(.7*small+.3*small_y[...,None])*mask[...,None]
    radius=max(1,min(small.shape[:2])*float(p['bloom_radius_fraction']))
    glow=cv2.GaussianBlur(light,(0,0),radius)+.35*cv2.GaussianBlur(light,(0,0),radius*3)
    # Softness is restricted to bright neighborhoods, not global haze.
    vicinity=cv2.GaussianBlur(mask,(0,0),max(1,radius*1.5))
    # Process at native resolution in strips to constrain memory.
    result=np.empty(raw.shape,np.uint8); scale_y=small.shape[0]/h; scale_x=small.shape[1]/w
    cols=((np.arange(w,dtype=np.float32)+.5)*scale_x-.5)
    for start in range(0,h,256):
        stop=min(start+256,h); rows=(np.arange(start,stop,dtype=np.float32)+.5)*scale_y-.5
        mx,my=np.meshgrid(cols,rows)
        g=cv2.remap(glow,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        v=cv2.remap(vicinity,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        a=np.clip(raw[start:stop].astype(np.float32)*(exposure/65535),0,1)
        rgb=srgb(a).astype(np.float32); lum=rgb@L; chroma=((rgb-lum[...,None])@mat)*saturation
        chroma-= (chroma@L)[...,None]
        target=np.interp(lum,x,y).astype(np.float32)
        rgb=np.clip(target[...,None]+chroma,0,1)
        # Feathered, saturation-gated hue masks protect neutral areas.
        hsv=cv2.cvtColor(rgb,cv2.COLOR_RGB2HSV)
        hue, sat, val=cv2.split(hsv)
        gate=np.clip((sat-.045)/.13,0,1)
        blue=np.exp(-.5*((hue-217)/32)**2)*gate
        green=np.exp(-.5*((hue-115)/34)**2)*gate
        hue=(hue+s*float(p.get('blue_hue_deg',0))*blue)%360
        sat=np.clip(sat+s*(float(p.get('blue_saturation_add',0))*blue+float(p.get('green_saturation_add',0))*green)*(1-sat),0,1)
        val=np.clip(val+s*float(p.get('blue_value_delta',0))*blue,0,1)
        rgb=cv2.cvtColor(cv2.merge((hue,sat,val)),cv2.COLOR_HSV2RGB)
        # Screen-like optical diffusion, strongest around bright sources.
        a=linear(rgb); a+=s*float(p['bloom_strength'])*g*(1-a)
        rgb=srgb(np.clip(a,0,1)).astype(np.float32)
        # Small luminance lift / contrast attenuation only near luminous sources.
        rgb+=(.5-rgb)*(s*float(p['local_softness'])*v[...,None])
        result[start:stop]=np.rint(np.clip(rgb,0,1)*255).astype(np.uint8)
    return result

def baseline_array(raw):
    """Neutral developed preview, before stylistic stages."""
    g=gain(resize(raw).astype(np.float32)/65535); out=np.empty(raw.shape,np.uint8)
    for i in range(0,len(raw),256):out[i:i+256]=np.rint(srgb(np.clip(raw[i:i+256].astype(np.float32)*(g/65535),0,1))*255).astype(np.uint8)
    return out

def metadata(source):
    # Copy only camera/exposure tags, not RAW-specific offsets or stale thumbnails.
    out=Image.Exif()
    try:
        with Image.open(source) as im:
            ex=im.getexif()
            for k in (271,272,306,315,33432):
                if k in ex:out[k]=ex[k]
            d=ex.get_ifd(34665); safe={k:d[k] for k in (33434,33437,34855,36867,36868,37377,37378,37380,37383,37385,37386,41987,42036) if k in d}
            if safe:out[34665]=safe
    except (OSError,ValueError,TypeError):pass
    out[274]=1
    return out

def save_jpeg(rgb,dest,source=None,quality=95):
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    icc=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    opts=dict(quality=quality,subsampling=0,icc_profile=icc)
    if source is not None:opts['exif']=metadata(source)
    Image.fromarray(rgb).save(dest,format="JPEG",**opts)

def render_file(source,dest,level='I',profile=None,quality=95):
    raw=decode(source);rgb=render_array(raw,level,profile);save_jpeg(rgb,dest,source,quality);return Path(dest)

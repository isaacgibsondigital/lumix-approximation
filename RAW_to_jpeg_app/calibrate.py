"""Conservative tone/chroma fitting from registered RAW/JPEG pairs."""
import argparse,json
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageOps
from raw_decode import decode_raw
L=np.array([.2126,.7152,.0722],np.float32)
X=np.array([0,.08,.2,.4,.6,.8,.95,1],np.float32)
def srgb(a):return np.where(a<=.0031308,12.92*a,1.055*np.maximum(a,0)**(1/2.4)-.055)
def resize(a,n=850):
 h,w=a.shape[:2]; k=min(1,n/max(h,w));return cv2.resize(a,(round(w*k),round(h*k)),interpolation=cv2.INTER_AREA)
def gain(a):return float(np.clip(.75/max(np.percentile(a[::4,::4]@L,98),.035),.85,2.8))
def base(a):return srgb(np.clip(a*gain(a),0,1)).astype(np.float32)
def register(a,b):
 def gray(x):return cv2.cvtColor(np.uint8(np.clip(x,0,1)*255),cv2.COLOR_RGB2GRAY)
 sift=cv2.SIFT_create(nfeatures=2500);ka,da=sift.detectAndCompute(gray(a),None);kb,db=sift.detectAndCompute(gray(b),None)
 if da is None or db is None:return None,0
 good=[m for m,n in cv2.BFMatcher().knnMatch(da,db,k=2) if m.distance<.74*n.distance]
 if len(good)<15:return None,len(good)
 H,mask=cv2.findHomography(np.float32([ka[m.queryIdx].pt for m in good]),np.float32([kb[m.trainIdx].pt for m in good]),cv2.RANSAC,3)
 n=int(mask.sum()) if mask is not None else 0
 if H is None or n<25:return None,n
 h,w=b.shape[:2]; wa=cv2.warpPerspective(a,H,(w,h));valid=cv2.warpPerspective(np.ones(a.shape[:2],np.uint8),H,(w,h));valid=cv2.erode(valid,np.ones((15,15),np.uint8))
 aa=cv2.GaussianBlur(wa,(0,0),2);bb=cv2.GaussianBlur(b,(0,0),2);ya=aa@L;yb=bb@L
 ok=(valid>0)&(ya>.035)&(yb>.035)&(ya<.94)&(yb<.97)&(aa.max(2)<.99)&(bb.max(2)<.995)&(abs(cv2.Laplacian(ya,cv2.CV_32F))<.025)&(abs(cv2.Laplacian(yb,cv2.CV_32F))<.025)
 ok=ok[::8,::8];av=aa[::8,::8][ok];bv=bb[::8,::8][ok]
 return ((av,bv) if len(av)>=100 else None),n
def fit(root,out):
 rows=[];train=[];test=[];out=Path(out);out.mkdir(exist_ok=True,parents=True)
 for folder in sorted(Path(root).iterdir()):
  if not folder.is_dir():continue
  rr=sorted((folder/'cannon').glob('*.CR2'));jj=sorted((folder/'lumix').glob('*.JPG'))
  for i,(r,j) in enumerate(zip(rr,jj)):
   cache=out/'cache';cache.mkdir(exist_ok=True);cp=cache/(r.stem+'.npz')
   if cp.exists():
    with np.load(cp) as z: n=int(z['n']);s=(z['a'],z['b']) if len(z['a']) else None
   else:
    a=base(resize(decode_raw(r)).astype(np.float32)/65535)
    with Image.open(j) as im:b=resize(np.asarray(ImageOps.exif_transpose(im).convert('RGB'))).astype(np.float32)/255
    s,n=register(a,b);np.savez_compressed(cp,n=n,a=s[0] if s else np.empty((0,3)),b=s[1] if s else np.empty((0,3)))
   hold=i==len(rr)-1;row=dict(category=folder.name,raw=r.name,reference=j.name,holdout=hold,inliers=n,samples=0 if s is None else len(s[0]));rows.append(row);print(row,flush=True)
   if s is not None:(test if hold else train).append(s)
 if not train:raise RuntimeError('No aligned training pairs')
 tone=[];chrom=[]
 for a,b in train:
  ya=a@L;yb=b@L;mid=(ya>.15)&(ya<.8);d=yb-ya;d-=np.median(d[mid]) if mid.any() else np.median(d)
  tone.append([float(np.median(d[abs(ya-x)<.1])) if (abs(ya-x)<.1).sum()>=30 else np.nan for x in X])
  ca=a-ya[:,None];cb=b-yb[:,None];mask=(ya>.12)&(ya<.85)&(yb>.12)&(yb<.85)&(abs(ca).max(1)>.035)
  if mask.sum()>50:
   ca=ca[mask];cb=cb[mask];reg=np.eye(3)*max(1,len(ca)*.003);chrom.append(np.linalg.solve(ca.T@ca+reg,ca.T@cb+reg))
 residual=np.nan_to_num(np.nanmedian(tone,axis=0));y=np.clip(X+np.clip(residual,-.09,.09)*.65,0,1);y[0]=0;y[-1]=1;y=np.maximum.accumulate(y)
 mat=np.eye(3)+np.clip(np.median(chrom,axis=0)-np.eye(3),-.22,.22)*.65 if chrom else np.eye(3)
 def metric(a,b,f):
  ya=a@L;yb=b@L;ca=a-ya[:,None];cb=b-yb[:,None];yy=np.interp(ya,X,y) if f else ya;cc=ca@mat if f else ca;d=yy-yb
  return [float(np.median(abs(d-np.median(d)))),float(np.mean(abs(cc-cb)))]
 report=dict(pairs=rows,train_accepted=len(train),holdout_accepted=len(test),holdout_metric_baseline=np.mean([metric(a,b,False) for a,b in test],axis=0).tolist() if test else None,holdout_metric_fit=np.mean([metric(a,b,True) for a,b in test],axis=0).tolist() if test else None,metric_description=['median absolute luminance error after per-pair offset','mean absolute chroma error (sRGB units)'])
 profile=dict(name='Lumix ZS5 Gen 1',tone_x=X.tolist(),tone_y=y.tolist(),chroma_matrix=mat.tolist(),bloom_strength=.14,bloom_threshold=.72,bloom_radius_fraction=.018,local_softness=.10,style_tone_delta=[0,-.025,-.05,-.055,-.035,.005,-.012,0],style_saturation_delta=.24,notes='Tone/chroma estimated from aligned patches; diffusion and softness are provisional visual starting values.')
 (out/'lumix_profile.json').write_text(json.dumps(profile,indent=2));(out/'calibration_report.json').write_text(json.dumps(report,indent=2));print(report['holdout_metric_baseline'],report['holdout_metric_fit'],flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root');p.add_argument('--out',default='.');a=p.parse_args();cv2.setNumThreads(2);fit(a.root,a.out)

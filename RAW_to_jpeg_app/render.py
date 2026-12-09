"""Command line for RAW to jpeg."""
import argparse,sys
from pathlib import Path
import cv2
from engine import render_file,load_profile,PROFILE

def main():
 p=argparse.ArgumentParser(description='RAW to jpeg — automatic Lumix renderer');p.add_argument('inputs',nargs='+',help='CR2 files or folders');p.add_argument('-o','--output',default='Rendered');p.add_argument('-l','--level',choices=['I','II','III'],default='I');p.add_argument('--profile',default=str(PROFILE));p.add_argument('--quality',type=int,choices=range(70,101),default=95,metavar='70-100');p.add_argument('--overwrite',action='store_true');a=p.parse_args()
 cv2.setNumThreads(2);profile=load_profile(a.profile);out=Path(a.output);files=[];errors=0
 for s in a.inputs:
  path=Path(s)
  if path.is_dir():files.extend(sorted(f for f in path.rglob('*') if f.is_file() and f.suffix.lower()=='.cr2'))
  elif path.is_file() and path.suffix.lower() in {'.cr2','.jpg','.jpeg','.png','.tif','.tiff'}:files.append(path)
  else:print(f'Invalid input: {path}',file=sys.stderr);errors+=1
 files=list(dict.fromkeys(f.resolve() for f in files))
 if not files:print('No supported images found.',file=sys.stderr);return 1
 for i,f in enumerate(files,1):
  dest=out/f'{f.stem}_Lumix_{a.level}.jpg';n=2
  if not a.overwrite:
   while dest.exists():dest=out/f'{f.stem}_Lumix_{a.level}_{n}.jpg';n+=1
  try:
   if dest.resolve()==f:raise ValueError('Refusing to overwrite source')
   print(f'[{i}/{len(files)}] {f.name}',flush=True);render_file(f,dest,a.level,profile,a.quality);print(f'  -> {dest}',flush=True)
  except Exception as e:print(f'  Failed: {e}',file=sys.stderr);errors+=1
 return int(errors>0)
if __name__=='__main__':sys.exit(main())

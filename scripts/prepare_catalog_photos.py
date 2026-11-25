"""Rebuild the manually reviewed photographs from local originals; no downloads or database writes.
Run from the project root, then use manage.py apply_catalog_photos.
"""
from pathlib import Path
from PIL import Image,ImageOps,ImageCms
import hashlib,io,json,shutil
ROOT=Path.cwd();src=ROOT/'.runtime/mail-catalog-source/extracted';before=json.loads((ROOT/'data/photo-gallery-baseline-2026-11-19.json').read_text());byuid={r['uid']:r for r in before};bysku={r['sku']:r['uid'] for r in before if r['sku']};manifest=json.loads((ROOT/'.runtime/media-manifest.json').read_text());plans=[]
MODEL='Пример на человеке'
def photo(folder,filename,caption=''):
 files=[p for p in (src/folder).rglob('*') if p.is_file() and p.name==filename]
 if files:
  assert len(files)==1,(folder,filename)
  name=str(files[0].relative_to(src))
 else:
  approved=json.loads((ROOT/'data/catalog-photos-2026-11-19.json').read_text())
  matches={a['source_file'] for p in approved['products'] for a in p['images'] if a.get('source_file') and Path(a['source_file']).parts[0]==folder and Path(a['source_file']).name==filename}
  assert len(matches)==1,(folder,filename)
  name=matches.pop()
 return {'file':name,'caption':caption}
def keep(uid,index=0):return {'existing':byuid[uid]['images'][index]['path'],'caption':''}
def add(uid,images,reason):plans.append({'uid':bysku.get(uid,uid),'images':images,'rationale':reason})
add('108604714442',[keep('108604714442'),photo('К155ББ14','14.JPG',MODEL)],'Same five-stone design; keep existing large studio photo, exclude the 256px files.')
add('285791791922',[photo('К151ББ112','К151ББ112.jpg'),photo('К151ББ112','К151ББ112_onmodel.jpg',MODEL)],'Existing cover and supplied studio image are a close pixel match; use the 112 execution, not 111.')
add('373431414553',[photo('К151БИБ1805','К151БИБ1805.jpg'),photo('К151БИБ1805','К151БИБ1805_onmodel.jpg',MODEL)],'Existing cover matches; source article differs from PDF, business SKU remains unchanged.')
add('336864122612',[photo('К153БСР21','3.jpg')],'Same pink-heart studio design; no colour substitutions.')
add('769004035942',[photo('К1516ББг22','2.jpg')],'Same five-step-cut band, matching studio image.')
add('945747414892',[photo('К151БПБ171','2025-05-16 15-06-02 К151БПБ171.jpg')],'Exact supplied princess model.')
add('970486417692',[photo('К151ИБ25 Изумрудная симфония','К151БИ25.jpg'),photo('К151ИБ25 Изумрудная симфония','К151БИ25_onmodel.jpg',MODEL),photo('К151ИБ25 Изумрудная симфония','К151БИ25_С151ИБ25_02_onmodel.jpg','Пример в комплекте')],'Exact existing emerald-ring image and the same design in a set.')
add('412114513932',[photo('Кл151ББ121','Кл151ББ121.jpg'),photo('Кл151ББ121','12.jpg',MODEL)],'Exact existing necklace studio image; lifestyle photo is an example, not a size specification.')
add('135239968252',[photo('Б00275-60-бр','00275-60-брил.jpg'),photo('Б00275-60-бр','1 95.jpg',MODEL)],'Exact existing bracelet image; do not apply TIFFs marked with another stone diameter.')
add('960756491822',[photo('С151БПБ171','С151БПБ171.jpg'),photo('С151БПБ171','С151БПБ171_onmodel.jpg',MODEL)],'Exact existing princess stud image.')
add('473649449412',[photo('С151ББ1205','С151ББ1205 (2).jpg')],'Exact existing studio photo; omit the 256px on-model preview.')
add('307888467832',[keep('307888467832'),photo('С151ББ11','9.jpg','Обратная сторона модели'),photo('С151ББ11','2.JPG',MODEL)],'Halo stud design from the same 11 family; preserve existing product parameters and primary photo.')
add('424433553012',[keep('424433553012'),photo('С151БКЖ191','С151БКЖ191_01_onmodel (1).jpg',MODEL)],'Halo execution only. Exclude 02 images without the surrounding halo.')
add('769940475922',[photo('С151ББ141','1.jpg'),photo('С151ББ141','2.jpg',MODEL)],'Exact existing flower-shaped stud studio image.')
add('146499419572',[photo('С151ИБ25 Изумрудня симфония','С151ИБ25.jpg'),photo('С151ИБ25 Изумрудня симфония','С151ИБ25_onmodel.jpg',MODEL)],'Exact existing emerald earrings; avoid using ring studio photos as earrings.')
add('С152БКЖ24',[photo('С152БКТЖ24','С152БКЖ24.jpg'),photo('С152БКТЖ24','С152БКЖ24_onmodel.jpg',MODEL),photo('С152БКТЖ24','С152БКЖ24_banner.jpg',MODEL)],'PDF studio matches; folder has an extra letter, individual filenames match the article.')
add('С151БКБ201',[photo('С151БКБ201','1.png'),photo('С151БКБ201','2.png','Другой ракурс')],'Exact article and the same square halo earrings.')
add('К153БКЖ25',[photo('К153БКЖС25','К153БКЖС25.jpg')],'PDF cover close pixel match; source contains an extra letter, source SKU not rewritten.')
add('К153БКЖ24',[photo('К153БКЖ24','К153БКЖ24.jpg'),photo('К153БКЖ24','К153БКЖ24 onmodel.jpg',MODEL)],'Exact article; do not apply to similar article 23.')
add('К153БКБ23',[photo('К153БКБ23','К153БКБ23.jpg'),photo('К153БКБ23','К153БКБ23_onmodel.jpg',MODEL)],'Exact white-cushion article and visually matching side stones.')
add('К151БКР26',[photo('К151БКР26','2025-05-16 09-30-36 К151БКР26.jpg')],'Exact pink cushion article and studio design.')
add('П1511ББ14',[photo('П1511ББ14','П1511ББ14.jpg'),photo('П1511ББ14','П1511ББ14+.jpg','Обратная сторона модели'),photo('П1511ББ14','1 74.jpg',MODEL)],'Exact cross design. Variants remain wishes, not independently selectable combinations.')
add('Б17Б32',[photo('Б17Б32','5.jpg'),photo('Б17Б32','4.jpg','Другой ракурс'),photo('Б17Б32','7.jpg',MODEL)],'Exact bracelet article and design.')
add('Б15Б3',[photo('Б02000-60-бр','Б02000-60.tif'),photo('Б02000-60-бр','02000-60-бр.tif','Другой ракурс'),photo('Б02000-60-бр','1 103.jpg',MODEL)],'PDF cover matches the supplied circular TIFF; retain PDF article without inventing alias.')

def prepare(entry):
 if 'existing' in entry:
  path=ROOT/'media'/entry['existing'];raw=path.read_bytes()
  with Image.open(path) as im:width,height=im.size
  return {'path':entry['existing'],'sha256':hashlib.sha256(raw).hexdigest(),'width':width,'height':height,'caption':entry['caption'],'keep_existing_source':True}
 original=src/entry['file']
 if not original.exists():
  approved=json.loads((ROOT/'data/catalog-photos-2026-11-19.json').read_text())
  match=next(a for p in approved['products'] for a in p['images'] if a.get('source_file')==entry['file'])
  original=ROOT/'.runtime/media-originals'/(match['source_sha256']+'.source')
 source_hash=hashlib.file_digest(original.open('rb'),'sha256').hexdigest();source_path=ROOT/'.runtime/media-originals'/(source_hash+'.source');
 if not source_path.exists():shutil.copyfile(original,source_path)
 with Image.open(original) as source:
  im=ImageOps.exif_transpose(source)
  profile=im.info.get('icc_profile')
  if profile:
   try:im=ImageCms.profileToProfile(im,ImageCms.ImageCmsProfile(io.BytesIO(profile)),ImageCms.createProfile('sRGB'),outputMode='RGB')
   except (ImageCms.PyCMSError,ValueError):im=im.convert('RGB')
  if im.mode in ('RGBA','LA'):
   canvas=Image.new('RGB',im.size,'white');canvas.paste(im,mask=im.getchannel('A'));im=canvas
  else:im=im.convert('RGB')
  source_size=im.size;im.thumbnail((2400,2400),Image.Resampling.LANCZOS)
  buffer=io.BytesIO();im.save(buffer,'WEBP',quality=91,method=6);raw=buffer.getvalue();digest=hashlib.sha256(raw).hexdigest();path=digest+'.webp';
  if not (ROOT/'media'/path).exists():(ROOT/'media'/path).write_bytes(raw)
  for size in (480,900,1440):
   variant=ROOT/'media'/f'{digest}-{size}.webp'
   if not variant.exists():
    copy=im.copy();copy.thumbnail((size,size),Image.Resampling.LANCZOS);copy.save(variant,'WEBP',quality=88,method=6)
  url='https://cloud.mail.ru/stock/ocX51FKDB96kJn1Cow3YizMb#asset='+source_hash
  manifest[url]={'path':path,'sha256':digest,'source_path':str(source_path.relative_to(ROOT)),'source_sha256':source_hash}
  return {'path':path,'sha256':digest,'width':im.width,'height':im.height,'caption':entry['caption'],'original_url':url,'source_file':entry['file'],'source_size':source_size,'source_sha256':source_hash}
for plan in plans:
 assert plan['uid'] in byuid,plan['uid'];plan['images']=[prepare(entry) for entry in plan['images']];print(plan['uid'],len(plan['images']),flush=True)
(ROOT/'data/catalog-photos-2026-11-19.json').write_text(json.dumps({'source':'mail-media-2026-11-19','products':plans,'unmatched_archives':['К1164','К1165','К151ББ111','С151ББ10'],'excluded':'Videos, LNK, 256px photos, incompatible halo-free execution, unidentified variants.'},ensure_ascii=False,indent=2)+'\n')
(ROOT/'.runtime/media-manifest.json').write_text(json.dumps(manifest,indent=2));print('Prepared',len(plans),'gallery plans',flush=True)

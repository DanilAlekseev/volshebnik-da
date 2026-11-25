"""Build a self-contained, read-only reconciliation packet from reviewed local sources.
No database writes, network downloads, application settings or credentials are exported.
"""
import collections,csv,hashlib,html,json,re,subprocess,sys,concurrent.futures
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.runtime/reconciliation-libs'))
from PIL import Image,ImageOps
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.drawing.image import Image as ExcelImage
OUT=ROOT/'catalog-reconciliation-2026-11-19';OUT.mkdir(exist_ok=True)
for p in ['tables','images/site','images/pdf','images/source','models']: (OUT/p).mkdir(parents=True,exist_ok=True)
def read(path):return json.loads((ROOT/path).read_text())
def esc(value):return html.escape(str(value or ''),quote=True)
def csvfile(name,headers,rows):
 with (OUT/'tables'/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(headers);w.writerows(rows)
def safe(text):
 text=str(text or '')
 return '[служебное значение исключено]' if re.search(r'(?:\+7|8)[\s(-]*9\d{2}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}',text) else text
SITE=read('.runtime/catalog-reconciliation-2026-11-19/site.json');byuid={p['uid']:p for p in SITE}
PHOTO=read('data/catalog-photos-2026-11-19.json');COVERAGE=read('data/catalog-moroz-2026-11-19.json')['coverage']
INV=read('.runtime/mail-catalog-source/inventory.json');SOURCE=ROOT/'.runtime/mail-catalog-source/extracted'
PHOTO_SUMMARY=read('.runtime/mail-catalog-source/summary.json')['images']
DOWNLOAD=read('.runtime/mail-catalog-source/download-results.json')
PDF_INDEX=read('.runtime/catalog-review-2026-11-19/page-index.json');PDF_BY={p['page']:p for p in PDF_INDEX}
TODAY=datetime.now(ZoneInfo('Europe/Moscow')).strftime('%d.%m.%Y %H:%M МСК')
ARCHIVES=[{'id':f'A{i:02d}','archive':a['name'],'folder':Path(a['name']).stem,'bytes':a['size'],'crc_ok':True,'models':[]} for i,a in enumerate(INV,1)]
arch_by_folder={a['folder']:a for a in ARCHIVES};photo_by_path={};photo_by_sha={};asset_for_web={};plan_by_uid={p['uid']:p for p in PHOTO['products']}
for plan in PHOTO['products']:
 for a in plan['images']:
  asset_for_web[a['path']]=a
  if a.get('source_file'):
   folder=Path(a['source_file']).parts[0];archive=arch_by_folder[folder]
   if plan['uid'] not in archive['models']:archive['models'].append(plan['uid'])
   photo_by_path.setdefault(a['source_file'],[]).append(plan['uid']);photo_by_sha.setdefault(a['source_sha256'],[]).append(plan['uid'])
# Read only specification cells; prices, contact notes and complete PDF pages are excluded.
xml_pages=[p for p in ET.parse(ROOT/'.runtime/catalog-review-2026-11-19/catalog-bbox.html').iter() if p.tag.endswith('page')]
FIELD_NAMES=['Наименование','Золото','Вес','Вставка','Форма камня','Характеристики','Дополнительные','Размер']
variants=[];pdf_specs={}
for num,page in enumerate(xml_pages,1):
 words=[dict(w.attrib,text=w.text or '') for w in page.iter() if w.tag.endswith('word')]
 for w in words:
  for k in ['xMin','xMax','yMin','yMax']:w[k]=float(w[k])
 art=next(w for w in words if w['text']=='Артикул');ay=(art['yMin']+art['yMax'])/2
 codes=sorted([w for w in words if w['xMin']>art['xMax']+5 and abs((w['yMin']+w['yMax'])/2-ay)<3],key=lambda w:w['xMin'])
 xs=[w['xMin'] for w in codes];left=xs[0]
 label_words=sorted([w for w in words if 210<=w['xMin']<left-2 and w['xMax']<left-2 and 50<w['yMin']<550],key=lambda w:(round(w['yMin'],1),w['xMin']))
 lines=[]
 for w in label_words:
  if lines and abs(lines[-1]['y']-w['yMin'])<2:lines[-1]['text']+=' '+w['text']
  else:lines.append({'text':w['text'],'y':w['yMin'],'h':w['yMax']-w['yMin']})
 groups=[]
 for line in lines:
  if line['text']=='вставки' and groups and groups[-1]['text']=='Дополнительные':groups[-1]['center']=(groups[-1]['center']+line['y']+line['h']/2)/2
  else:groups.append({'text':line['text'],'center':line['y']+line['h']/2})
 cols=[{'PDF':num,'Колонка':i+1,'Модель PDF':PDF_BY[num]['title'],'Код как в PDF':c['text']} for i,c in enumerate(codes)]
 for j,g in enumerate(groups):
  if g['text'] not in FIELD_NAMES:continue
  lo=(groups[j-1]['center']+g['center'])/2 if j else 0;hi=(groups[j+1]['center']+g['center'])/2 if j+1<len(groups) else g['center']+12
  for i,x in enumerate(xs):
   right=xs[i+1]-3 if i+1<len(xs) else 842
   selected=sorted([w for w in words if x-2<=w['xMin']<right and lo<(w['yMin']+w['yMax'])/2<hi],key=lambda w:(round(w['yMin']/3),w['xMin']))
   cols[i][g['text']]=safe(' '.join(w['text'] for w in selected))
 variants+=cols;pdf_specs[num]=cols
# Review copies are standard JPEG, stripped of metadata. Source files remain untouched.
def preview(source,target,maxsize=1200):
 with Image.open(source) as im:
  im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((maxsize,maxsize),Image.Resampling.LANCZOS);im.save(OUT/target,'JPEG',quality=87,optimize=True)
 return target
source_assets=[]
for archive in ARCHIVES:
 paths=sorted(p for p in (SOURCE/archive['folder']).rglob('*') if p.suffix.lower() in ['.jpg','.jpeg','.png','.tif','.tiff'])
 for i,path in enumerate(paths,1):
  relative=str(path.relative_to(SOURCE));digest=hashlib.file_digest(path.open('rb'),'sha256').hexdigest()
  with Image.open(path) as im:w,h=im.size
  users=sorted(set(photo_by_path.get(relative,[])+photo_by_sha.get(digest,[])))
  if users:status='Используется в проверенной галерее'
  elif max(w,h)<500:status='Маленькое превью; крупный оригинал не найден'
  elif not archive['models']:status='Архив без подтверждённой привязки'
  elif archive['folder']=='С151БКЖ191' and '_02' in path.name:status='Другое исполнение без ореола; не смешивать с 01'
  elif archive['folder']=='Б00275-60-бр' and '2,45' in path.name:status='Уточнить диаметр 2,45 относительно обозначения 2,75'
  else:status='Дополнительный кадр / резерв; не ошибка соответствия'
  pic=preview(path,f'images/source/{archive["id"]}_{i:02d}.jpg')
  source_assets.append({'id':f'{archive["id"]}-F{i:02d}','archive':archive['archive'],'archive_id':archive['id'],'file':relative,'width':w,'height':h,'sha256':digest,'models':users,'status':status,'preview':pic})
for p in PDF_INDEX:preview(ROOT/'.runtime/catalog-review-2026-11-19/images'/f'photo-{p["page"]-1:03d}.png',f'images/pdf/{p["page"]:02d}.jpg',900)
for p in SITE:
 p['url']='https://davolshebnik.ru/jewelry/'+p['slug']+'/'
 p['pdf_pages']=[c['page'] for c in COVERAGE if p['uid'] in c['uids']]
 p['pdf_codes']=list(dict.fromkeys(code for n in p['pdf_pages'] for code in PDF_BY[n]['codes']))
 p['archives']=[a['archive'] for a in ARCHIVES if p['uid'] in a['models']]
 p['candidate_codes']=list(dict.fromkeys([Path(a).stem.split()[0] for a in p['archives']]+p['pdf_codes']))
 p['large_cover']=p['images'][0]['width']>=900;p['source']='Облако Mail (сверен дизайн)' if p['uid'] in plan_by_uid else 'Исходная Tilda' if not p['uid'].startswith('moroz-') else 'Иллюстрация PDF'
 p['binding']='Нужен официальный артикул: поле сайта пустое' if not p['sku'] else 'Код перенесён из PDF; соответствие исполнению требует подтверждения'
 if p['uid'] in ['836580342752','856718114742']:p['binding']='Привязка к PDF предварительная; требуется проверка модели/исполнения'
 p['spec_text']='; '.join(f"{f['title']}: {f['value']}" for f in p['characteristics'])
 for i,image in enumerate(p['images']):
  target=f'images/site/{p["uid"]}-{i+1:02d}.jpg';image['preview']=preview(ROOT/'media'/image['path'],target,1200)
 p['preview']=p['images'][0]['preview'];p['issue_ids']=[]
# Explicit questions: observations are not silently turned into approved corrections.
issues=[]
def add(id,kind,uids,observation,question,refs='',priority='P1'):
 uids=[u for u in uids if u in byuid]
 row={'ID':id,'Приоритет':priority,'Тип':kind,'UID':' | '.join(uids),'Модель':' | '.join(byuid[u]['title'] for u in uids),'Наблюдение':observation,'Что подтвердить / прислать':question,'Источники':refs,'Ссылка на сайт':' | '.join(byuid[u]['url'] for u in uids),'Верный артикул':'','Ответ / уточнение':'','Ссылка на фото':'','Статус ответа':'Не проверено','Подтвердил / дата':''};issues.append(row)
 for u in uids:byuid[u]['issue_ids'].append(id)
add('ART-01','Коды и категории',['285791791922','307888467832'],'На стр. 41 у кольца «Мечта» указаны С151ББ11.1 / .15 / .2; С151ББ11.1 есть у серёг на стр. 2. Предметное фото существующего кольца совпадает с архивом К151ББ112.','Дать отдельные официальные коды кольца и серёг, связь 111/112 с исполнениями и колонками PDF. Не исправлять С→К автоматически.','PDF 2, 41; К151ББ111.zip; К151ББ112.zip; С151ББ11.zip')
add('ART-02','Обозначения изумрудного комплекта',['970486417692','146499419572'],'Встречаются К151ИБ2526 в PDF, К151ИБ25 в архиве и К151БИ25 во вложенной папке/файлах. Для серёг есть С151ИБ25 и С151БИ25.','Указать канонические коды кольца и серёг, допустимые старые обозначения и к какому исполнению относятся фотографии.','PDF 11,42; два архива «Изумрудная симфония»')
add('ART-03','Различие кода',['373431414553'],'PDF содержит К151БИБ1815, архив/фото — К151БИБ1805. Предметный дизайн визуально совпадает с существующей карточкой.','Подтвердить, это один артикул с опечаткой или разные исполнения; дать верный код и параметры.','PDF 30; К151БИБ1805.zip')
add('ART-04','Различие кода',[next(p['uid'] for p in SITE if p['sku']=='С152БКЖ24')],'Архив назван С152БКТЖ24, внутри предметный файл С152БКЖ24.jpg; в PDF — С152БКЖ24.','Подтвердить наличие буквы Т в официальном артикуле.','PDF 12; С152БКТЖ24.zip')
add('ART-05','Различие кода',[next(p['uid'] for p in SITE if p['sku']=='К153БКЖ25')],'В PDF — К153БКЖ25; архив и файл — К153БКЖС25. Предметное изображение совпадает по дизайну.','Уточнить значение дополнительной С: опечатка, разновидность или другой артикул.','PDF 32; К153БКЖС25.zip')
add('ART-06','Точка в артикуле',['473649449412'],'В PDF С151ББ12.05, в архиве/файле С151ББ1205. Поле артикула сайта пустое.','Подтвердить официальное написание и связь с вариантами пуссет.','PDF 20,21; С151ББ1205.zip')
brace_new=next(p['uid'] for p in SITE if p['sku']=='Б15Б3')
add('ART-07','Браслеты: разведение моделей',['135239968252','856718114742',brace_new],'Есть два старых UID браслетов, код 275 на стр. 67, Б15Б3 на стр. 68 и архивы Б00275-60-бр / Б02000-60-бр. Стр. 67 и 68 имеют близкие тексты, но разные изображения/обозначения.','Дать таблицу: каждый UID/фото → официальный артикул → диаметр/количество/общая масса вставок. Подтвердить самостоятельность моделей; не объединять по похожему виду.','PDF 67,68; архивы A01,A02')
add('ART-08','Диаметр во внутренних файлах',['135239968252'],'В архиве Б00275-60-бр есть TIFF с обозначением 2,45 в имени; PDF 67 указывает диам 2,75. Эти TIFF не подставлены в опубликованную галерею.','Подтвердить, к какому диаметру и артикулу относятся TIFF и фотографии на человеке.','Б00275-60-бр.zip; PDF 67')
add('DUP-01','Повтор записи PDF',['473649449412'],'Стр. 20 и 21 повторяют С151ББ12.05 и одинаковые текстовые параметры; изображения формально отдельные.','Подтвердить повтор или объяснить различие. Если повтор — оставить одну исходную запись с нужными ракурсами.','PDF 20,21')
add('DUP-02','Один код для разных исполнений',[next(p['uid'] for p in SITE if p['sku']=='П1511ББ14')],'На стр. 58 П1511ББ14 повторён для 11 камней/1,1 кар и 11 камней/3,48 кар, с разной массой металла и длиной.','Указать устойчивые коды исполнений/вариантов и соответствие каждому фото.','PDF 58; П1511ББ14.zip')
param=[
('836580342752',[45,29],'Сайт: металл 3,0 г; круг 2,0 ct; две груши 0,8 ct. На стр. 45: 1,85; основной 0,5 кар; две груши 0,4 кар. Связь со стр. 45 предварительная; стр. 29 тоже похожа по общей конструкции.','Определить правильную модель/страницу и исполнение контрольного UID; дать техкарту, а не переносить числовые значения автоматически.'),
('108604714442',[35],'Сайт: металл 3,4 г и пять вставок 2,0 ct. PDF: 3,8 г и 5×0,5=2,5 кар.','Подтвердить конкретное исполнение и общую/поштучную массу вставок.'),
('769004035942',[36],'Сайт: металл 7,0 г, семь октагонов, 8,0 ct. PDF: 8,6 г, 16×0,5=8 кар.','Подтвердить количество камней, учёт задней части кольца, пробу и ориентир массы металла.'),
('473649449412',[20,21],'Сайт: металл 1,2 г; две вставки, вес 2,0 ct. PDF: 1,5 и «2БР КР57 -1,0кар».','Указать массу на одну серьгу и на пару; объяснить, общий или поштучный вес записан в каждом источнике.'),
('307888467832',[2],'Сайт: металл 3,2 г и 18 дополнительных вставок. PDF: 3,83 г и 36 дополнительных вставок/0,36 кар.','Уточнить расчёт на одну серьгу/пару и нужное исполнение.'),
('424433553012',[16],'Сайт: металл 3,5 г; 36 круглых вставок 0,5 ct. PDF: 4,3 г; 36 круглых вставок 0,28 кар.','Подтвердить параметры исполнения 01 с ореолом и отдельно 02 без ореола.'),
('287837335682',[34],'Сайт: металл 3,5 г, основной камень 2,0 ct и две трапеции 1,0 ct. PDF: 4 г; у второй колонки строка «Вставка» содержит «0,7–1 кар таперы», а дополнительные вставки — прочерк.','Сверить обе колонки К153БПБ162/163: основной камень, боковые, проба, размеры и возможный сдвиг данных в таблице.'),
('336864122612',[31],'Сайт: металл 4,0 г; сердце 3,2 ct; боковые 0,6 ct. PDF: 3–3,5 г; сердце 3 кар; боковые 0,6–0,7 кар; два кода для разных исполнений.','Развести цвет/камни и коды К153БСР21 / К153БСБ21; указать, допустимы ли эти отличия массы.'),
('945747414892',[28],'Сайт: металл 2,6 г и основной камень 1,0 ct. PDF: металл 2,8 г в трёх вариантах с основным 1/2/3 кар.','Подтвердить артикул исполнения 1 кар и допустимый ориентир массы металла.'),
('285791791922',[41],'Сайт: металл 3,7 г; 18 дополнительных камней/0,15 ct. PDF: массы 3,9/4/3,91, дополнительные вставки 18/20/прочерк; в архиве есть разные конструкции 111 и 112.','Сопоставить фото 112 с конкретной техкартой и количеством вставок. Связать ответ с ART-01.'),
('970486417692',[42],'Основной изумруд 1,49 кар совпадает. Сайт перечисляет 4 маркиза и 2 груши; PDF дополнительно упоминает 2 круглые вставки.','Подтвердить полный перечень, количество и общую массу всех дополнительных вставок.'),
('146499419572',[11],'Сайт и PDF совпадают по общей массе изумрудов 2,78 ct. Дополнительные вставки описаны по-разному: сайт — октагоны/груши/маркизы с весами 2,0/0,21/0,4; PDF — 1,0/0,24/0,41 и четыре группы форм/количеств.','Дать полный состав на одну серьгу и пару: форма, количество, масса каждой группы и происхождение.')]
for i,(uid,pages,obs,q) in enumerate(param,1):add(f'PAR-{i:02d}','Параметры: требуется техкарта',[uid],obs,q,'PDF '+','.join(map(str,pages)))
for i,code in enumerate(PHOTO['unmatched_archives'],1):
 a=arch_by_folder[code];extra='; внутри К1166.jpg и К1166_onmodel.jpg' if code=='К151ББ111' else ''
 add(f'ARC-{i:02d}','Архив без модели',[],f'Архив {code}.zip не имеет подтверждённой связи с одной из 68 карточек'+extra+'.','Указать существующий UID/артикул или подтвердить новую модель с наименованием и характеристиками.',a['id']+' '+a['archive'],'P2')
add('SRC-01','Сомнительное значение исходника',['836580342752'],'В PDF 45 поле «Характеристики» равно 03.04.26. Дата исключена из автоматического публичного переноса.','Прислать корректные характеристики камня и объяснить значение даты.','PDF 45')
add('SRC-02','Незаполненный вес',['826055975612'],'В PDF 1 у исполнения С151ББ13.2 вес металла обозначен «?».','Уточнить вес и исполнение; не заменять вопросительный знак числом по соседнему варианту.','PDF 1')
add('SRC-03','Поле без понятного названия',[next(p['uid'] for p in SITE if p['sku']=='К173ББТ335')],'В PDF 26 встречается безымянное поле «?» со значением 11,01–11,04×6,8.','Указать название, единицу и смысл значения (например, размеры конкретной вставки), без догадки при импорте.','PDF 26')
add('ORG-01','Ответственный источник и производитель',[],'Бренд PDF — Moroz Jewellery. В текущем справочнике сайта нет записей производителя, у 68 моделей связь производителя не заполнена.','Подтвердить наименование производителя, ответственного за реестр артикулов и принадлежность моделей. Это отдельный факт от бренда PDF.','Снимок Product / Manufacturer на дату отчёта')
add('ORG-02','Происхождение камней',[],'Нет согласованного однозначного реестра происхождения каждого вида вставок по исполнению. По фото, цвету или F/VS1 происхождение не определяется.','Заполнить происхождение основного и дополнительных камней в таблице исполнений.','Все модели; лист «Исполнения»')
add('ORG-03','Модель и исполнение',[],'В PDF несколько колонок на страницу и повторяющиеся коды; на сайте одна карточка может описывать семейство исполнений.','Утвердить устойчивый ключ «модель → артикул исполнения → фото → набор параметров». Не считать число страниц количеством самостоятельных SKU.','Лист «Исполнения»')
for i,p in enumerate([p for p in SITE if not p['sku']],1):add(f'SKU-{i:02d}','На сайте не задан артикул',[p['uid']],'Поле sku пустое. Коды из PDF/имён файлов представлены в реестре только как кандидаты.','Указать официальный артикул/исполнение для этого UID. Если изображение относится к другому изделию — указать его код и правильное фото.','PDF '+','.join(map(str,p['pdf_pages']))+'; '+', '.join(p['archives']),'P2')
for i,p in enumerate([p for p in SITE if not p['large_cover']],1):add(f'PHOTO-{i:02d}','Нужны оригинальные фотографии',[p['uid']],f"Обложка {p['images'][0]['width']}×{p['images'][0]['height']} px из PDF; точного подходящего крупного оригинала в полученных архивах не найдено.",'Прислать предметный оригинал от 1500–2000 px по длинной стороне, дополнительные ракурсы и подпись, какому артикулу/исполнению они соответствуют.','Текущая карточка и PDF '+','.join(map(str,p['pdf_pages'])),'P2')
# Video headers only: assignment is by containing archive, content is not approved for publication.
videos=[]
def probe(path):
 try:
  res=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,codec_name,width,height','-of','json',str(path)],capture_output=True,text=True,timeout=15,check=True);data=json.loads(res.stdout);stream=next((s for s in data.get('streams',[]) if s.get('codec_type')=='video'),{});return {**stream,'seconds':round(float(data.get('format',{}).get('duration',0)),2),'probe':'Прочитан заголовок; содержание не сверено'}
 except Exception:return {'probe':'Не удалось прочитать заголовок'}
video_paths=sorted(p for p in SOURCE.rglob('*') if p.suffix.lower() in ['.mp4','.mov'])
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 for i,(path,meta) in enumerate(zip(video_paths,pool.map(probe,video_paths)),1):
  rel=str(path.relative_to(SOURCE));a=arch_by_folder[Path(rel).parts[0]];videos.append({'id':f'V{i:02d}','file':rel,'archive':a['archive'],'models':a['models'],**meta})
# Flat machine-readable tables.
registry_headers=['UID','Название сайта','Артикул сайта','Коды PDF (не утверждены)','Архивы фото','Страницы PDF','Основание привязки','Обложка','Фото в галерее','Крупная обложка','Вопросы','URL','Верный артикул','Ответ / уточнение']
registry_rows=[[p['uid'],p['title'],p['sku'],' | '.join(p['pdf_codes']),' | '.join(p['archives']),', '.join(map(str,p['pdf_pages'])),p['binding'],f"{p['images'][0]['width']}×{p['images'][0]['height']}",len(p['images']),'Да' if p['large_cover'] else 'Нужен оригинал',', '.join(p['issue_ids']),p['url'],'',''] for p in SITE]
issue_headers=list(issues[0]);issue_rows=[[r[h] for h in issue_headers] for r in issues]
variant_headers=['PDF','Колонка','Модель PDF','Код как в PDF']+FIELD_NAMES+['UID по дизайну (предварительно)','Верный артикул','Название исполнения','Проба и цвет металла подтверждены','Количество: шт/пара/всего','Масса вставки: поштучно/всего','Происхождение основного камня','Происхождение дополнительных камней','Файл / ссылка правильного фото','Ответ / уточнение','Подтвердил / дата']
variant_rows=[]
for v in variants:
 uids=next(c['uids'] for c in COVERAGE if c['page']==v['PDF']);v['UID по дизайну (предварительно)']=' | '.join(uids);variant_rows.append([v.get(h,'') for h in variant_headers])
archive_headers=['ID','Архив','Размер МБ','UID привязки фото','Статус','Проверка ZIP'];archive_rows=[[a['id'],a['archive'],round(a['bytes']/1e6,2),' | '.join(a['models']),'Дизайн сверён; официальный код требует реестра' if a['models'] else 'Нужна привязка к модели','CRC OK'] for a in ARCHIVES]
asset_headers=['ID','Архив','Файл внутри ZIP','Ширина','Высота','SHA256 оригинала','UID использования','Статус','Копия для сверки'];asset_rows=[[a['id'],a['archive'],a['file'],a['width'],a['height'],a['sha256'],' | '.join(a['models']),a['status'],a['preview']] for a in source_assets]
video_headers=['ID','Архив','Файл','UID по папке (не подтверждение видео)','Ширина','Высота','Длительность сек','Кодек','Статус'];video_rows=[[v['id'],v['archive'],v['file'],' | '.join(v['models']),v.get('width',''),v.get('height',''),v.get('seconds',''),v.get('codec_name',''),v['probe']] for v in videos]
for name,heads,rows in [('models.csv',registry_headers,registry_rows),('issues.csv',issue_headers,issue_rows),('executions.csv',variant_headers,variant_rows),('archives.csv',archive_headers,archive_rows),('images.csv',asset_headers,asset_rows),('videos.csv',video_headers,video_rows)]:csvfile(name,heads,rows)
# Workbooks contain embedded thumbnails; no macros, private paths or temporary download tokens.
BUR='54252E';LIGHT='F3EBEE';GREEN='EAF3EC';GRAY='F5F5F5'
def sheet(wb,title,heads,rows,pictures=None):
 ws=wb.create_sheet(title);ws.append(heads);ws.freeze_panes='C2';ws.auto_filter.ref=f'A1:{__import__("openpyxl").utils.get_column_letter(len(heads))}{len(rows)+1}'
 for c in ws[1]:c.font=Font(name='Calibri',size=11,bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor=BUR);c.alignment=Alignment(wrap_text=True,vertical='center')
 ws.row_dimensions[1].height=34
 for i,row in enumerate(rows,2):
  ws.append(row);ws.row_dimensions[i].height=80 if pictures else 58
  for j,c in enumerate(ws[i],1):
   if isinstance(c.value,str):c.data_type='s'
   c.font=Font(name='Calibri',size=10,color='30262B');c.alignment=Alignment(wrap_text=True,vertical='top');c.fill=PatternFill('solid',fgColor=GRAY if i%2==0 else 'FFFFFF')
   if heads[j-1] in ['Верный артикул','Ответ / уточнение','Ссылка на фото','Статус ответа','Подтвердил / дата','Название исполнения','Проба и цвет металла подтверждены','Количество: шт/пара/всего','Масса вставки: поштучно/всего','Происхождение основного камня','Происхождение дополнительных камней','Файл / ссылка правильного фото']:c.fill=PatternFill('solid',fgColor=GREEN)
   if isinstance(c.value,str) and c.value.startswith('https://') and ' | ' not in c.value:c.hyperlink=c.value;c.font=Font(name='Calibri',size=10,color='54252E',underline='single')
  if pictures and pictures[i-2]:
   im=ExcelImage(str(OUT/pictures[i-2]));ratio=min(100/im.width,92/im.height);im.width*=ratio;im.height*=ratio;ws.add_image(im,f'A{i}')
 for j,h in enumerate(heads,1):
  width=28 if h in ['UID','Код как в PDF','Артикул сайта','Верный артикул'] else 52 if h in ['Название сайта','Модель','Наблюдение','Что подтвердить / прислать','Ответ / уточнение'] else 30
  if pictures and j==1:width=16
  ws.column_dimensions[__import__('openpyxl').utils.get_column_letter(j)].width=width
 if 'Статус ответа' in heads:
  col=__import__('openpyxl').utils.get_column_letter(heads.index('Статус ответа')+1);dv=DataValidation(type='list',formula1='"Не проверено,Подтверждено,Исправлено,Другой артикул,Нужны материалы"');ws.add_data_validation(dv);dv.add(f'{col}2:{col}{len(rows)+1}')
 ws.sheet_view.zoomScale=80;ws.print_title_rows='1:1';ws.sheet_properties.pageSetUpPr.fitToPage=True;ws.page_setup.orientation='landscape';ws.page_setup.paperSize=ws.PAPERSIZE_A3;ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
 return ws
def instructions(wb):
 ws=wb.active;ws.title='Начать здесь'
 lines=['Сверка каталога «Волшебник драгоценных подарков»',TODAY,'Снимок: 68 моделей, 28 ZIP, 88 исходных изображений, 40 видео.','Сайт и база не изменялись при подготовке этой папки.','Это сверка источников, а не утверждённая производством техкарта.','Отличающиеся цифры могут относиться к разным исполнениям или единицам подсчёта.','Пустой артикул сайта не заменяется автоматически кодом похожего фото.','Заполняйте зелёные колонки: верный артикул, ответ, фото, кем/когда подтверждено.','Сохраняйте UID и ID вопроса, чтобы ответ можно было применить к нужной карточке.','Для визуальной сверки откройте 03_ВИЗУАЛЬНАЯ_СВЕРКА.html в той же папке.','Цены, персональные заметки, контакты из PDF и временные ключи в пакет не включены.']
 for i,t in enumerate(lines,1):ws.cell(i,1,t);ws.cell(i,1).font=Font(name='Calibri',size=12,bold=i==1,color=BUR);ws.cell(i,1).alignment=Alignment(wrap_text=True,vertical='top');ws.row_dimensions[i].height=36
 ws.column_dimensions['A'].width=112
for forward in [False,True]:
 wb=Workbook();wb.properties.creator='Волшебник драгоценных подарков';wb.properties.title='Сверка моделей, артикулов и материалов';instructions(wb)
 if not forward:sheet(wb,'Все модели',['Фото']+registry_headers,[['']+r for r in registry_rows],[p['preview'] for p in SITE])
 sheet(wb,'Вопросы',['Фото']+issue_headers,[['']+r for r in issue_rows],[byuid[r['UID'].split(' | ')[0]]['preview'] if r['UID'] else None for r in issues])
 needed=[p for p in SITE if not p['large_cover']];sheet(wb,'Нужны оригиналы',['Фото','UID','Модель','Артикул PDF','Сейчас px','URL','Ссылка на фото','Ответ / уточнение'],[['',p['uid'],p['title'],p['sku'],f"{p['images'][0]['width']}×{p['images'][0]['height']}",p['url'],'',''] for p in needed],[p['preview'] for p in needed])
 old=[p for p in SITE if not p['sku']];sheet(wb,'Артикулы 20 старых',['Фото','UID','Модель','Кандидаты PDF','Архивы','URL','Верный артикул','Ответ / уточнение'],[['',p['uid'],p['title'],' | '.join(p['pdf_codes']),' | '.join(p['archives']),p['url'],'',''] for p in old],[p['preview'] for p in old])
 sheet(wb,'Исполнения',variant_headers,variant_rows);sheet(wb,'Архивы',archive_headers,archive_rows)
 if not forward:sheet(wb,'Все фото',asset_headers,asset_rows);sheet(wb,'Видео отложены',video_headers,video_rows)
 wb.save(OUT/('02_ВОПРОСЫ_ПРОИЗВОДСТВУ.xlsx' if forward else '01_ПОЛНАЯ_СВЕРКА.xlsx'))
# Self-contained local HTML with relative review images, no server or script required.
STYLE='''body{font:15px/1.6 Arial,sans-serif;color:#30262b;background:#fff;margin:0}main{max-width:1200px;margin:auto;padding:32px}h1,h2,h3{font-family:Georgia,serif;font-weight:400;line-height:1.2}h1{font-size:36px}h2{font-size:28px;margin-top:42px}a{color:#54252e}nav{display:flex;gap:20px;flex-wrap:wrap;border-block:1px solid #e5dfe1;padding:14px 0}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid #e5dfe1;padding:10px;text-align:left;vertical-align:top}th{background:#f3ebee}figure{margin:0}img{object-fit:contain;background:#f8f6f5;max-width:100%}.comparison{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}.comparison img{height:250px;width:100%}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:22px}.grid img{width:100%;height:200px}small,.muted{color:#74666d}.tag{background:#f3ebee;padding:3px 7px;font-size:12px}.question{border-top:1px solid #e5dfe1;padding:20px 0}details{border-bottom:1px solid #e5dfe1;padding:16px 0}summary{cursor:pointer}pre{white-space:pre-wrap;font:13px/1.6 Arial,sans-serif}.source-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.source-grid img{height:170px;width:100%}@media(max-width:760px){main{padding:18px}.grid,.comparison{grid-template-columns:repeat(2,minmax(0,1fr))}.source-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media print{main{max-width:none;padding:0}nav{display:none}.question{break-inside:avoid}.grid{grid-template-columns:repeat(4,1fr)}a{color:#30262b}img{max-height:160px}h2{break-after:avoid}}'''
def document(title,body):return f'<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title><style>{STYLE}</style><main>{body}</main></html>'
def fields_html(p):return '<pre>'+esc(p['spec_text'])+'</pre>'
for p in SITE:
 directory=OUT/'models'/p['uid'];directory.mkdir(exist_ok=True)
 body=f'<p><a href="../../03_ВИЗУАЛЬНАЯ_СВЕРКА.html">Все модели</a></p><h1>{esc(p["title"])}</h1><p>UID: {p["uid"]} · <a href="{p["url"]}">Карточка сайта</a></p><p><b>Артикул сайта:</b> {esc(p["sku"] or "не заполнен")}<br><b>PDF:</b> {esc(" | ".join(p["pdf_codes"]))}<br><b>Архивы:</b> {esc(" | ".join(p["archives"]) or "не привязаны")}<br>{esc(p["binding"])}</p>'
 body+='<h2>Сайт и PDF</h2><div class="comparison"><figure><img src="../../'+p['preview']+'"><figcaption>Текущая обложка сайта</figcaption></figure>'
 for page in p['pdf_pages']:body+=f'<figure><img src="../../images/pdf/{page:02d}.jpg"><figcaption>PDF стр. {page}: {esc(PDF_BY[page]["title"])}</figcaption></figure>'
 body+='</div><h2>Данные сайта</h2>'+fields_html(p)+'<h2>Поля PDF по исполнениям</h2>'
 for v in variants:
  if v['PDF'] in p['pdf_pages']:body+='<p><b>'+esc(v['Код как в PDF'])+'</b> (колонка '+str(v['Колонка'])+')</p><pre>'+esc('; '.join(k+': '+str(v.get(k,'')) for k in FIELD_NAMES if v.get(k)))+'</pre>'
 body+='<h2>Текущая галерея</h2><div class="source-grid">'+''.join('<figure><img src="../../'+i['preview']+'"><figcaption>'+esc(i['caption'] or 'Предметное фото')+f' · {i["width"]}×{i["height"]}</figcaption></figure>' for i in p['images'])+'</div>'
 assets=[a for a in source_assets if a['archive'] in p['archives']]
 if assets:body+='<h2>Полученные файлы привязанного архива</h2><div class="source-grid">'+''.join('<figure><img loading="lazy" src="../../'+a['preview']+'"><figcaption>'+esc(a['id']+' · '+Path(a['file']).name)+f'<br>{a["width"]}×{a["height"]}<br>'+esc(a['status'])+'</figcaption></figure>' for a in assets)+'</div>'
 body+='<h2>Вопросы по модели</h2>'
 for q in issues:
  if q['ID'] in p['issue_ids']:body+=f'<div class="question"><b>{q["ID"]}: {esc(q["Тип"])}</b><p>{esc(q["Наблюдение"])}</p><p>{esc(q["Что подтвердить / прислать"])}</p></div>'
 (directory/'index.html').write_text(document(p['title'],body));(directory/'card.json').write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n')
body=f'<h1>Сверка каталога и материалов</h1><p>{TODAY}. 68 моделей · 28 архивов · 88 изображений · 40 видео.</p><p>Это снимок для согласования. Разница может относиться к исполнению или единицам подсчёта. Сайт не менялся. Для ответов используйте зелёные колонки файла <b>02_ВОПРОСЫ_ПРОИЗВОДСТВУ.xlsx</b>.</p><nav><a href="#models">68 моделей</a><a href="#issues">Вопросы</a><a href="#archives">28 архивов</a></nav><h2 id="models">Модели сайта</h2><div class="grid">'
for p in SITE:body+=f'<article><a href="models/{p["uid"]}/index.html"><img loading="lazy" src="{p["preview"]}"><h3>{esc(p["title"])}</h3></a><small>{esc(p["sku"] or "Артикул сайта не задан")}<br>UID {p["uid"]}<br>PDF {esc(", ".join(map(str,p["pdf_pages"])))} · {len(p["images"])} фото</small><p class="tag">{esc(p["binding"])}</p></article>'
body+='</div><h2 id="issues">Вопросы и расхождения</h2>'
for q in issues:
 body+=f'<details id="{q["ID"]}"><summary><b>{q["ID"]}</b> · {esc(q["Тип"])} · {esc(q["Модель"] or q["Источники"])}</summary><p>{esc(q["Наблюдение"])}</p><p><b>Нужно:</b> {esc(q["Что подтвердить / прислать"])}</p><small>{esc(q["Источники"])}</small></details>'
body+='<h2 id="archives">Все архивы</h2>'
for a in ARCHIVES:
 body+=f'<details><summary>{a["id"]} · {esc(a["archive"])} · '+('есть связь с дизайном' if a['models'] else 'нужна привязка')+'</summary><div class="source-grid">'
 for x in source_assets:
  if x['archive']==a['archive']:body+=f'<figure><img loading="lazy" src="{x["preview"]}"><figcaption>{esc(x["id"]+" · "+Path(x["file"]).name)}<br>{x["width"]}×{x["height"]}<br>{esc(x["status"])}</figcaption></figure>'
 body+='</div></details>'
(OUT/'03_ВИЗУАЛЬНАЯ_СВЕРКА.html').write_text(document('Сверка каталога',body))
# Printable short brief: principal conflicts + specific photo and article requests.
brief=f'<h1>Вопросы по моделям, артикулам и фотографиям</h1><p>{TODAY}</p><p>Просьба подтвердить данные в файле 02_ВОПРОСЫ_ПРОИЗВОДСТВУ.xlsx: заполнить зелёные колонки, сохранив UID и ID вопроса. Ниже не утверждённые исправления, а наблюдения по источникам. Присланный ответ не применяется к сайту автоматически.</p>'
for q in issues:
 if q['ID'].startswith(('SKU-','PHOTO-')):continue
 brief+=f'<section class="question"><h3>{q["ID"]} · {esc(q["Тип"])}</h3><p>{esc(q["Модель"] or q["Источники"])}</p><p>{esc(q["Наблюдение"])}</p><p><b>Нужно:</b> {esc(q["Что подтвердить / прислать"])}</p><small>{esc(q["Источники"])}</small></section>'
brief+='<h2>39 моделей: нужны крупные оригиналы</h2><table><tr><th>Артикул PDF</th><th>Модель</th><th>Текущее фото</th></tr>'
for p in SITE:
 if not p['large_cover']:brief+=f'<tr><td>{esc(p["sku"])}</td><td>{esc(p["title"])}<br><small>{p["uid"]}</small></td><td>{p["images"][0]["width"]}×{p["images"][0]["height"]}</td></tr>'
brief+='</table><h2>20 старых карточек: официальные артикулы</h2><table><tr><th>UID</th><th>Модель</th><th>Кандидаты из источников — требуют подтверждения</th></tr>'
for p in SITE:
 if not p['sku']:brief+=f'<tr><td>{p["uid"]}</td><td>{esc(p["title"])}</td><td>{esc(" | ".join(p["candidate_codes"]))}</td></tr>'
brief+='</table>'
(OUT/'02_ВОПРОСЫ_ПРОИЗВОДСТВУ.html').write_text(document('Вопросы производству',brief))
# Internal links in this handoff are all relative. No raw PDF, EXIF or temporary credentials.
counts={'models':len(SITE),'archives':len(ARCHIVES),'images':len(source_assets),'videos':len(videos),'current_gallery_images':sum(len(p['images']) for p in SITE),'missing_photos':sum(not p['large_cover'] for p in SITE),'empty_sku':sum(not p['sku'] for p in SITE),'unmapped_archives':sum(not a['models'] for a in ARCHIVES),'pdf_columns':len(variants),'issues':len(issues),'issue_groups':dict(collections.Counter(q['Тип'] for q in issues)),'created_at':TODAY}
(OUT/'summary.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2)+'\n');(OUT/'registry.json').write_text(json.dumps({'models':SITE,'archives':ARCHIVES,'source_images':source_assets,'videos':videos,'executions':variants,'issues':issues},ensure_ascii=False,indent=2)+'\n')
(OUT/'00_НАЧНИТЕ_ЗДЕСЬ.md').write_text(f'''# Сверка каталога «Волшебник драгоценных подарков»

Снимок: {TODAY}. Сайт и база не изменялись.

## Что отправить команде

Главный файл для ответа — **02_ВОПРОСЫ_ПРОИЗВОДСТВУ.xlsx**. В нём вопросы, недостающие фотографии, 20 старых карточек без sku и таблица исполнений. Заполнять зелёные колонки: верный артикул, ответ, ссылка на фото, кем/когда подтверждено. Сохранить UID и ID вопроса. Прочитать без Excel можно PDF/HTML с тем же названием.

Полный архив папки содержит также визуальные сравнения. Открыть **03_ВИЗУАЛЬНАЯ_СВЕРКА.html**; интернет нужен только для перехода на сам сайт. У каждой модели есть отдельная папка models/UID с карточкой и сравнением.

## Состав и факты

- {counts['models']} моделей сайта, {counts['current_gallery_images']} изображений текущих галерей.
- 68 страниц PDF; {counts['pdf_columns']} колонок исполнений — это не число утверждённых самостоятельных моделей.
- 28 ZIP проверены по CRC; 88 изображений и 40 видео проиндексированы.
- 39 моделей требуют крупных оригиналов для увеличения; у 20 старых карточек поле sku пустое.
- Четыре архива требуют привязки к модели: К1164, К1165, К151ББ111, С151ББ10.
- Сопоставления по дизайну не утверждают автоматически массу, пробу, происхождение камня или правильный код исполнения.

## Файлы

- 01_ПОЛНАЯ_СВЕРКА.xlsx — реестр всех моделей, источники, все изображения, видео, вопросы.
- 02_ВОПРОСЫ_ПРОИЗВОДСТВУ.xlsx — файл для заполнения и возврата.
- 02_ВОПРОСЫ_ПРОИЗВОДСТВУ.pdf / .html — читаемый список вопросов.
- 03_ВИЗУАЛЬНАЯ_СВЕРКА.html — сравнение сайта, PDF-изображений и файлов архивов.
- models/ — по одной карточке на каждый UID.
- tables/ — CSV с UTF-8 BOM для Excel; registry.json — машинный реестр.
- images/ — облегчённые копии для сверки; размеры исходников указаны в таблицах.

Полные ZIP, исходники высокого разрешения и видео здесь не дублируются: эта папка предназначена для удобной передачи. Они сохранены в рабочем проекте. Облегчённые JPG не заменяют оригиналы для публикации.

## Важно при ответе

Разница может означать другое исполнение или разный подсчёт на одно изделие/пару. Не следует выбирать одну цифру автоматически. Наиболее существенные случаи: код серёг у кольца на PDF 41; различия кодов изумрудного комплекта; 7 против 16 камней у «Династии»; варианты с ореолом/без; несколько диаметров у браслетов. Все конкретные значения и вопросы указаны в книге.

Цены, персональные/служебные заметки PDF, исходный PDF целиком, EXIF и временные ключи скачивания не включены. Видео проиндексированы по файлам/заголовкам; содержание и привязка исполнения по видео ещё не подтверждены.

После ответа можно отдельно согласовать исправления сайта. Эта папка сама ничего не импортирует и не меняет.
''')
print(json.dumps(counts,ensure_ascii=False,indent=2))

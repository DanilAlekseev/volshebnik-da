(() => {
  'use strict';
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const iconNames = new Set(['bookmark','bookmark-saved','heart','heart-saved','close']);
  function icon(name) {
    if (!iconNames.has(name)) throw new Error('Unknown interface icon');
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'club-icon club-icon--' + name);
    svg.setAttribute('width', '24'); svg.setAttribute('height', '24');
    svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    use.setAttribute('href', '#club-' + name); svg.append(use); return svg;
  }
  function saveButtonContent(button, active) {
    if(button.classList.contains('favorite-heart')){
      button.replaceChildren(icon(active?'heart-saved':'heart'));
      button.title=active?'Убрать из избранного':'Сохранить в избранное';
      return;
    }
    const label = document.createElement('span'); label.className = 'save-label';
    label.textContent = active ? 'В избранном' : button.classList.contains('save-button') ? 'В избранное' : 'Сохранить в избранное';
    button.replaceChildren(label, icon(active ? 'bookmark-saved' : 'bookmark'));
  }
  const saved = new Set();
  const notes = new Map();
  const products = new Map();
  const productFragments=new Map(),fragmentRequests=new Map();
  const storageKey = 'davolshebnik-selection-v1';
  const productDialog = $('#product-dialog'), inquiryDialog = $('#inquiry-dialog'), zoomDialog = $('#zoom-dialog'), selectionDialog = $('#selection-dialog');
  const panelAnimations=new WeakMap();
  const reduceMotion=()=>matchMedia('(prefers-reduced-motion: reduce)').matches;
  const isPanel=dialog=>dialog.matches('.site-menu,.site-search,.catalog-drawer');
  function panelOffset(dialog){return dialog.classList.contains('site-menu')?'translateX(-32px)':dialog.classList.contains('catalog-drawer')?'translateX(32px)':'translateY(-16px)';}
  function openPanel(dialog){
    const prior=panelAnimations.get(dialog);panelAnimations.delete(dialog);prior?.animation.cancel();dialog.classList.remove('is-closing');
    if(!dialog.open)dialog.showModal();
    if(reduceMotion())return;
    const animation=dialog.animate([{opacity:0,transform:panelOffset(dialog)},{opacity:1,transform:'none'}],{duration:280,easing:'cubic-bezier(.2,.7,.2,1)'});
    panelAnimations.set(dialog,{animation,state:'opening'});
    animation.finished.then(()=>{if(panelAnimations.get(dialog)?.animation===animation)panelAnimations.delete(dialog);}).catch(()=>{});
  }
  function closePanel(dialog){
    if(!dialog.open)return Promise.resolve();
    const prior=panelAnimations.get(dialog);if(prior?.state==='closing')return prior.promise;
    const style=getComputedStyle(dialog),opacity=style.opacity,transform=style.transform;
    panelAnimations.delete(dialog);prior?.animation.cancel();
    if(reduceMotion()){dialog.close();return Promise.resolve();}
    dialog.classList.add('is-closing');
    const animation=dialog.animate([{opacity,transform},{opacity:0,transform:panelOffset(dialog)}],{duration:200,easing:'cubic-bezier(.4,0,.4,1)'});
    const promise=animation.finished.catch(()=>{}).then(()=>{if(panelAnimations.get(dialog)?.animation===animation){panelAnimations.delete(dialog);dialog.classList.remove('is-closing');dialog.close();}});
    panelAnimations.set(dialog,{animation,state:'closing',promise});return promise;
  }
  let previousUrl = '', productHistory = false, toastTimer, mode = 'general', requestUid = '', requestType = 'discuss_gift', requestKey = null, submittedPayload = '', fetchSequence = 0, lastIntent = '';
  try { const stored = JSON.parse(localStorage.getItem(storageKey) || '{}'); if (stored.expires > Date.now() && Array.isArray(stored.uids)) stored.uids.filter(u => typeof u === 'string').slice(0, 20).forEach(u => saved.add(u)); } catch (_) {}
  const persist = () => { try { localStorage.setItem(storageKey, JSON.stringify({uids: [...saved], expires: Date.now() + 30 * 86400000})); } catch (_) {} };
  const toast = text => { const n = $('.toast'); n.textContent = text; n.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => n.hidden = true, 2600); };
  function harvest(root = document) {
    $$('[data-uid][data-title]', root).forEach(n => products.set(n.dataset.uid, {uid: n.dataset.uid, title: n.dataset.title, price: n.dataset.price, url: n.dataset.url, image: n.dataset.image}));
    $$('template[data-product-fragment]',root).forEach(template=>{
      productFragments.set(template.dataset.productFragment,{html:template.innerHTML,inline:true});
    });
    while(productFragments.size>72)productFragments.delete(productFragments.keys().next().value);
  }
  function sync() {
    $$('[data-selection-count]').forEach(n => n.textContent = saved.size);
    $('.selection-link')?.setAttribute('aria-label', saved.size ? 'Открыть избранное, моделей: ' + saved.size : 'Открыть избранное');
    const collectionIcon = $('.selection-link .club-icon use');
    if (collectionIcon) collectionIcon.setAttribute('href', saved.size ? '#club-heart-saved' : '#club-heart');
    $$('[data-save]').forEach(n => { if(n.closest('.selection-row'))return; const active = saved.has(n.dataset.save); n.setAttribute('aria-pressed', String(active)); saveButtonContent(n, active); n.setAttribute('aria-label', (active ? 'Убрать из избранного: ' : 'Сохранить в избранное: ') + (products.get(n.dataset.save)?.title || 'украшение')); });
    $$('[data-selection-item]').forEach(n => n.hidden = !saved.has(n.dataset.selectionItem));
    if ($('[data-selection-empty]')) $('[data-selection-empty]').hidden = saved.size > 0;
    if ($('[data-selection-submit]')) $('[data-selection-submit]').hidden = !saved.size;
    $$('[data-model-note]').forEach(n => { if (notes.has(n.dataset.modelNote)) n.value = notes.get(n.dataset.modelNote); });
  }
  harvest(); sync();
  const allProductsReady = fetch('/api/products/').then(r => {if (!r.ok) throw Error(); return r.json();}).then(data => { data.products.forEach(p => products.set(p.uid, p)); let removed = false; for (const uid of saved) if (!products.has(uid)) {saved.delete(uid); removed = true;} if (removed) persist(); sync(); }).catch(() => {});
  const experience=window.ClubProductExperience;
  experience.mount();
  const backgroundTitle=document.title, backgroundCanonical=$('link[rel=canonical]')?.href;
  let viewer=null, productRequest=null, zoomState=null, zoomSequence=0;
  const zoomImages=new Map();
  const canWarmImages=()=>!navigator.connection?.saveData&&!['slow-2g','2g'].includes(navigator.connection?.effectiveType);
  function zoomSource(photo) {
    const sourceWidth=Number(photo.image?.dataset.sourceWidth)||photo.image?.naturalWidth||0;
    const sourceHeight=Number(photo.image?.dataset.sourceHeight)||photo.image?.naturalHeight||0;
    const aspect=sourceWidth/sourceHeight||.75;
    const width=Math.min(1052,Math.max(1,innerWidth-72)),height=Math.min(innerHeight*.74,innerHeight-150);
    const pixels=Math.max(Math.min(width,height*aspect),Math.min(height,width/aspect))*Math.max(1,devicePixelRatio||1);
    const variant=photo.image?.currentSrc.match(/-(480|900|1440)\.webp(?:$|\?)/);
    const loadedPixels=variant?Math.min(Number(variant[1]),Math.max(sourceWidth,sourceHeight)):Math.max(sourceWidth,sourceHeight);
    if(photo.image?.complete&&photo.image.naturalWidth&&loadedPixels>=pixels&&photo.image.currentSrc)return photo.image.currentSrc;
    return pixels<=900&&photo.medium?photo.medium:pixels<=1440&&photo.large?photo.large:photo.src;
  }
  function readyImage(source,priority='auto') {
    if(zoomImages.has(source))return zoomImages.get(source);
    const image=new Image();image.decoding='async';image.fetchPriority=priority;
    const ready=new Promise((resolve,reject)=>{
      image.onload=()=>{image.decode().then(()=>resolve(image),reject);};
      image.onerror=()=>reject(Error('image'));
      image.src=source;
    }).catch(error=>{zoomImages.delete(source);throw error;});
    zoomImages.set(source,ready);
    if(zoomImages.size>5)zoomImages.delete(zoomImages.keys().next().value);
    return ready;
  }
  const validProductPath = value => {
    try {const url=new URL(value,location.origin);return url.origin===location.origin&&/^\/jewelry\/[a-z0-9-]+\/$/.test(url.pathname)?url.pathname:null;} catch(_){return null;}
  };
  async function productFragment(path,{signal,priority='high'}={}) {
    const cached=productFragments.get(path);
    if(cached&&(cached.inline||cached.expires>Date.now()))return cached.html;
    const pending=fragmentRequests.get(path);
    if(pending&&!pending.signal?.aborted)return pending.promise;
    const request=(async()=>{
      const response=await fetch(path+'?fragment=1',{signal,priority});
      if(!response.ok)throw Error('product');
      const html=await response.text();productFragments.set(path,{html,expires:Date.now()+120000});
      while(productFragments.size>72)productFragments.delete(productFragments.keys().next().value);
      return html;
    })();
    const entry={promise:request,signal};fragmentRequests.set(path,entry);
    try{return await request;}finally{if(fragmentRequests.get(path)===entry)fragmentRequests.delete(path);}
  }
  let productIntentTimer;
  function warmProduct(event) {
    if(!canWarmImages())return;
    const link=event.target.closest('a[data-product-link]');if(!link)return;
    const path=validProductPath(link.href);if(!path)return;
    clearTimeout(productIntentTimer);
    productIntentTimer=setTimeout(()=>{if(fragmentRequests.size<2)productFragment(path,{priority:'low'}).catch(()=>{});},80);
  }
  document.addEventListener('pointerover',warmProduct);
  document.addEventListener('focusin',warmProduct);
  function listing(link) {
    const container=link.closest('[data-rail-track],#catalog-results,[data-selection-rows],.product-grid');
    if(!container)return [];
    const unique=new Map();
    $$('a[data-product-link]',container).forEach(anchor=>{
      const path=validProductPath(anchor.href);if(path&&!unique.has(path))unique.set(path,{path});
    });
    return [...unique.values()];
  }
  function browseControls() {
    if(!viewer)return;
    const index=viewer.pending??viewer.index,total=viewer.items.length,root=$('[data-product-content]');
    const back=$('[data-product-return]',root);if(back){back.href=viewer.origin;const text=$('span',back);if(text)text.textContent=viewer.returnLabel||'К каталогу';}
    const counter=$('[data-product-position]',root);
    if(counter){counter.textContent=(viewer.index+1)+' из '+total;counter.setAttribute('aria-label','Украшение '+(viewer.index+1)+' из '+total);}
    $$('[data-product-step]',root).forEach(anchor=>{
      const item=viewer.items[index+Number(anchor.dataset.productStep)];
      if(item){anchor.href=item.path;anchor.removeAttribute('aria-disabled');anchor.removeAttribute('tabindex');}
      else{anchor.removeAttribute('href');anchor.setAttribute('aria-disabled','true');anchor.tabIndex=-1;}
    });
    root.setAttribute('aria-busy',String(viewer.pending!==null));
  }
  async function showProduct(path,{historyMode='push'}={}) {
    path=validProductPath(path);if(!path)return;
    const sequence=++fetchSequence;productRequest?.abort();productRequest=new AbortController();
    const target=$('[data-product-content]'),wasOpen=productDialog.open;
    const requested=viewer?.items.findIndex(item=>item.path===path);
    if(viewer&&requested>=0){viewer.pending=requested;browseControls();}
    const cached=productFragments.get(path);
    if(!wasOpen&&!(cached&&(cached.inline||cached.expires>Date.now()))){
      const model=[...products.values()].find(p=>p.url===path),shell=document.createElement('div');shell.className='product-pending';
      const heading=document.createElement('h2');heading.textContent=model?.title||'Украшение';
      productDialog.setAttribute('aria-label',heading.textContent);
      const status=document.createElement('p');status.textContent='Открываем карточку…';status.setAttribute('role','status');
      shell.append(heading,status);target.replaceChildren(shell);target.setAttribute('aria-busy','true');productDialog.showModal();
    }
    try{
      const html=await productFragment(path,{signal:productRequest.signal});if(sequence!==fetchSequence)return;
      experience.unmount(target);target.innerHTML=html;
      const h=$('h1',target);if(h){const title=document.createElement('h2');title.textContent=h.textContent;h.replaceWith(title);productDialog.setAttribute('aria-label',$('[data-uid]',target)?.dataset.title||title.textContent);}
      if(viewer){viewer.index=viewer.items.findIndex(item=>item.path===path);viewer.pending=null;}
      harvest(target);sync();experience.mount(target);browseControls();
      const state={product:true,viewer:viewer?{...viewer,pending:null}:null};
      if(historyMode==='push')history.pushState(state,'',path);else if(historyMode==='replace')history.replaceState(state,'',path);
      productHistory=true;if(!productDialog.open)productDialog.showModal();productDialog.scrollTo({top:0,behavior:'instant'});
      const previewLink=$$('a[data-product-link]').find(link=>validProductPath(link.href)===path&&link.querySelector('img')?.complete);
      const poster=previewLink?.querySelector('img'),photo=$('.main-photo',target),image=photo?.querySelector('img');
      if(poster?.naturalWidth&&image&&!image.complete){
        photo.style.backgroundImage='url('+JSON.stringify(poster.currentSrc)+')';photo.style.backgroundSize='contain';photo.style.backgroundPosition='center';photo.style.backgroundRepeat='no-repeat';
        image.style.opacity='0';
        const reveal=()=>{image.style.opacity='';photo.style.backgroundImage='';};
        image.addEventListener('load',reveal,{once:true});
      }
      const heading=$('.detail-copy h2',target);document.title=($('[data-uid]',target)?.dataset.title||heading?.textContent||'Украшение')+' — DaVolshebnik';
      const canonical=$('link[rel=canonical]');if(canonical)canonical.href=location.origin+path;
      if(wasOpen){const button=$('[data-product-step="1"]:not([aria-disabled])',target)||$('[data-product-return]',target);button?.focus({preventScroll:true});}
    }catch(error){
      if(error.name!=='AbortError'&&sequence===fetchSequence){
        if(viewer)viewer.pending=null;browseControls();toast('Не удалось открыть изделие. Ваши пожелания сохранены; попробуйте ещё раз.');
        if(!wasOpen){viewer=null;productHistory=false;if(productDialog.open)productDialog.close();}
      }
    }finally{if(sequence===fetchSequence)target.setAttribute('aria-busy','false');}
  }
  async function openProduct(link) {
    const path=validProductPath(link.href);if(!path)return;
    const items=listing(link);
    if(!viewer||!productDialog.open){
      previousUrl=location.pathname+location.search+location.hash;
      viewer={items:items.length?items:[{path}],index:0,pending:null,origin:previousUrl,scrollY:window.scrollY,returnLabel:link.closest('[data-selection-rows]')?'К избранному':link.closest('[data-rail-track]')?'К подборке':'К каталогу'};
    }else if(items.length&&!viewer.items.some(item=>item.path===path)){viewer.items=items;}
    await showProduct(path,{historyMode:productDialog.open?'replace':'push'});
  }
  function closeDialog(dialog) {
    if(dialog===productDialog&&productHistory){productRequest?.abort();++fetchSequence;history.back();return;}
    if(dialog===productDialog){productRequest?.abort();++fetchSequence;viewer=null;}
    if(isPanel(dialog)){closePanel(dialog);return;}
    dialog.close();
  }
  productDialog.addEventListener('cancel',event=>{event.preventDefault();closeDialog(productDialog);});
  window.addEventListener('popstate',()=>{
    if(history.state?.product&&history.state.viewer){
      viewer=history.state.viewer;viewer.pending=null;showProduct(location.pathname,{historyMode:'none'});return;
    }
    productRequest?.abort();++fetchSequence;
    if(zoomDialog.open)zoomDialog.close();
    const restore=viewer?.scrollY;
    if(productDialog.open){experience.unmount($('[data-product-content]'));productDialog.close();}
    viewer=null;productHistory=false;document.title=backgroundTitle;
    const canonical=$('link[rel=canonical]');if(canonical&&backgroundCanonical)canonical.href=backgroundCanonical;
    if($('#catalog-controls')&&location.pathname==='/catalog/'){
      const desired=new URLSearchParams(location.search);
      const form=$('#catalog-controls');
      if(category!==(desired.get('category')||'')||form.elements.q.value!==(desired.get('q')||'')||form.elements.stone.value!==(desired.get('stone')||'')||form.elements.sort.value!==(desired.get('sort')||'')||form.elements.collection.value!==(desired.get('collection')||'')||Number($('[data-catalog-page]')?.dataset.catalogPage||1)!==Number(desired.get('page')||1))restoreFilters();
    }
    if(restore!==undefined)requestAnimationFrame(()=>window.scrollTo({top:restore,behavior:'instant'}));
  });
  function zoomPhoto(button) {
    const gallery=button.closest('[data-product-gallery]'),controller=experience.gallery(gallery);
    const buttons=$$('.main-photo',gallery),index=Number(button.dataset.photoIndex)||0;
    zoomState={gallery,controller,photos:buttons.map(n=>({src:n.dataset.zoom,medium:n.dataset.zoomMedium,large:n.dataset.zoomLarge,limited:n.dataset.zoomLimited==='true',preview:n.dataset.zoomThumbnail,image:$('img',n),alt:$('img',n)?.alt||'Украшение крупным планом'})),index};
    updateZoom();zoomDialog.showModal();
  }
  async function updateZoom() {
    if(!zoomState)return;
    const state=zoomState,photo=state.photos[state.index],sequence=++zoomSequence;
    const image=$('[data-zoom-image]'),preview=$('[data-zoom-preview]',zoomDialog),stage=$('[data-zoom-stage]'),loading=$('[data-zoom-loading]'),error=$('[data-zoom-error]');
    // Never leave a previous photo under the newly selected photo number.
    image.hidden=true;preview.hidden=true;image.alt=photo.alt;
    $('[data-zoom-resolution-note]').hidden=true;
    stage.setAttribute('aria-busy','true');loading.hidden=false;error.hidden=true;
    const current=photo.image?.complete&&photo.image.naturalWidth?photo.image.currentSrc:photo.preview;
    if(current)readyImage(current).then(decoded=>{
      if(sequence!==zoomSequence||zoomState!==state||image.hidden===false||!error.hidden)return;
      preview.src=decoded.src;preview.hidden=false;
    }).catch(()=>{});
    const navigation=$('[data-zoom-navigation]');navigation.hidden=zoomState.photos.length<2;
    $('[data-zoom-counter]').textContent='Фото '+(zoomState.index+1)+' из '+zoomState.photos.length;
    $$('[data-zoom-step]').forEach(button=>button.disabled=Number(button.dataset.zoomStep)<0?zoomState.index===0:zoomState.index===zoomState.photos.length-1);
    zoomState.controller?.select(zoomState.index,'instant');
    try {
      const decoded=await readyImage(zoomSource(photo),'high');
      if(sequence!==zoomSequence||zoomState!==state)return;
      image.src=decoded.src;await image.decode();
      if(sequence!==zoomSequence||zoomState!==state)return;
      image.style.maxWidth=(decoded.naturalWidth/Math.max(1,devicePixelRatio||1))+'px';
      image.style.maxHeight=(decoded.naturalHeight/Math.max(1,devicePixelRatio||1))+'px';
      image.hidden=false;preview.hidden=true;loading.hidden=true;stage.setAttribute('aria-busy','false');
      $('[data-zoom-resolution-note]').hidden=!photo.limited;
      // Warm only neighbours of the active model, after its selected photo is ready.
      for(const index of canWarmImages()?[state.index-1,state.index+1]:[]){
        const neighbour=state.photos[index];if(neighbour)readyImage(zoomSource(neighbour),'low').catch(()=>{});
      }
    } catch(_) {
      if(sequence!==zoomSequence||zoomState!==state)return;
      image.hidden=true;preview.hidden=true;loading.hidden=true;error.hidden=false;stage.setAttribute('aria-busy','false');
    }
  }
  zoomDialog.addEventListener('close',()=>{++zoomSequence;zoomState=null;});
  // Hover/focus is intent; avoid downloading every full image on page load.
  function warmZoom(event) {
    if(!canWarmImages())return;
    const button=event.target.closest('.main-photo[data-zoom]');if(!button)return;
    readyImage(zoomSource({src:button.dataset.zoom,medium:button.dataset.zoomMedium,large:button.dataset.zoomLarge,image:$('img',button)}),'low').catch(()=>{});
  }
  document.addEventListener('pointerover',warmZoom);
  document.addEventListener('focusin',warmZoom);
  document.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight'].includes(event.key)||event.altKey||event.metaKey||event.ctrlKey||event.target.closest('input,textarea,select,[contenteditable=true]'))return;
    if(zoomDialog.open&&zoomState){event.preventDefault();zoomState.index=Math.max(0,Math.min(zoomState.photos.length-1,zoomState.index+(event.key==='ArrowRight'?1:-1)));updateZoom();return;}
    if(productDialog.open&&viewer&&!inquiryDialog.open&&!selectionDialog.open&&!event.target.closest('[data-product-gallery]')){
      const next=viewer.items[(viewer.pending??viewer.index)+(event.key==='ArrowRight'?1:-1)];if(next){event.preventDefault();showProduct(next.path,{historyMode:'replace'});}
    }
  });
  function fillItems(items) {
    const container = $('[data-inquiry-items]'); container.replaceChildren();
    for (const uid of items) {
      const p = products.get(uid); if (!p) continue;
      const row = document.createElement('div'); row.className = 'inquiry-row';
      const image = document.createElement('img'); image.src = p.image; image.alt = '';
      const copy = document.createElement('div'), title = document.createElement('p'), price = document.createElement('small'), note = document.createElement('input');
      title.textContent = p.title; price.textContent = p.price + ' · Код ' + p.uid;
      note.type = 'text'; note.maxLength = 500; note.placeholder = 'Размер или пожелания'; note.value = notes.get(uid) || ''; note.dataset.inquiryNote = uid; note.setAttribute('aria-label', 'Пожелания: ' + p.title);
      note.addEventListener('input', () => {notes.set(uid, note.value); sync();}); copy.append(title, price, note); row.append(image, copy); container.append(row);
    }
  }
  async function openInquiry(button) {
    if(viewer&&viewer.pending!==null){productRequest?.abort();++fetchSequence;viewer.pending=null;browseControls();if(!productDialog.open){viewer=null;productHistory=false;}}
    await allProductsReady;
    mode = button.dataset.inquire; requestUid = button.dataset.uid || button.closest('[data-uid]')?.dataset.uid || '';
    if (mode === 'selection' && !saved.size) {toast('Сначала сохраните украшение в избранное.'); return;}
    if (mode === 'direct' && !products.has(requestUid)) {toast('Не удалось определить изделие. Обновите страницу.'); return;}
    requestType = button.dataset.requestType || (mode === 'direct' ? 'quote_request' : 'discuss_gift');
    if(requestType==='quote_request'){
      if(button.dataset.quoteBusy==='true')return;
      button.dataset.quoteBusy='true';button.disabled=true;
      try{
        const selected=mode==='direct'?[requestUid]:[...saved];
        const selection={items:selected.map(uid=>({uid,note:notes.get(uid)||''})),source_path:location.pathname};
        const signature=JSON.stringify(selection);let prior=null;
        try{prior=JSON.parse(sessionStorage.getItem('davolshebnik-quote-intent')||'null');}catch(_){}
        const key=prior&&prior.signature===signature?prior.key:crypto.randomUUID();
        try{sessionStorage.setItem('davolshebnik-quote-intent',JSON.stringify({signature,key}));}catch(_){}
        const response=await fetch('/api/quote-drafts/',{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':$('#inquiry-form [name=csrfmiddlewaretoken]').value},body:JSON.stringify({...selection,intent_key:key})});
        const data=await response.json();if(!response.ok)throw Error(data.error||'Не удалось сохранить выбор.');
        location.assign(data.url);
      }catch(error){toast(error.message||'Нет связи. Пожелания остаются в карточке. Попробуйте ещё раз.');}
      finally{button.disabled=false;delete button.dataset.quoteBusy;}
      return;
    }

    const intent = requestType + ':' + mode + ':' + (mode === 'direct' ? requestUid : mode === 'selection' ? [...saved].sort().join(',') : '');
    if (intent !== lastIntent) {requestKey = null; submittedPayload = '';}
    lastIntent = intent;
    const form = $('#inquiry-form'); form.hidden = false; $('[data-form-success]').hidden = true; $('[data-form-error]').hidden = true;
    $('#inquiry-title').textContent = requestType === 'quote_request' ? 'Запросить расчёт' : mode === 'selection' ? 'Обсудить избранное' : 'Обсудить подарок';
    $('.gift-fields').hidden = requestType !== 'discuss_gift';
    if(mode==='general'){form.elements.recipient.value='';form.elements.budget.value='';}
    form.elements.occasion.value = button.dataset.occasion || '';
    fillItems(mode === 'direct' ? [requestUid] : mode === 'selection' ? [...saved] : []);
    if (document.body.dataset.mailOnly === 'true') form.hidden = true;
    inquiryDialog.showModal();
  }
  function renderSelection() {
    const container = $('[data-selection-rows]'); container.replaceChildren();
    if (!saved.size) {const p = document.createElement('p');p.className = 'selection-empty-copy';p.textContent = 'Сохраните понравившиеся украшения из каталога — они появятся здесь.';container.append(p);}
    for (const uid of saved) {
      const p = products.get(uid);if (!p) continue;
      const row = document.createElement('div');row.className = 'selection-row';
      const a = document.createElement('a');a.href = p.url;a.dataset.productLink = '';a.setAttribute('aria-label',p.title);
      const image = document.createElement('img');image.src = p.image;image.alt = '';a.append(image);
      const copy = document.createElement('div'), title = document.createElement('a'), price = document.createElement('p'), note = document.createElement('input');
      title.href = p.url;title.dataset.productLink = '';title.textContent = p.title;price.textContent = p.price + ' · Код ' + p.uid;price.className = 'product-price';
      note.type = 'text';note.maxLength = 500;note.dataset.modelNote = uid;note.value = notes.get(uid) || '';note.placeholder = 'Размер или пожелания';note.setAttribute('aria-label', 'Пожелания: '+p.title);
      copy.append(title,price,note);
      const remove = document.createElement('button');remove.className = 'icon-button';remove.dataset.save = uid;remove.append(icon('close'));remove.setAttribute('aria-label','Убрать из избранного: '+p.title);
      row.append(a,copy,remove);container.append(row);
    }
    $('[data-popup-selection-submit]').hidden = !saved.size;
  }
  document.addEventListener('click', event => {
    const neighbor=event.target.closest('[data-product-step]');
    if(neighbor&&productDialog.open){event.preventDefault();if(neighbor.getAttribute('aria-disabled')!=='true')showProduct(neighbor.href,{historyMode:'replace'});return;}
    const back=event.target.closest('[data-product-return]');if(back&&productDialog.open){event.preventDefault();closeDialog(productDialog);return;}
    if(event.target.closest('[data-zoom-retry]')&&zoomState){updateZoom();return;}
    const zoomStep=event.target.closest('[data-zoom-step]');if(zoomStep&&zoomState){zoomState.index=Math.max(0,Math.min(zoomState.photos.length-1,zoomState.index+Number(zoomStep.dataset.zoomStep)));updateZoom();return;}
    const close = event.target.closest('[data-close-dialog]'); if (close) {event.preventDefault();closeDialog(close.closest('dialog'));return;}
    const selectionLink = event.target.closest('.selection-link'); if (selectionLink && !event.ctrlKey && !event.metaKey && !event.shiftKey) {event.preventDefault();allProductsReady.then(()=>{renderSelection();selectionDialog.showModal();});return;}
    const save = event.target.closest('[data-save]'); if (save) {const uid = save.dataset.save;if (saved.has(uid)) {saved.delete(uid);toast('Украшение убрано из избранного');} else {if(saved.size>=20){toast('В избранном можно сохранить до 20 моделей.');return;}saved.add(uid);toast('Украшение сохранено');} persist();sync();if(selectionDialog.open)renderSelection();return;}
    const help = event.target.closest('[data-size-help]'); if (help) {const uid=help.dataset.sizeHelp;const value=notes.get(uid)||'';if(!value.includes('Нужна помощь с размером'))notes.set(uid,(value ? value+'; ' : '')+'Нужна помощь с размером');sync();toast('Пожелание добавлено к модели');return;}
    const inquire = event.target.closest('[data-inquire]'); if (inquire) {event.preventDefault();openInquiry(inquire);return;}
    const link = event.target.closest('[data-product-link]'); if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey && event.button === 0) {event.preventDefault();openProduct(link);return;}
    const zoom = event.target.closest('[data-zoom]'); if (zoom) zoomPhoto(zoom);
  });
  $$('dialog').forEach(dialog => dialog.addEventListener('click', e => {if (e.target === dialog) {const r = dialog.getBoundingClientRect();if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) closeDialog(dialog);}}));
  $$('dialog').forEach(dialog => dialog.addEventListener('keydown', e => {
    if (e.key !== 'Tab') return;
    const nodes = $$('button,a[href],input:not([type=hidden]),textarea,select,summary,[tabindex]', dialog).filter(n => n.tabIndex >= 0 && !n.disabled && n.getClientRects().length);
    const first = nodes[0], last = nodes[nodes.length - 1];
    if (!first) {e.preventDefault(); return;}
    if (e.shiftKey && document.activeElement === first) {e.preventDefault(); last.focus();}
    else if (!e.shiftKey && document.activeElement === last) {e.preventDefault(); first.focus();}
  }));
  document.addEventListener('input', e => {if (e.target.matches('[data-model-note]')) notes.set(e.target.dataset.modelNote, e.target.value);});
  const siteMenu = $('#navigation');let menuAnimation=null,menuSequence=0;
  async function menuLevel(name,animate=true) {
    const sequence=++menuSequence;menuAnimation?.cancel();
    const nav=$('nav',siteMenu),next=$('[data-menu-level="'+name+'"]',siteMenu),current=$$('[data-menu-level]',siteMenu).find(level=>!level.hidden);
    const canAnimate=animate&&!reduceMotion()&&current!==next;
    if(canAnimate){menuAnimation=nav.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateX(-8px)'}],{duration:90,easing:'ease-out'});await menuAnimation.finished.catch(()=>{});}
    if(sequence!==menuSequence)return;
    $$('[data-menu-level]',siteMenu).forEach(level=>level.hidden=level!==next);
    if(canAnimate)menuAnimation=nav.animate([{opacity:0,transform:'translateX(8px)'},{opacity:1,transform:'none'}],{duration:170,easing:'ease-out'});
    const target=$('button,a',next);target?.focus({preventScroll:true});
  }
  $('.menu-toggle')?.addEventListener('click',()=>{openPanel(siteMenu);$('.menu-toggle').setAttribute('aria-expanded','true');menuLevel('main',false);});
  siteMenu.addEventListener('close',()=>{++menuSequence;menuAnimation?.cancel();$('.menu-toggle').setAttribute('aria-expanded','false');});
  siteMenu.addEventListener('click',event=>{
    const next=event.target.closest('[data-menu-next]');if(next)menuLevel(next.dataset.menuNext);
    if(event.target.closest('[data-menu-back]'))menuLevel('main');
    const link=event.target.closest('a');if(link&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey&&event.button===0){event.preventDefault();closePanel(siteMenu).then(()=>location.assign(link.href));}
  });
  $$('.site-menu,.site-search,.catalog-drawer').forEach(dialog=>{
    dialog.addEventListener('cancel',event=>{event.preventDefault();closePanel(dialog);});
    dialog.addEventListener('close',()=>{panelAnimations.get(dialog)?.animation.cancel();panelAnimations.delete(dialog);dialog.classList.remove('is-closing');});
  });
  document.addEventListener('click',event=>{
    const opener=event.target.closest('[data-open-dialog]');if(opener){const target=document.getElementById(opener.dataset.openDialog);if(target instanceof HTMLDialogElement){openPanel(target);if(target.id==='search-dialog')$('#site-search-input').focus();}}
    if(event.target.closest('[data-reset-catalog]')&&controls){controls.elements.collection.value='';controls.elements.stone.value='';controls.elements.sort.value='';controls.elements.q.value='';}
  });
  $('#inquiry-form').addEventListener('submit', async e => {
    e.preventDefault();const form = e.currentTarget;if (!form.reportValidity()) return;
    const values = new FormData(form);const items = mode === 'direct' ? [requestUid] : mode === 'selection' ? [...saved] : [];
    const body = {mode, request_type:requestType, source_path:location.pathname, items: items.map(uid => ({uid, note: notes.get(uid) || ''})),full_name:values.get('full_name'),email:values.get('email'),message:values.get('message'),consent:values.has('consent'),policy_version:values.get('policy_version'),synthetic:values.has('synthetic'),website:values.get('website'),gift_context:requestType === 'discuss_gift' ? {recipient:values.get('recipient'),occasion:values.get('occasion'),budget:values.get('budget')} : {}};
    const normalized = JSON.stringify(body);if (submittedPayload !== normalized || !requestKey) {requestKey = crypto.randomUUID();submittedPayload = normalized;}
    body.idempotency_key = requestKey;
    const submit = $('button[type=submit]', form), error = $('[data-form-error]');submit.disabled = true;submit.textContent = 'Отправляем…';error.hidden = true;
    try {
      const response = await fetch(form.action, {method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':values.get('csrfmiddlewaretoken')},body:JSON.stringify(body)});
      let data;try {data = await response.json();} catch (_) {throw Error('Не удалось получить ответ. Введённые данные сохранены в форме. Попробуйте ещё раз.');}
      if (!response.ok) throw Error(data.error || 'Не удалось отправить обращение. Попробуйте ещё раз.');
      form.hidden = true;$('[data-form-success]').hidden = false;$('[data-success-text]').textContent = data.synthetic ? 'Тестовое обращение № ' + data.reference + ' сохранено на сервере. Письмо не отправлялось.' : 'Обращение № ' + data.reference + ' сохранено. Мы ответим на указанную почту.';
      form.reset();requestKey = null;submittedPayload = '';
    } catch (err) {error.textContent = err.message;error.hidden = false;}
    finally {submit.disabled = false;submit.textContent = 'Отправить обращение';}
  });
  const controls = $('#catalog-controls');let category = new URLSearchParams(location.search).get('category') || '', controller, catalogSequence=0;
  function filterParams() {const f=new FormData(controls),p=new URLSearchParams();for(const key of ['category','collection','q','sort','stone'])if(f.get(key))p.set(key,String(f.get(key)));return p;}
  async function updateCatalog(push = true, pageNumber = 1) {
    if(!controls)return false;
    const params=filterParams();if(pageNumber>1)params.set('page',String(pageNumber));
    controller?.abort();controller=new AbortController();const sequence=++catalogSequence;
    const results=$('#catalog-results');results.setAttribute('aria-busy','true');
    try {
      const requestParams=new URLSearchParams(params);requestParams.set('fragment','1');
      const response=await fetch('/catalog/?'+requestParams,{signal:controller.signal});if(!response.ok)throw Error();
      const html=await response.text();if(sequence!==catalogSequence)return false;
      experience.unmount(results);results.innerHTML=html;harvest(results);sync();experience.mount(results);
      if(!reduceMotion())results.animate([{opacity:.45},{opacity:1}],{duration:220,easing:'ease-out'});
      if(push)history.pushState({},'', '/catalog/'+(params.size?'?'+params:''));
      category=params.get('category')||'';
      $$('.collection-tile').forEach(tile=>{const active=new URL(tile.href).searchParams.get('collection')===(params.get('collection')||'');tile.classList.toggle('is-active',active);if(active)tile.setAttribute('aria-current','page');else tile.removeAttribute('aria-current');});
      return true;
    }catch(error){if(error.name!=='AbortError')toast('Не удалось обновить каталог. Условия сохранены, попробуйте ещё раз.');return false;}
    finally{if(sequence===catalogSequence)results.removeAttribute('aria-busy');}
  }
  function restoreFilters() {const p=new URLSearchParams(location.search);for(const key of ['category','collection','q','sort','stone'])controls.elements[key].value=p.get(key)||'';category=p.get('category')||'';updateCatalog(false,Number(p.get('page'))||1);}
  controls?.addEventListener('submit',async event=>{event.preventDefault();const button=controls.querySelector('[type=submit]');button.disabled=true;try{if(await updateCatalog())await closePanel($('#catalog-filter-dialog'));}finally{button.disabled=false;}});
  window.addEventListener('storage', e => {if(e.key === storageKey){try {const d = JSON.parse(e.newValue || '{}');saved.clear();if(d.expires > Date.now()) d.uids.forEach(uid => saved.add(uid));sync();} catch(_) {}}});
})();

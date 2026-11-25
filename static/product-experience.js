(() => {
  'use strict';
  const galleries = new WeakMap(), rails = new WeakMap(), photoMemory = new Map(), framing = new WeakMap(), surfaces = new WeakMap();
  const all = (root, selector) => [...(root.matches?.(selector) ? [root] : []), ...root.querySelectorAll(selector)];
  const motion = () => matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  function drag(track, onStart = () => {}, enabled = () => true) {
    let start = null, suppressUntil = 0;
    const finish = () => {
      if (!start) return;
      if (start.moved) { suppressUntil = performance.now() + 250; try { track.releasePointerCapture(start.id); } catch (_) {} }
      start = null; track.classList.remove('is-dragging');
    };
    track.addEventListener('dragstart', event => event.preventDefault());
    track.addEventListener('pointerdown', event => {
      if (!enabled() || event.pointerType !== 'mouse' || event.button !== 0) return;
      const control = event.target.closest('button,input,textarea,select');
      if (control && !control.classList.contains('main-photo')) return;
      start = {id:event.pointerId, x:event.clientX, y:event.clientY, left:track.scrollLeft, moved:false};
    });
    track.addEventListener('pointermove', event => {
      if (!start || start.id !== event.pointerId) return;
      const dx = event.clientX-start.x, dy=event.clientY-start.y;
      if (!start.moved && Math.abs(dx)>7 && Math.abs(dx)>Math.abs(dy)) {
        start.moved=true; onStart(); track.classList.add('is-dragging'); track.setPointerCapture(event.pointerId); track.focus({preventScroll:true});
      }
      if (start.moved) { event.preventDefault(); track.scrollLeft=start.left-dx; }
    });
    track.addEventListener('pointerup', finish); track.addEventListener('pointercancel', finish);
    track.addEventListener('lostpointercapture', finish);
    track.addEventListener('click', event => { if (performance.now()<suppressUntil) { event.preventDefault(); event.stopImmediatePropagation(); } }, true);
  }
  // Display-only framing of neutral-background product photos; original files stay intact.
  function frameImage(image) {
    if(image.hasAttribute('data-worn-photo'))return;
    if (!image.complete || !image.naturalWidth) return;
    if (!framing.has(image)) {
      let bounds=null;
      try {
        const size=96,canvas=document.createElement('canvas');canvas.width=canvas.height=size;
        const context=canvas.getContext('2d',{willReadFrequently:true});context.drawImage(image,0,0,size,size);
        const pixels=context.getImageData(0,0,size,size).data;
        const white=(x,y)=>{const i=(y*size+x)*4;return pixels[i+3]<30 || Math.min(pixels[i],pixels[i+1],pixels[i+2])>244;};
        if ([[2,2],[93,2],[2,93],[93,93]].every(([x,y])=>white(x,y))) {
          let minX=size,minY=size,maxX=0,maxY=0,total=0;
          for(let y=0;y<size;y++)for(let x=0;x<size;x++){
            const i=(y*size+x)*4;
            if(pixels[i+3]>40&&Math.min(pixels[i],pixels[i+1],pixels[i+2])<242){minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);total++;}
          }
          if(total>25)bounds={left:(Math.max(0,minX-3)/size-.5),right:(Math.min(size,maxX+4)/size-.5),top:(Math.max(0,minY-3)/size-.5),bottom:(Math.min(size,maxY+4)/size-.5)};
        }
      } catch (_) { /* Unsupported/remote images retain their original framing. */ }
      framing.set(image,bounds);
    }
    const bounds=framing.get(image);
    const frameWidth=image.clientWidth,frameHeight=image.clientHeight,frameRatio=frameWidth&&frameHeight?frameWidth/frameHeight:1,photoRatio=image.naturalWidth/image.naturalHeight;
    if(!frameWidth||!frameHeight)return;
    const xFactor=Math.min(1,photoRatio/frameRatio),yFactor=Math.min(1,frameRatio/photoRatio);
    let desired=1;
    if(bounds){
      const extent=Math.max((bounds.right-bounds.left)*xFactor,(bounds.bottom-bounds.top)*yFactor);
      const edge=Math.max(Math.abs(bounds.left*xFactor),Math.abs(bounds.right*xFactor),Math.abs(bounds.top*yFactor),Math.abs(bounds.bottom*yFactor));
      desired=Math.max(1,Math.min(1.65,.82/extent,.46/edge));
    }
    const sourceWidth=Number(image.dataset.sourceWidth)||image.naturalWidth,sourceHeight=Number(image.dataset.sourceHeight)||image.naturalHeight;
    const density=Math.max(1,devicePixelRatio||1);
    const qualityLimit=Math.min(sourceWidth/(frameWidth*xFactor*density),sourceHeight/(frameHeight*yFactor*density));
    const scale=Math.max(.1,Math.min(desired,qualityLimit));
    image.style.setProperty('--product-image-scale',scale.toFixed(3));
    if(image.srcset)image.sizes=Math.ceil(frameWidth*scale)+'px';
  }
  function gallery(element) {
    if (galleries.has(element)) return;
    const track=element.querySelector('[data-gallery-track]'), slides=[...element.querySelectorAll('[data-gallery-slide]')];
    if (!track || !slides.length) return;
    const thumbs=[...element.querySelectorAll('[data-gallery-go]')], steps=[...element.querySelectorAll('[data-gallery-step]')];
    const counter=element.querySelector('[data-gallery-counter]');
    const uid=element.closest('[data-uid]')?.dataset.uid;
    const desktop=matchMedia('(min-width:1001px)'), dialog=element.closest('.product-dialog');
    const scroller=dialog||window, copy=element.closest('.product-detail')?.querySelector('.detail-copy');
    const vertical=()=>desktop.matches&&element.hasAttribute('data-gallery-stacked');
    let index=photoMemory.get(uid)||0, command=null, commandUntil=0, width=0, frame=0;
    const update = value => {
      index=Math.max(0,Math.min(slides.length-1,value));if(uid)photoMemory.set(uid,index);
      slides.forEach((slide,i)=>{slide.setAttribute('aria-hidden',String(!vertical()&&i!==index));slide.querySelector('.main-photo').tabIndex=vertical()||i===index?0:-1;});
      thumbs.forEach((button,i)=>{button.classList.toggle('active',i===index);button.setAttribute('aria-pressed',String(i===index));});
      steps.forEach(button=>button.disabled=Number(button.dataset.galleryStep)<0?index===0:index===slides.length-1);
      if (counter) counter.textContent='Фото '+(index+1)+' из '+slides.length;
    };
    const select = (value, behavior=motion()) => {
      update(value); command=index; commandUntil=performance.now()+850;
      if(vertical()) {
        const top=slides[index].getBoundingClientRect().top;
        const offset=dialog?dialog.getBoundingClientRect().top+84:112;
        scroller.scrollBy({top:top-offset,behavior});
      } else track.scrollTo({left:index*track.clientWidth,behavior});
    };
    track.addEventListener('scroll',()=>{
      cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{
        if (vertical() || !track.clientWidth) return;
        if (command!==null && performance.now()<commandUntil && Math.abs(track.scrollLeft-command*track.clientWidth)>2) return;
        command=null;update(Math.round(track.scrollLeft/track.clientWidth));
      });
    },{passive:true});
    element.addEventListener('click',event=>{
      const to=event.target.closest('[data-gallery-go]'),step=event.target.closest('[data-gallery-step]');
      if (to) select(Number(to.dataset.galleryGo)); else if (step) select(index+Number(step.dataset.galleryStep));
    });
    element.addEventListener('keydown',event=>{
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key) || slides.length<2) return;
      event.preventDefault();event.stopPropagation();track.focus({preventScroll:true});
      select(event.key==='Home'?0:event.key==='End'?slides.length-1:index+(event.key==='ArrowRight'?1:-1));
    });
    drag(track,()=>{command=null;},()=>!vertical());
    const updateVertical=()=>{
      if(!vertical())return;
      const top=dialog?dialog.getBoundingClientRect().top+84:112;
      const bottom=dialog?dialog.getBoundingClientRect().bottom:innerHeight;
      const center=(top+bottom)/2;
      let closest=0,distance=Infinity;
      slides.forEach((slide,i)=>{const r=slide.getBoundingClientRect(),d=Math.abs((r.top+r.bottom)/2-center);if(d<distance){closest=i;distance=d;}});
      update(closest);
    };
    let scrollFrame=0;
    const onVerticalScroll=()=>{cancelAnimationFrame(scrollFrame);scrollFrame=requestAnimationFrame(updateVertical);};
    scroller.addEventListener('scroll',onVerticalScroll,{passive:true});
    const layout=()=>{
      if(copy)copy.style.setProperty('--product-copy-top',dialog?'84px':'112px');
      // A tall information column must not release before the final photo reaches
      // the bottom of the viewport. Its remaining text then scrolls naturally.
      const viewport=dialog?dialog.clientHeight:innerHeight,top=dialog?84:112;
      const tail=vertical()&&copy&&viewport>0?Math.max(0,copy.offsetHeight-(viewport-top-24)):0;
      element.style.setProperty('--gallery-tail-space',tail+'px');
      if(!vertical()&&Math.abs(track.clientWidth-width)>1){width=track.clientWidth;command=null;track.scrollTo({left:index*width,behavior:'instant'});}
      slides.forEach(slide=>frameImage(slide.querySelector('img')));
    };
    const modeChanged=()=>{width=0;update(index);layout();};
    desktop.addEventListener('change',modeChanged);
    window.addEventListener('resize',layout,{passive:true});
    const observer=new ResizeObserver(()=>{
      layout();
    });observer.observe(track);if(copy)observer.observe(copy);update(index);layout();
    galleries.set(element,{select,get index(){return index;},slides,track,destroy(){observer.disconnect();cancelAnimationFrame(frame);cancelAnimationFrame(scrollFrame);scroller.removeEventListener('scroll',onVerticalScroll);desktop.removeEventListener('change',modeChanged);window.removeEventListener('resize',layout);}});
  }
  function rail(element) {
    if (rails.has(element)) return;
    const track=element.querySelector('[data-rail-track]'),controls=element.querySelector('[data-rail-controls]');
    if (!track) return;
    const steps=[...element.querySelectorAll('[data-rail-step]')];
    const update=()=>{
      const overflow=track.scrollWidth>track.clientWidth+2;if(controls)controls.hidden=!overflow;
      steps.forEach(button=>button.disabled=Number(button.dataset.railStep)<0?track.scrollLeft<2:track.scrollLeft+track.clientWidth>=track.scrollWidth-2);
    };
    const move=direction=>{
      const card=track.querySelector('.product-card');if(!card)return;
      const gap=parseFloat(getComputedStyle(track).columnGap)||0;
      track.scrollBy({left:direction*(card.getBoundingClientRect().width+gap),behavior:motion()});
    };
    steps.forEach(button=>button.addEventListener('click',()=>move(Number(button.dataset.railStep))));
    track.addEventListener('keydown',event=>{if(event.target===track&&['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();move(event.key==='ArrowRight'?1:-1);}});
    track.addEventListener('scroll',update,{passive:true});drag(track);
    const observer=new ResizeObserver(update);observer.observe(track);update();rails.set(element,{destroy:()=>observer.disconnect()});
  }
  // Alternate across columns only; every row repeats the same gradient directions.
  function surface(grid) {
    if(surfaces.has(grid)){surfaces.get(grid).update();return;}
    let frame=0;
    const update=()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{
      const origin=grid.getBoundingClientRect();
      const cards=[...grid.querySelectorAll(':scope>.product-card')].map(card=>({card,rect:card.getBoundingClientRect()}));
      const tones=cards.map(({card,rect})=>{const col=Math.round((rect.left-origin.left)/rect.width);return{card,tone:col%2?'reverse':'forward'};});
      tones.forEach(({card,tone})=>card.dataset.surfaceTone=tone);
    });};
    const observer=new ResizeObserver(update);observer.observe(grid);update();
    surfaces.set(grid,{update,destroy:()=>{observer.disconnect();cancelAnimationFrame(frame);}});
  }
  function cards(root) {
    all(root,'.catalog-editorial-grid').forEach(surface);
    root.querySelectorAll('.main-photo>img,.product-image>img,.card-photo-stage>img,[data-card-alternate]').forEach(image=>{framingObserver.observe(image);frameImage(image);if(!image.complete)image.addEventListener('load',()=>frameImage(image),{once:true});});
    root.querySelectorAll('[data-card-alternate]').forEach(image=>{
      if(image.dataset.alternateReady)return;image.dataset.alternateReady='true';
      const loaded=()=>{if(image.naturalWidth)image.closest('.product-image').classList.add('has-alternate');};
      if(image.complete)loaded();else image.addEventListener('load',loaded,{once:true});
    });
    root.querySelectorAll('[data-rail-track] img,[data-gallery-track] img').forEach(image=>image.draggable=false);
  }
  const framingObserver=new ResizeObserver(entries=>entries.forEach(entry=>frameImage(entry.target)));
  const mount=(root=document)=>{all(root,'[data-product-gallery]').forEach(gallery);all(root,'[data-product-rail]').forEach(rail);cards(root);};
  const unmount=root=>{all(root,'.catalog-editorial-grid').forEach(grid=>{surfaces.get(grid)?.destroy();surfaces.delete(grid);});root.querySelectorAll('.main-photo>img,.product-image>img,.card-photo-stage>img,[data-card-alternate]').forEach(image=>framingObserver.unobserve(image));all(root,'[data-product-gallery]').forEach(n=>{galleries.get(n)?.destroy();galleries.delete(n);});all(root,'[data-product-rail]').forEach(n=>{rails.get(n)?.destroy();rails.delete(n);});};
  window.ClubProductExperience={mount,unmount,motion,gallery:element=>galleries.get(element)};
})();

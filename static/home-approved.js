(()=>{'use strict';
 const tabs=[...document.querySelectorAll('[data-scene-tab]')];if(!tabs.length)return;
 const panels=tabs.map(t=>document.getElementById(t.getAttribute('aria-controls'))),motion=document.querySelector('[data-scene-motion]'),preference=matchMedia('(prefers-reduced-motion:reduce)'),dialog=document.querySelector('[data-scene-dialog]'),large=document.querySelector('[data-scene-dialog-image]');
 let active=2,interacted=false,visible=false,opener=null;
 const moving=()=>interacted&&visible&&!document.hidden&&!preference.matches&&motion.value==='auto';
 function source(image,animate){const next=image.dataset[animate?'clip':'still'];if(next&&image.getAttribute('src')!==next)image.src=next;image.dataset.playing=String(Boolean(animate));}
 function refresh(){panels.forEach((p,i)=>source(p.querySelector('[data-scene-image]'),moving()&&i===active&&!dialog.open));if(large.dataset.still)source(large,moving()&&dialog.open);}
 function choose(tab,focus=false){active=tabs.indexOf(tab);interacted=true;tabs.forEach((t,i)=>{const on=i===active;t.setAttribute('aria-selected',String(on));t.tabIndex=on?0:-1;panels[i].hidden=!on;});if(focus)tab.focus();refresh();}
 tabs.forEach((tab,index)=>{tab.addEventListener('click',()=>choose(tab));tab.addEventListener('keydown',event=>{let next=index;if(event.key==='ArrowRight')next=(index+1)%tabs.length;else if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=tabs.length-1;else return;event.preventDefault();choose(tabs[next],true);});});
 panels.forEach(p=>{const trigger=p.querySelector('[data-open-scene]');trigger.addEventListener('pointerenter',e=>{if(e.pointerType==='mouse'){interacted=true;refresh();}});trigger.addEventListener('click',()=>{interacted=true;opener=trigger;const image=p.querySelector('[data-scene-image]'),action=p.querySelector('.scene-copy .home-button');large.dataset.still=image.dataset.still;large.dataset.clip=image.dataset.clip;large.alt=image.alt;document.getElementById('scene-dialog-heading').textContent=p.querySelector('h3').textContent;document.querySelector('[data-scene-dialog-text]').textContent=p.querySelector('.scene-copy p').textContent;const link=document.querySelector('[data-scene-dialog-action]');link.textContent=action.textContent;link.href=action.getAttribute('href');dialog.showModal();refresh();dialog.querySelector('[data-scene-close]').focus();});});
 dialog.querySelector('[data-scene-close]').addEventListener('click',()=>dialog.close());
 dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});
 dialog.querySelector('[data-scene-dialog-action]').addEventListener('click',()=>dialog.close());dialog.addEventListener('close',()=>{refresh();opener?.focus({preventScroll:true});});
 motion.addEventListener('change',refresh);preference.addEventListener('change',refresh);document.addEventListener('visibilitychange',refresh);
 new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;refresh();},{threshold:.05}).observe(document.querySelector('#living-showcase'));
 refresh();
})();

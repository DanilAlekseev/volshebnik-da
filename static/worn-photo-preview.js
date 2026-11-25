(()=>{
  const study=document.querySelector('[data-photo-study]');if(!study)return;
  study.querySelectorAll('[data-look-choice]').forEach(button=>button.addEventListener('click',()=>{
    study.dataset.selectedLook=button.dataset.lookChoice;
    study.querySelectorAll('[data-look-choice]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
  }));
  study.querySelectorAll('[data-worn-toggle]').forEach(button=>{
    const card=button.closest('.study-demo');
    button.addEventListener('pointerenter',()=>{if(matchMedia('(hover:hover)').matches)card.classList.add('is-worn');});
    button.addEventListener('pointerleave',()=>{if(button.getAttribute('aria-pressed')!=='true')card.classList.remove('is-worn');});
    button.addEventListener('click',()=>{
    const active=button.getAttribute('aria-pressed')!=='true';
    card.classList.toggle('is-worn',active);
    button.setAttribute('aria-pressed',String(active));
    button.querySelector('[data-worn-hint]').textContent=active?'Вернуться к предметному фото':'Посмотреть на человеке';
    });
  });
})();

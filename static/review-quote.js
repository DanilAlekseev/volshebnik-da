(()=>{
  if(document.querySelector('[data-quote-receipt]')){try{sessionStorage.removeItem('davolshebnik-quote-intent');}catch(_){}return;}
  const form=document.querySelector('[data-quote-review-form]');if(!form)return;
  form.addEventListener('submit',async event=>{
    event.preventDefault();if(!form.reportValidity())return;
    const button=form.querySelector('[type=submit]'),error=form.querySelector('[data-quote-error]');button.disabled=true;error.hidden=true;
    try{
      const response=await fetch(location.pathname,{method:'POST',headers:{'Accept':'application/json'},body:new FormData(form)});
      const data=await response.json();if(!response.ok)throw Error(data.error||'Проверьте введённые данные.');
      location.assign(data.url);
    }catch(exc){error.textContent=exc.message==='Failed to fetch'?'Не удалось получить ответ. Введённые данные сохранены. Повторите отправку — дубль не появится.':exc.message;error.hidden=false;button.disabled=false;}
  });
})();

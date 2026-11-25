async page => {
 const base='http://127.0.0.1:18164';const errors=[];page.on('pageerror',e=>errors.push(e.message));const checks=[];await page.goto(base+'/');await page.evaluate(()=>localStorage.removeItem('davolshebnik-selection-v1'));
 for (const width of [390,768,1440]) {
  await page.setViewportSize({width,height:900});
  for(const path of ['/','/catalog/','/jewelry/rings-836580342752/','/personalization/','/account/login/','/help/','/terms/','/documents/']) {
   const r=await page.goto(base+path);if(r.status()!==200)throw Error(path+' HTTP '+r.status());await page.evaluate(()=>document.fonts.ready);
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);if(overflow)throw Error('Overflow '+width+' '+path);
   if(['/','/personalization/','/account/login/'].includes(path))await page.screenshot({path:'docs/evidence-2026-11-16/'+(path==='/'?'home':path==='/account/login/'?'account-login':path.split('/')[1])+'-'+width+'.png',fullPage:true});
   checks.push(width+' '+path);
  }
 }
 await page.setViewportSize({width:390,height:844});await page.goto(base+'/');
 await page.locator('[data-occasion="Поблагодарить"]').click();await page.locator('#inquiry-dialog').waitFor({state:'visible'});
 if(await page.locator('[name=occasion]').inputValue()!=='Поблагодарить')throw Error('Occasion not set');
 await page.keyboard.press('Escape');await page.locator('.hero [data-inquire]').click();
 if(await page.locator('[name=occasion]').inputValue()!=='')throw Error('Occasion not reset');await page.keyboard.press('Escape');
 for(const scenario of ['general','quote','discuss','selection']) {
  await page.goto(base+(scenario==='general'?'/':'/jewelry/rings-836580342752/'));
  if(scenario==='general')await page.locator('.hero [data-inquire]').click();
  if(scenario==='quote') {await page.locator('[data-size-help]').click();await page.locator('main [data-inquire][data-request-type]').count();await page.locator('main [data-inquire]:not([data-request-type])').click();}
  if(scenario==='discuss')await page.locator('main [data-request-type=discuss_gift]').click();
  if(scenario==='selection') {await page.locator('main [data-save]').click();await page.goto(base+'/jewelry/earrings-146499419572/');await page.locator('main [data-save]').click();await page.locator('.selection-link').click();await page.locator('[data-popup-selection-submit]').click();}
  const form=page.locator('#inquiry-form');await form.locator('[name=full_name]').fill('Проверка '+scenario);await form.locator('[name=email]').fill('flow-'+scenario+'@example.com');await form.locator('[name=message]').fill('Синтетическая проверка '+scenario);await form.locator('[name=consent]').check();await form.locator('[name=synthetic]').check();
  const req=page.waitForRequest(r=>r.url().endsWith('/api/inquiries/')&&r.method()==='POST');await form.locator('[type=submit]').click();const sent=(await req).postDataJSON();await page.locator('[data-form-success]').waitFor({state:'visible'});
  if(sent.request_type!==(scenario==='quote'?'quote_request':'discuss_gift'))throw Error('Request type '+scenario);
  if(scenario==='selection'&&sent.items.length!==2)throw Error('Selection lost');if(['quote','discuss'].includes(scenario)&&sent.items[0].uid!=='836580342752')throw Error('UID lost');
  checks.push('form '+scenario);
 }
 if(errors.length)throw Error(errors.join(';'));
 return {passed:checks.length,checks,browserErrors:errors};
}

async page => {
 const checks=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
 for(const width of [390,768,1440]) {
  await page.setViewportSize({width,height:900});
  for(const path of ['/','/catalog/?stone=emerald','/personalization/','/account/login/']) {
   const response=await page.goto('https://davolshebnik.ru'+path);if(response.status()!==200)throw Error('HTTP '+response.status());
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error('Overflow '+width+' '+path);
   if(await page.locator('.preview-bar').count())throw Error('Preview flag on production');
   checks.push(width+' '+path);
  }
 }
 await page.goto('https://davolshebnik.ru/');await page.setViewportSize({width:390,height:844});await page.locator('.menu-toggle').click();await page.locator('#navigation a[href="/account/"]').click();await page.waitForURL('https://davolshebnik.ru/account/login/');checks.push('public mobile cabinet navigation');
 await page.screenshot({path:'docs/evidence-2026-11-16/published-login-390.png',fullPage:true});
 if(errors.length)throw Error(errors.join(';'));return {checks,browserErrors:errors};
}

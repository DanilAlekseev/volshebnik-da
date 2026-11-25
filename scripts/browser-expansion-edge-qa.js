async page => {
 const base='http://127.0.0.1:18164', checks=[];await page.setViewportSize({width:390,height:844});
 await page.goto(base+'/catalog/?category=rings&stone=emerald');
 if(!(await page.locator('.result-count').innerText()).includes('1'))throw Error('Combined filters');
 await page.locator('[data-product-link]').first().click();await page.locator('#product-dialog').waitFor({state:'visible'});
 await page.keyboard.press('Escape');await page.locator('#product-dialog').waitFor({state:'hidden'});
 if(!page.url().includes('stone=emerald')||!page.url().includes('category=rings'))throw Error('Filter return');checks.push('combined filter and popup return');
 await page.goto(base+'/?item=unknown');if(!(await page.locator('main').innerText()).includes('каталог'))throw Error('Unknown UID fallback');checks.push('unknown UID fallback');
 await page.goto(base+'/');await page.locator('.hero [data-inquire]').click();
 const form=page.locator('#inquiry-form');await form.locator('[name=full_name]').fill('Проверка повтора');await form.locator('[name=email]').fill('retry@example.com');await form.locator('[name=message]').fill('Текст должен сохраниться после сбоя');await form.locator('[name=consent]').check();await form.locator('[name=synthetic]').check();
 await page.keyboard.press('Tab');if(!await page.evaluate(()=>document.activeElement.closest('#inquiry-dialog')!==null))throw Error('Dialog focus escaped');checks.push('dialog keyboard focus');
 let first=true, committed=null;
 await page.route('**/api/inquiries/',async route=>{if(first){first=false;const response=await route.fetch();committed=await response.json();await route.abort();}else await route.continue();});
 await form.locator('[type=submit]').click();await page.locator('[data-form-error]').waitFor({state:'visible'});
 if(await form.locator('[name=message]').inputValue()!=='Текст должен сохраниться после сбоя')throw Error('Input lost');checks.push('network failure retains input');
 const repeated=page.waitForResponse(r=>r.url().endsWith('/api/inquiries/')&&r.request().method()==='POST');await form.locator('[type=submit]').click();const response=await repeated;const body=await response.json();
 if(response.status()!==200||body.reference!==committed.reference)throw Error('Duplicate on retry');await page.locator('[data-form-success]').waitFor({state:'visible'});checks.push('retry returns original stored inquiry');await page.unroute('**/api/inquiries/');
 await page.goto(base+'/account/login/');await page.locator('main [name=email]').fill('self-service@example.com');await page.locator('main button').click();
 if(!(await page.locator('main').innerText()).includes('Проверьте почту'))throw Error('Self service login');if((await page.locator('main').innerText()).includes('#key='))throw Error('Public secret leak');checks.push('self-service login generic confirmation');
 return {checks};
}

async page => {
  const results = [], errors = [], external = [];
  const base = 'http://127.0.0.1:18161';
  const assert = (value, message) => {if (!value) throw new Error(message); results.push(message);};
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', request => {if (!request.url().startsWith(base)) external.push(request.url());});
  await page.goto(base + '/');
  await page.evaluate(() => localStorage.removeItem('davolshebnik-selection-v1'));
  await page.reload();
  for (const width of [320,390,640,960,1280,1440]) {
    await page.setViewportSize({width,height:900});
    await page.evaluate(async () => {await document.fonts.ready;});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'home: no overflow at ' + width);
    if (width === 390 || width === 1440) await page.screenshot({path:'test-results/home-' + width + '.png',fullPage:true});
  }
  await page.goto(base + '/catalog/');
  await page.waitForFunction(() => document.querySelectorAll('.product-card').length === 20);
  for (const width of [320,390,640,960,1280,1440]) {
    await page.setViewportSize({width,height:900});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'catalog: no overflow at ' + width);
  }
  await page.getByRole('button',{name:/Серьги 7/}).click();
  await page.waitForFunction(() => document.querySelectorAll('.product-card').length === 7);
  await page.getByRole('searchbox').fill('изумруд');
  await page.waitForFunction(() => document.querySelectorAll('.product-card').length === 1);
  assert((await page.locator('.product-card').getAttribute('data-uid')) === '146499419572', 'search combines with category across the whole catalog');
  await page.getByRole('button',{name:/Все украшения 20/}).click();
  await page.waitForFunction(() => document.querySelectorAll('.product-card').length === 20);
  await page.getByRole('combobox').selectOption('asc');
  await page.waitForFunction(() => document.querySelectorAll('.product-card')[1]?.dataset.uid === '960756491822');
  assert((await page.locator('.product-card').first().getAttribute('data-uid')) === '921477712992','price sort starts with the lowest known price');
  await page.goto(base + '/catalog/');
  const a = page.locator('.product-card[data-uid="921477712992"]');
  const b = page.locator('.product-card[data-uid="836580342752"]');
  await a.locator('[data-save]').click();
  await b.locator('a[data-product-link]').first().click();
  await page.locator('#product-dialog').waitFor({state:'visible'});
  await page.locator('#product-dialog [data-model-note]').fill('Размер 17, синтетическая проверка');
  await page.locator('#product-dialog [data-zoom]').click();
  await page.keyboard.press('Escape');
  assert(await page.locator('#product-dialog').isVisible() && !await page.locator('#zoom-dialog').isVisible(),'Escape closes zoom and retains the product');
  await page.locator('#product-dialog [data-inquire="direct"]').click();
  await page.locator('#inquiry-dialog').waitFor({state:'visible'});
  assert(await page.locator('.inquiry-row').count() === 1,'direct inquiry contains one product');
  assert((await page.locator('[data-inquiry-note]').getAttribute('data-inquiry-note')) === '836580342752','direct inquiry uses product B, not saved product A');
  await page.setViewportSize({width:390,height:844});
  assert(await page.locator('#inquiry-dialog').evaluate(el => el.getBoundingClientRect().width) === 390,'mobile inquiry uses full width');
  for (const width of [320,390,640,960,1440]) {
    await page.setViewportSize({width,height:844});
    assert(await page.locator('#inquiry-dialog').evaluate(el => el.scrollWidth <= el.clientWidth),'inquiry: no internal overflow at ' + width);
  }
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:'test-results/direct-inquiry-390.png',animations:'disabled'});
  const form = page.locator('#inquiry-form');
  await form.locator('[name=full_name]').fill('Синтетический тест MVP');
  await form.locator('[name=email]').fill('mvp-direct@example.com');
  await form.locator('[name=consent]').check();
  await form.locator('[name=synthetic]').check();
  // Simulate a response lost after successful server save; retry must not duplicate.
  await page.route('**/api/inquiries/', async route => {await route.fetch(); await route.abort();}, {times:1});
  await form.getByRole('button',{name:'Отправить обращение'}).click();
  await page.locator('[data-form-error]').waitFor({state:'visible'});
  assert(await form.locator('[name=email]').inputValue() === 'mvp-direct@example.com','failed response preserves form input');
  await form.getByRole('button',{name:'Отправить обращение'}).click();
  await page.locator('[data-form-success]').waitFor({state:'visible'});
  assert((await page.locator('[data-success-text]').innerText()).includes('сохранено'),'retry confirms saved synthetic inquiry');
  await page.locator('#inquiry-dialog .dialog-close').click();
  assert(await page.locator('[data-selection-count]').first().innerText() === '1','direct inquiry preserves saved selection');
  await page.locator('#product-dialog .dialog-close').click();
  await page.waitForURL('**/catalog/');
  await page.goto(base + '/selection/');
  await page.waitForURL('**/selection/');
  assert(await page.locator('[data-selection-item]:visible').count() === 1,'selection survives page navigation and shows only saved model A');
  await page.locator('[data-selection-submit]').click();
  assert((await page.locator('[data-inquiry-note]').getAttribute('data-inquiry-note')) === '921477712992','selection inquiry uses saved model A');
  await form.locator('[name=full_name]').fill('Синтетический тест подборки');
  await form.locator('[name=email]').fill('mvp-selection@example.com');
  await form.locator('[name=consent]').check();await form.locator('[name=synthetic]').check();
  await form.getByRole('button',{name:'Отправить обращение'}).click();await page.locator('[data-form-success]').waitFor({state:'visible'});
  await page.locator('#inquiry-dialog .dialog-close').click();
  await page.locator('footer [data-inquire="general"]').click();
  await form.locator('[name=recipient]').fill('Супруге');await form.locator('[name=occasion]').fill('Годовщина');
  await form.locator('[name=full_name]').fill('Синтетический тест подарка');await form.locator('[name=email]').fill('mvp-gift@example.com');
  await form.locator('[name=consent]').check();await form.locator('[name=synthetic]').check();
  assert(await page.locator('.inquiry-row').count() === 0,'gift inquiry works without product');
  await form.getByRole('button',{name:'Отправить обращение'}).click();await page.locator('[data-form-success]').waitFor({state:'visible'});
  await page.locator('#inquiry-dialog .dialog-close').click();
  await page.goto(base + '/jewelry/rings-836580342752/');
  assert(await page.locator('h1').count() === 1,'product deep link renders after navigation');
  await page.reload();assert(await page.locator('h1').innerText() === 'Кольцо из белого золота с бриллиантами','product deep link survives reload');
  await page.goto(base + '/does-not-exist/');assert(await page.getByRole('heading',{name:'Здесь пока нет украшения.'}).isVisible(),'404 has useful navigation');
  assert(external.length === 0,'no requests to Tilda or external services');
  assert(errors.length === 0,'no unhandled JavaScript errors');
  return {checks:results.length,results,external,errors};
}

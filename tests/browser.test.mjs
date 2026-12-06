
import {test,before,after} from 'node:test';
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {chromium,devices} from 'playwright';
import {preview} from '../scripts/preview.mjs';

let browser, server, url;
before(async()=>{
  server=preview().listen(0,'127.0.0.1');
  await once(server,'listening');
  url='http://127.0.0.1:'+server.address().port;
  browser=await chromium.launch({executablePath:process.env.RUPEEWEAVE_BROWSER || undefined,args:['--disable-background-networking','--disable-sync']});
});
after(async()=>{
  await browser?.close();
  if(server) await new Promise(resolve=>server.close(resolve));
});
for(const [label,options] of [['desktop',{viewport:{width:1440,height:900}}],['mobile',devices['iPhone 13']]]){
  test(label+' adds an account, imports CSV, and reopens offline',async()=>{
    const context=await browser.newContext({...options,defaultBrowserType:undefined});
    try {
      const page=await context.newPage();
      const errors=[];
      page.on('pageerror',error=>errors.push(error.message));
      const button=name=>page.getByRole('button',{name,exact:true});
      const dialog=page.getByRole('dialog');
      await page.goto(url);
      await page.getByRole('heading',{name:'Overview'}).waitFor();
      await page.getByText('Your money. Made simple.',{exact:true}).waitFor();
      await page.getByRole('link',{name:'Keepaside',exact:true}).waitFor();
      await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true));
      await page.waitForFunction(()=>!!navigator.serviceWorker.controller);
      await button('Add account').click();
      await dialog.getByLabel('Name',{exact:true}).fill('Test bank');
      await dialog.getByLabel('Starting balance (₹)').fill('1000');
      await button('Save').click();
      await dialog.waitFor({state:'hidden'});
      await button('New transaction').click();
      await dialog.getByLabel('Amount (₹)',{exact:true}).fill('125.35');
      await dialog.getByLabel('Merchant or note').fill('Groceries');
      await dialog.getByLabel('Category',{exact:true}).fill('Food');
      await button('Save transaction').click();
      await dialog.waitFor({state:'hidden'});
      await page.getByRole('link',{name:'Ledger',exact:true}).click();
      await page.getByText('Groceries',{exact:true}).waitFor();
      await button('Import CSV').click();
      await dialog.getByLabel('CSV file').setInputFiles({
        name:'sample.csv',mimeType:'text/csv',buffer:Buffer.from('Date,Type,Amount,Category,Note,Shared\n2025-01-01,Expense,9.25,Food,Sample lunch,No'),
      });
      await button('Preview').click();
      await dialog.getByText('1 ready · 0 duplicates · 0 invalid').waitFor();
      await button('Import 1 rows').click();
      await dialog.waitFor({state:'hidden'});
      const installable=await page.evaluate(async()=>{
        const manifest=await fetch('/manifest.webmanifest').then(r=>r.json());
        const icons=await Promise.all(manifest.icons.map(async icon=>(await fetch(icon.src)).ok));
        return manifest.name==='Keepaside' && manifest.display==='standalone' && icons.every(Boolean);
      });
      assert.equal(installable,true);
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true);
      await context.setOffline(true);
      await page.reload();
      await page.getByText('Sample lunch',{exact:true}).waitFor();
      await page.getByText('Offline',{exact:true}).waitFor();
      await button('New transaction').click();
      await dialog.getByLabel('Amount (₹)',{exact:true}).fill('10');
      await dialog.getByLabel('Merchant or note').fill('Offline coffee');
      await button('Save transaction').click();
      await dialog.waitFor({state:'hidden'});
      await page.reload();
      await page.getByText('Offline coffee',{exact:true}).waitFor();
      assert.deepEqual(errors,[]);
    } finally {await context.close();}
  });
}

test('mobile navigation, chart details and dark appearance work with reduced motion',async()=>{
  const context=await browser.newContext({...devices['iPhone 13'],defaultBrowserType:undefined,
    colorScheme:'dark',reducedMotion:'reduce'});
  try {
    const page=await context.newPage();
    await page.goto(url);
    const main=page.getByRole('main'), dialog=page.getByRole('dialog');
    const nav=page.getByRole('navigation',{name:'Main navigation'});
    await page.getByRole('heading',{name:'Start with an account'}).waitFor();
    assert.equal(await nav.evaluate(el=>getComputedStyle(el).position),'fixed');
    assert.equal(await page.locator('html').evaluate(el=>getComputedStyle(el).colorScheme),'dark');
    const add=page.getByRole('button',{name:'Add account',exact:true});
    await add.click();
    assert.equal(await dialog.evaluate(el=>getComputedStyle(el).transitionDuration),'0s');
    await page.keyboard.press('Escape');
    await dialog.waitFor({state:'hidden'});
    assert.equal(await add.evaluate(el=>document.activeElement===el),true);
    await add.click();
    await dialog.getByLabel('Name',{exact:true}).fill('Sample account');
    await dialog.getByRole('button',{name:'Save',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    await page.getByRole('button',{name:'New transaction',exact:true}).click();
    const save=dialog.getByRole('button',{name:'Save transaction',exact:true});
    assert.equal(await save.evaluate(el=>el.getBoundingClientRect().bottom<=el.closest('dialog').getBoundingClientRect().bottom),true);
    await dialog.getByLabel('Amount (₹)',{exact:true}).fill('25');
    await dialog.getByLabel('Category',{exact:true}).fill('Groceries');
    await save.click();
    await dialog.waitFor({state:'hidden'});
    await page.locator('.chart summary').tap();
    await page.getByText('100% of ₹25.00 spent this month').waitFor();
    const ledger=nav.getByRole('link',{name:'Ledger'});
    await ledger.tap();
    await page.getByRole('heading',{name:'Ledger',exact:true}).waitFor();
    assert.equal(await ledger.getAttribute('aria-current'),'page');
    assert.equal(await main.evaluate(el=>document.activeElement===el),true);
    await page.keyboard.press('Shift+Tab');
    await page.locator('.skip').evaluate(el=>el.focus());
    await page.keyboard.press('Enter');
    assert.equal(new URL(page.url()).hash,'#ledger');
    await nav.getByRole('link',{name:'Settings'}).tap();
    await page.getByLabel('Theme').selectOption('light');
    await page.reload();
    assert.equal(await page.getByLabel('Theme').inputValue(),'light');
    assert.equal(await page.locator('html').evaluate(el=>getComputedStyle(el).colorScheme),'light');
  } finally { await context.close(); }
});

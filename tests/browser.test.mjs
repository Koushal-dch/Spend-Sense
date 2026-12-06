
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

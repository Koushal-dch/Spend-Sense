import {test,before,after} from 'node:test';
import assert from 'node:assert/strict';
import {once} from 'node:events';
import {readFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {preview} from '../scripts/preview.mjs';
import {newLedger,uid} from '../pwa/ledger.mjs';

let browser,server,url;
before(async()=>{
  server=preview().listen(0,'127.0.0.1');
  await once(server,'listening');
  url='http://127.0.0.1:'+server.address().port;
  browser=await chromium.launch({executablePath:process.env.RUPEEWEAVE_BROWSER || undefined});
});
after(async()=>{
  await browser?.close();
  if(server) await new Promise(resolve=>server.close(resolve));
});
const button=(scope,name)=>scope.getByRole('button',{name,exact:true});
const labeled=(scope,label)=>scope.getByLabel(label,{exact:true});
const link=(page,name)=>page.getByRole('link',{name,exact:true});
const fill=async (scope,values)=>{
  for(const [label,value] of Object.entries(values)) await labeled(scope,label).fill(value);
};
const submit=async (dialog,name='Save')=>{
  await button(dialog,name).click();
  await dialog.waitFor({state:'hidden'});
};

test('old browser storage survives rebranding and supports accounts, rules, templates, and reconciliation',async()=>{
  const page=await browser.newPage();
  try {
    const ledger=newLedger();
    const bank=uid();
    ledger.accounts.push({id:bank,name:'Existing bank',kind:'bank',opening:100000});
    await page.goto(url);
    await page.getByRole('heading',{name:'Overview'}).waitFor();
    await page.evaluate(async oldLedger => {
      await new Promise((resolve,reject)=>{
        const request=indexedDB.open('rupeeweave',1);
        request.onerror=()=>reject(request.error);
        request.onsuccess=()=>{
          const db=request.result;
          const transaction=db.transaction('workspace','readwrite');
          transaction.objectStore('workspace').put({version:4,ledger:oldLedger,sync:null},'personal');
          transaction.oncomplete=()=>{db.close();resolve();};
          transaction.onerror=()=>reject(transaction.error);
        };
      });
    },ledger);
    await page.reload();
    await page.getByText('Existing bank',{exact:true}).waitFor();
    const dialog=page.getByRole('dialog');
    await button(page,'Add account').click();
    await fill(dialog,{'Name':'Card','Starting balance (₹)':'-200'});
    await labeled(dialog,'Type').selectOption('card');
    await submit(dialog);
    await link(page,'Plan').click();
    await button(page,'Add rule').click();
    await fill(dialog,{'When note contains':'station','Use category':'Transport'});
    await submit(dialog);
    await link(page,'Ledger').click();
    await button(page,'New transaction').click();
    await fill(dialog,{'Amount (₹)':'10','Merchant or note':'Central station','Tags':'commute','Save as template with name':'Rail ticket'});
    await submit(dialog,'Save transaction');
    await page.getByText(/Transport · commute/).waitFor();
    await button(page,'Use').click();
    await labeled(dialog,'Merchant or note').waitFor();
    assert.equal(await labeled(dialog,'Amount (₹)').inputValue(),'10.00');
    await fill(dialog,{'Merchant or note':'Second station'});
    await submit(dialog,'Save transaction');
    await labeled(page,'Search notes, categories, tags and accounts').fill('Second');
    await page.getByRole('checkbox',{name:'Select Second station'}).check();
    await button(page,'Edit selected').click();
    await fill(dialog,{'New category':'Travel','Replace tags':'weekly'});
    await submit(dialog,'Apply');
    await page.getByText(/Travel · weekly/).waitFor();
    await button(page,'New transaction').click();
    await labeled(dialog,'Type').selectOption('transfer');
    await labeled(dialog,'To account').selectOption({label:'Card'});
    await fill(dialog,{'Amount (₹)':'50','Merchant or note':'Card repayment'});
    await submit(dialog,'Save transaction');
    await link(page,'Overview').click();
    const accounts=page.getByRole('heading',{name:'Accounts',exact:true}).locator('..');
    const bankRow=accounts.getByRole('listitem').filter({hasText:'Existing bank'});
    const cardRow=accounts.getByRole('listitem').filter({hasText:'Card'});
    await button(bankRow,'Reconcile').click();
    await labeled(dialog,'Statement closing balance (₹)').fill('950');
    await dialog.getByRole('checkbox',{name:/Card repayment/}).check();
    await dialog.getByText(/Matches statement/).waitFor();
    await submit(dialog,'Mark selected cleared');
    await cardRow.getByText(/-₹200.00 cleared/).waitFor();
    await button(cardRow,'Reconcile').click();
    await labeled(dialog,'Statement closing balance (₹)').fill('-150');
    await dialog.getByRole('checkbox',{name:/Card repayment/}).check();
    await dialog.getByText(/Matches statement/).waitFor();
    await submit(dialog,'Mark selected cleared');
    await cardRow.getByText(/-₹150.00 cleared/).waitFor();
  } finally {await page.close();}
});

test('planning, private receipt archive, CSV export, and backup restore work in the browser',async()=>{
  const page=await browser.newPage();
  try {
    await page.goto(url);
    const dialog=page.getByRole('dialog');
    await button(page,'Add account').click();
    await fill(dialog,{'Name':'Daily bank','Starting balance (₹)':'500'});
    await submit(dialog);
    await button(page,'New transaction').click();
    await fill(dialog,{'Amount (₹)':'20','Merchant or note':'Grocer','Category':'Food'});
    await labeled(dialog,'Receipt image (optional)').setInputFiles({name:'receipt.png',mimeType:'image/png',
      buffer:await readFile(new URL('../dist/icon-192.png',import.meta.url))});
    await submit(dialog,'Save transaction');
    await button(page,'Receipt').click();
    const receipt=dialog.getByRole('img',{name:'Saved receipt'});
    await receipt.waitFor();
    await page.waitForFunction(()=>document.querySelector('.receipt-image')?.naturalWidth>0);
    await button(dialog,'Close').click();
    await link(page,'Plan').click();
    await button(page,'Add budget').click();
    await fill(dialog,{'Category':'Food','Monthly cap (₹)':'100'});
    await labeled(dialog,'Carry forward cumulative unused budget').check();
    await submit(dialog);
    await page.getByText('₹20.00 of ₹100.00 used',{exact:true}).waitFor();
    await button(page,'Add goal').click();
    await fill(dialog,{'Name':'Rainy day','Target (₹)':'100','Reserved (₹)':'40'});
    await submit(dialog);
    await button(page,'Add reminder').click();
    await fill(dialog,{'Name':'Internet','Amount due (₹)':'30'});
    await labeled(dialog,'Repeat').selectOption('monthly');
    await submit(dialog);
    await link(page,'Overview').click();
    await page.getByRole('heading',{name:'Upcoming payments'}).waitFor();
    await page.getByText('₹410.00',{exact:true}).waitFor();
    await button(page,'Record payment').click();
    await submit(dialog);
    await page.getByText('Internet',{exact:true}).waitFor();
    await link(page,'Settings').click();
    let download=page.waitForEvent('download');
    await button(page,'Export transactions CSV').click();
    const csv=await readFile(await (await download).path(),'utf8');
    assert.match(csv,/Grocer/);
    assert.match(csv,/Internet/);
    download=page.waitForEvent('download');
    await button(page,'Download backup').click();
    const backup=await readFile(await (await download).path());
    const parsed=JSON.parse(backup);
    assert.equal(parsed.format,'keepaside-backup');
    assert.equal(Object.keys(parsed.receipts).length,1);
    assert.equal(parsed.ledger.bills.length,1);
    await button(page,'Remove').click();
    await submit(dialog,'Remove receipt');
    await page.getByText('No receipts stored on this device.').waitFor();
    await button(page,'Restore backup').click();
    await labeled(dialog,'JSON backup').setInputFiles({name:'keepaside.json',mimeType:'application/json',buffer:backup});
    await button(dialog,'Preview').click();
    await dialog.getByText(/2 transactions and 1 receipts/).waitFor();
    await submit(dialog,'Replace ledger');
    await button(page,'View').click();
    await dialog.getByRole('img',{name:'Saved receipt'}).waitFor();
  } finally {await page.close();}
});

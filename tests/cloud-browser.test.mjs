
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const url=process.env.RUPEEWEAVE_CLOUD_URL || 'http://127.0.0.1:8787';

test('two browser contexts recover from an offline sync conflict without silently losing either copy',async()=>{
  const browser=await chromium.launch({executablePath:process.env.RUPEEWEAVE_BROWSER || undefined});
  const contexts=await Promise.all([browser.newContext(),browser.newContext()]);
  const [a,b]=await Promise.all(contexts.map(c=>c.newPage()));
  const button=(page,name)=>page.getByRole('button',{name,exact:true});
  const heading=(page,name)=>page.getByRole('heading',{name,exact:true});
  const modal=page=>page.getByRole('dialog');
  async function settings(page) {await page.getByRole('link',{name:'Settings',exact:true}).click();}
  async function link(page) {
    await button(page,'Link personal ledger').click();
    await button(page,'Link and sync').click();
  }
  async function account(page,name) {
    await page.getByRole('link',{name:'Overview',exact:true}).click();
    await button(page,'Add account').click();
    await modal(page).getByLabel('Name',{exact:true}).fill(name);
    await button(page,'Save').click();
    await modal(page).waitFor({state:'hidden'});
  }
  async function chooseCloud(page) {
    await heading(page,'Both ledgers changed').waitFor();
    await modal(page).getByLabel('Keep this copy').selectOption('cloud');
    await button(page,'Apply choice').click();
    await modal(page).waitFor({state:'hidden'});
  }
  try {
    await a.goto(url);await b.goto(url);
    await account(a,'Shared test balance');
    await settings(a);
    await button(a,'Create cloud account').click();
    await button(a,'Create account').click();
    const recovery=await modal(a).getByLabel('Save this recovery key').inputValue();
    assert.match(recovery,/^[a-f0-9]{64}$/);
    await button(a,'Done').click();
    await link(a);
    await a.getByRole('status').getByText('Device ledger uploaded.').waitFor();
    await settings(b);
    await button(b,'Connect with key').click();
    await modal(b).getByLabel('Recovery key').fill(recovery);
    await button(b,'Connect').click();
    await link(b);
    await chooseCloud(b);
    await contexts[0].setOffline(true);
    await account(a,'Offline account');
    await account(b,'Remote account');
    await settings(b);
    await button(b,'Sync now').click();
    await b.getByRole('status').getByText('Device ledger uploaded.').waitFor();
    await contexts[0].setOffline(false);
    await settings(a);
    await button(a,'Sync now').click();
    await heading(a,'Both ledgers changed').waitFor();
    const download=a.waitForEvent('download');
    await button(a,'Download device copy').click();
    assert.equal((await download).suggestedFilename(),'rupeeweave-device.json');
    await chooseCloud(a);
    await a.getByRole('link',{name:'Overview',exact:true}).click();
    await a.getByText('Remote account',{exact:true}).waitFor();
    assert.equal(await a.getByText('Offline account',{exact:true}).count(),0);
  } finally {await browser.close();}
});

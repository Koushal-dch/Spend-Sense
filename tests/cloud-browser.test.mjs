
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
    await settings(page);
    await page.getByRole('link',{name:'Accounts',exact:true}).click();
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
    assert.equal((await download).suggestedFilename(),'keepaside-device.json');
    await chooseCloud(a);
    await settings(a);
    await a.getByRole('link',{name:'Accounts',exact:true}).click();
    await a.getByText('Remote account',{exact:true}).waitFor();
    assert.equal(await a.getByText('Offline account',{exact:true}).count(),0);
  } finally {await browser.close();}
});

test('cloud Circle invitations, exact and percentage shares, payment, revocation, and key rotation',async()=>{
  const browser=await chromium.launch({executablePath:process.env.RUPEEWEAVE_BROWSER || undefined});
  const [a,b]=await Promise.all([browser.newPage(),browser.newPage()]);
  const button=(page,name)=>page.getByRole('button',{name,exact:true});
  const link=(page,name)=>page.getByRole('link',{name,exact:true});
  const modal=page=>page.getByRole('dialog');
  const field=(page,name)=>modal(page).getByLabel(name,{exact:true});
  async function connect(page) {
    await page.goto(url);
    await link(page,'Settings').click();
    await button(page,'Create cloud account').click();
    await button(page,'Create account').click();
    const key=await field(page,'Save this recovery key').inputValue();
    assert.match(key,/^[a-f0-9]{64}$/);
    await button(page,'Done').click();
    const code=page.locator('#cloud code');
    await code.waitFor();
    return {key,id:await code.textContent()};
  }
  async function save(page,label='Save') {
    await button(modal(page),label).click();
    await modal(page).waitFor({state:'hidden'});
  }
  try {
    const owner=await connect(a);
    const member=await connect(b);
    await link(a,'Circles').click();
    await button(a,'Create Circle').click();
    await field(a,'Circle name').fill('Fictional household');
    await field(a,'Your display name').fill('Asha');
    await save(a);
    await button(a,'Invite member').click();
    await field(a,'Recipient account code').fill(member.id);
    await button(a,'Create invitation').click();
    const code=await field(a,'Share this code with the recipient (expires in 48 hours)').inputValue();
    await button(a,'Cancel').click();
    await link(b,'Circles').click();
    await button(b,'Join Circle').click();
    await field(b,'Invitation code').fill(code);
    await field(b,'Your display name').fill('Bina');
    await save(b);
    await button(b,'Open').click();
    await button(a,'All Circles').click();
    await button(a,'Open').click();
    for (const [method,note,fraction] of [['exact','Test groceries',['2.50','7.50']],['percent','Test shared bill',['25','75']]]) {
      await button(a,'Add expense').click();
      await field(a,'Amount (₹)').fill('10');
      await field(a,'Description').fill(note);
      await field(a,'Split method').selectOption(method);
      await modal(a).getByRole('textbox',{name:'Asha',exact:true}).fill(fraction[0]);
      await modal(a).getByRole('textbox',{name:'Bina',exact:true}).fill(fraction[1]);
      await save(a);
      await a.getByText(note,{exact:true}).waitFor();
    }
    await link(a,'Personal').click();
    await button(a,'Add transaction').click();
    await field(a,'Amount (₹)').fill('5.25');
    await field(a,'Category').selectOption('Food');
    await field(a,'Merchant or note').fill('Personal expense to share');
    await field(a,'Date').fill('2026-01-18');
    await save(a,'Save transaction');
    await link(a,'History').click();
    await button(a,'Share').click();
    await button(a,'Choose').click();
    assert.equal(await field(a,'Category').inputValue(),'Food');
    assert.equal(await field(a,'Date').inputValue(),'2026-01-18');
    assert.equal(await field(a,'Amount (₹)').inputValue(),'5.25');
    await modal(a).getByRole('checkbox',{name:'Bina'}).uncheck();
    await save(a);
    await a.getByText('Personal expense to share',{exact:true}).waitFor();
    await a.getByText(/Asha · Food · 2026-01-18/).waitFor();
    await b.reload();
    await button(b,'Open').click();
    await b.getByText('Personal expense to share',{exact:true}).waitFor();
    const suggestion=b.getByText(/Bina pays Asha · ₹15.00/).locator('..').locator('..');
    await button(suggestion,'Record payment').click();
    await save(b);
    await a.reload();
    await button(a,'Open').click();
    await button(a,'Confirm receipt').click();
    await save(a,'Confirm receipt');
    await a.getByText('Everyone is settled.').waitFor();
    await button(a,'Remove').click();
    await save(a,'Remove member');
    await a.getByText('Former member',{exact:true}).waitFor();
    await b.reload();
    await b.getByText('Create a Circle or ask an organizer for an invite.').waitFor();
    await link(a,'Settings').click();
    await button(a,'Replace recovery key').click();
    const replacement=await field(a,'Replacement recovery key').inputValue();
    assert.notEqual(replacement,owner.key);
    await field(a,'Current recovery key').fill(owner.key);
    await save(a,'Replace key');
    await a.getByText('Recovery key replaced. Other sessions signed out.').waitFor();
  } finally {await browser.close();}
});

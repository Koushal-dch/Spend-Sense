
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {amount,balance,importPreview,newLedger,nextMonth,payBill,plan,uid,validateLedger} from '../pwa/ledger.mjs';
function fixture() {
  const ledger=newLedger(), bank={id:uid(),name:'Bank',kind:'bank',opening:100000},card={id:uid(),name:'Card',kind:'card',opening:-20000};
  ledger.accounts.push(bank,card);
  const entry=(attrs)=>({id:uid(),kind:'expense',account:bank.id,to:'',amount:1000,category:'Food',note:'Groceries',tags:'',date:'2026-02-01',cleared:false,...attrs});
  return {ledger,bank,card,entry};
}
test('repayment moves money, statement balances honor clearing, and plan uses paise',()=>{
  const {ledger,bank,card,entry}=fixture();
  ledger.entries.push(entry({kind:'transfer',to:card.id,amount:5000,cleared:true}),entry({account:card.id,amount:1000}),entry({kind:'income',amount:2000,date:'2026-02-25'}));
  ledger.bills.push({id:uid(),name:'Wi-Fi',amount:2000,due:'2026-02-18',repeat:'monthly',anchor:18});
  ledger.goals.push({id:uid(),name:'Emergency',saved:10000,target:30000});
  assert.equal(balance(ledger,bank,'2026-02-15',true),95000);
  assert.equal(balance(ledger,card,'2026-02-15'),-16000);
  assert.deepEqual(plan(ledger,'2026-02-15'),{cash:95000,debt:16000,due:2000,reserved:10000,budgets:[],forecast:95000,safe:67000});
  assert.equal(amount('0.29'),29);
  assert.throws(()=>amount('1.555'));
  assert.equal(validateLedger(ledger),ledger);
});
test('rollover and recurring dues preserve arithmetic across short months',()=>{
  const {ledger,bank,entry}=fixture();
  ledger.budgets.push({id:uid(),category:'Food',amount:5000,start:'2026-01',rollover:true});
  ledger.entries.push(entry({amount:1000,date:'2026-01-20'}),entry({amount:500}));
  assert.equal(plan(ledger,'2026-02-15').budgets[0].cap,9000);
  const bill={id:uid(),name:'EMI',amount:2700,due:'2026-01-31',repeat:'monthly',anchor:31};
  ledger.bills.push(bill);
  payBill(ledger,bill,bank.id,'2026-02-01');
  assert.equal(bill.due,'2026-02-28');
  assert.equal(nextMonth(bill.due,bill.anchor),'2026-03-31');
  assert.equal(ledger.entries.at(-1).amount,2700);
});
test('CSV previews legacy exports, quoted notes and duplicate multiplicity',()=>{
  const {ledger,bank}=fixture();
  const row='2026-02-01,Expense,10.00,Food,"Lunch, alone",No';
  const csv=['Date,Type,Amount,Category,Note,Shared',row,row,'2026-02-30,Expense,3,Food,Invalid,No'].join('\r\n');
  const first=importPreview(ledger,csv,bank.id);
  assert.deepEqual(first.map(x=>x.status),['ready','ready','invalid']);
  ledger.entries.push(first[0].entry);
  assert.deepEqual(importPreview(ledger,csv,bank.id).map(x=>x.status),['duplicate','ready','invalid']);
  assert.throws(()=>importPreview(ledger,'Date,Amount\n"not closed',bank.id));
  assert.throws(()=>validateLedger({...ledger,secret:'extra'}));
  assert.throws(()=>validateLedger({...ledger,entries:[{...first[0].entry,account:uid()}]}));
});

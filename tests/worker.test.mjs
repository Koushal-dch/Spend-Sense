
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import {handle} from '../cloud/worker.mjs';
import {newLedger,uid} from '../pwa/ledger.mjs';
function environment() {
  const db=new DatabaseSync(':memory:');
  for (const version of ['0001','0002','0003']) db.exec(readFileSync(new URL('../cloud/migrations/'+version+'.sql',import.meta.url),'utf8'));
  const prepare=(sql)=>({bind(...args){
    const stmt=db.prepare(sql);
    return {
      first:async()=>stmt.get(...args) ?? null,
      all:async()=>({results:stmt.all(...args)}),
      run:async()=>({meta:stmt.run(...args)}),
    };
  }});
  const batch=async items=>{
    db.exec('BEGIN');
    try {
      const results=[];
      for(const statement of items) results.push(await statement.run());
      db.exec('COMMIT');
      return results;
    } catch(e) {db.exec('ROLLBACK');throw e;}
  };
  const limit={limit:async()=>({success:true})};
  return {DB:{prepare,batch},API_LIMIT:limit,AUTH_LIMIT:limit};
}
function client(env) {
  const site='https://app.example.test';
  let cookie='', id='';
  const call=async (path,method='GET',payload,headers={})=>{
    const response=await handle(new Request(site+'/api/'+path,{method,headers:{
      Cookie:cookie,Origin:site,'X-RW-Account':id,
      ...(payload===undefined?{}:{'Content-Type':'application/json'}),...headers,
    },body:payload===undefined?undefined:JSON.stringify(payload)}),env);
    if(response.headers.has('Set-Cookie')) cookie=response.headers.get('Set-Cookie').split(';')[0];
    return [response.status,await response.json(),response.headers];
  };
  const create=async()=>{
    const [status,data,headers]=await call('session','POST',{create:true});
    assert.equal(status,200);
    assert.match(headers.get('Set-Cookie'),/Secure; HttpOnly; SameSite=Strict/);
    id=data.id;
    return data;
  };
  const connect=async key=>{
    const [status,data]=await call('session','POST',{key});
    if (status===200) id=data.id;
    return status;
  };
  return {call,create,connect};
}
test('private ledger isolation, stale revisions, exact retry, and revocable session',async()=>{
  const env=environment(), alice=client(env), bob=client(env);
  const a=await alice.create();
  await bob.create();
  const ledger=newLedger();
  ledger.accounts.push({id:uid(),kind:'bank',name:'Private account',opening:12500});
  const upload={ledger,revision:0,operation:uid()};
  assert.deepEqual((await alice.call('ledger','PUT',upload)).slice(0,2),[200,{revision:1}]);
  assert.equal((await alice.call('ledger','PUT',upload))[0],200);
  assert.equal((await alice.call('ledger','PUT',{...upload,ledger:newLedger()}))[0],409);
  assert.equal((await alice.call('ledger','PUT',{...upload,operation:uid()}))[0],409);
  assert.equal((await alice.call('ledger'))[1].operation,upload.operation);
  assert.equal((await bob.call('ledger'))[1].ledger,null);
  assert.equal((await bob.call('ledger','GET',undefined,{'X-RW-Account':a.id}))[0],403);
  assert.equal((await alice.call('ledger','PUT',{...upload,revision:1,ledger:{...ledger,secret:'unexpected'}}))[0],400);
  assert.equal((await bob.call('ledger','PUT',upload,{Origin:'https://unrelated.example.test'}))[0],403);
  assert.equal((await alice.call('logout','POST',{}))[0],200);
  assert.equal((await alice.call('ledger'))[0],401);
  assert.equal((await alice.call('session','POST',{key:a.recovery}))[1].id,a.id);
  assert.equal((await alice.call('ledger'))[1].ledger.accounts[0].name,'Private account');
});
test('Circle invitations are recipient-bound and payment confirmation belongs to the recipient',async()=>{
  const env=environment(), a=client(env), b=client(env), outsider=client(env);
  const alice=await a.create(), bob=await b.create(), other=await outsider.create();
  const [status,circle]=await a.call('circles','POST',{name:'Flat',display:'Alice'});
  assert.equal(status,201);
  const path='circles/'+circle.id;
  assert.equal((await outsider.call(path))[0],404);
  const [created,invite]=await a.call(path+'/invite','POST',{recipient:bob.id});
  assert.equal(created,200);
  assert.equal((await outsider.call('join','POST',{invite:invite.invitation,display:'Other'}))[0],404);
  assert.equal((await b.call('join','POST',{invite:invite.invitation,display:'Bob'}))[0],200);
  assert.equal((await b.call('join','POST',{invite:invite.invitation,display:'Bob'}))[0],404);
  assert.equal((await b.call(path+'/invite','POST',{recipient:other.id}))[0],403);
  const expense={event:uid(),amount:101,note:'Dinner',participants:[alice.id,bob.id]};
  assert.equal((await a.call(path+'/expense','POST',expense))[0],200);
  assert.equal((await a.call(path+'/expense','POST',expense))[0],200);
  assert.equal((await a.call(path+'/expense','POST',{...expense,event:uid(),participants:[other.id]}))[0],400);
  const payment={event:uid(),amount:50,note:'Bank transfer',recipient:alice.id};
  assert.equal((await b.call(path+'/payment','POST',payment))[0],200);
  assert.equal((await b.call(path+'/confirm','POST',payment))[0],404);
  assert.equal((await outsider.call(path+'/confirm','POST',payment))[0],404);
  assert.equal((await a.call(path+'/confirm','POST',payment))[0],200);
  assert.equal((await a.call(path+'/confirm','POST',payment))[0],200);
  const [,view]=await b.call(path);
  assert.equal(view.activity.length,2);
  assert.equal(view.activity.find(e=>e.id===payment.event).confirmed,1);
  assert.deepEqual(Object.values(view.activity.find(e=>e.kind==='expense').shares).sort(),[50,51]);
  const unequal={event:uid(),amount:100,note:'Tickets',split:'exact',parts:{[alice.id]:25,[bob.id]:75}};
  assert.equal((await a.call(path+'/expense','POST',unequal))[0],200);
  assert.equal((await a.call(path+'/expense','POST',{...unequal,event:uid(),parts:{[bob.id]:99}}))[0],400);
  assert.equal((await b.call(path+'/remove','POST',{member:alice.id}))[0],403);
  assert.equal((await a.call(path+'/remove','POST',{member:bob.id}))[0],200);
  assert.equal((await b.call(path))[0],404);
  assert.equal((await b.call(path+'/expense','POST',expense))[0],404);
  assert.equal((await b.call('circles'))[1].circles.length,0);
  assert.equal((await a.call(path))[1].members.find(m=>m.id===bob.id).active,0);
  const [,retryInvite]=await a.call(path+'/invite','POST',{recipient:bob.id});
  assert.equal((await b.call('join','POST',{invite:retryInvite.invitation,display:'Bob'}))[0],200);
  assert.equal((await b.call(path))[1].activity.length,3);
});
test('recovery-key rotation verifies possession and invalidates old keys and other sessions',async()=>{
  const env=environment(), owner=client(env), second=client(env), outsider=client(env);
  const user=await owner.create();
  const replacement='be'.repeat(32);
  assert.equal(await second.connect(user.recovery),200);
  assert.equal((await owner.call('rotate-key','POST',{current:'af'.repeat(32),replacement}))[0],403);
  assert.equal((await second.call('session'))[0],200);
  assert.equal((await owner.call('rotate-key','POST',{current:user.recovery,replacement}))[0],200);
  assert.equal((await owner.call('session'))[0],200);
  assert.equal((await second.call('session'))[0],401);
  assert.equal(await outsider.connect(user.recovery),401);
  assert.equal(await second.connect(replacement),200);
});
test('limiter denies untrusted requests before touching persistence',async()=>{
  const env=environment();
  env.AUTH_LIMIT={limit:async()=>({success:false})};
  assert.equal((await client(env).call('session','POST',{create:true}))[0],429);
});

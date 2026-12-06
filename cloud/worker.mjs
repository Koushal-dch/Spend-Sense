
import {positive,uid,validId,validateLedger} from '../pwa/ledger.mjs';
const maxLedger = 512 * 1024, day = 86400;
const json = (data,status=200,extra={})=>Response.json(data,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',...extra}});
class Problem extends Error {constructor(status,message){super(message);this.status=status;}}
const stop = (status,message)=>{throw new Problem(status,message);};
const assert = (condition,message)=>{if(!condition) stop(400,message);};
const token = ()=>Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join('');
const tokenShape = value=>typeof value==='string' && /^[a-f0-9]{64}$/.test(value);
const digest = async value=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))),b=>b.toString(16).padStart(2,'0')).join('');
const cookie = (value,age)=>'__Host-rw='+value+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age='+age;
const clean = (value,max=80)=>typeof value==='string' && value.trim().length>0 && value.length<=max;
const now = ()=>Math.floor(Date.now()/1000);

async function readBody(request,limit) {
  assert(request.headers.get('content-type')?.split(';')[0]==='application/json','Send JSON.');
  const reader = request.body?.getReader();
  assert(reader,'Missing request body.');
  const bytes = new Uint8Array(limit);
  let offset=0;
  for (;;) {
    const {value,done} = await reader.read();
    if (done) break;
    if (offset+value.length>limit) {await reader.cancel();stop(413,'Request is too large.');}
    bytes.set(value,offset);
    offset+=value.length;
  }
  let body;
  try { body=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(0,offset))); }
  catch { stop(400,'Invalid JSON.'); }
  assert(body && typeof body==='object' && !Array.isArray(body),'Invalid request body.');
  return body;
}

export async function handle(request,env) {
  const url=new URL(request.url), path=url.pathname, method=request.method;
  if (!path.startsWith('/api/')) return env.ASSETS.fetch(request);
  try {
    if (!env.DB || !env.API_LIMIT || !env.AUTH_LIMIT) stop(503,'Cloud access is unavailable on this deployment.');
    if (!['GET','POST','PUT'].includes(method)) stop(405,'Method not allowed.');
    if (method!=='GET' && request.headers.get('origin')!==url.origin) stop(403,'Request origin is not allowed.');
    const ip=request.headers.get('CF-Connecting-IP') ?? 'unknown';
    const limiter=path==='/api/session' && method==='POST'?env.AUTH_LIMIT:env.API_LIMIT;
    if (!(await limiter.limit({key:ip})).success) stop(429,'Too many requests. Try again shortly.');
    const q=(sql,...params)=>env.DB.prepare(sql).bind(...params);
    const first=(sql,...params)=>q(sql,...params).first();
    const all=async (sql,...params)=>(await q(sql,...params).all()).results;
    const run=(sql,...params)=>q(sql,...params).run();
    const stamp=now();
    const rawCookie=request.headers.get('cookie')?.match(/(?:^|;\s*)__Host-rw=([a-f0-9]{64})(?:;|$)/)?.[1];
    const sessionHash=rawCookie?await digest(rawCookie):null;

    if(path==='/api/session' && method==='POST'){
      const input=await readBody(request,2048);
      const session=token(), hash=await digest(session);
      let id, recovery;
      if(input.create===true){
        recovery=token();
        id=uid();
        await run('INSERT INTO users(id,key_hash) VALUES (?,?)',id,await digest(recovery));
      } else {
        assert(tokenShape(input.key),'Enter the 64-character recovery key.');
        const user=await first('SELECT id FROM users WHERE key_hash=?',await digest(input.key));
        if(!user) stop(401,'Recovery key was not recognized.');
        id=user.id;
      }
      await env.DB.batch([
        q('DELETE FROM sessions WHERE hash=? OR (user_id=? AND expires<=?)',sessionHash,id,stamp),
        q('INSERT INTO sessions(hash,user_id,expires) VALUES (?,?,?)',hash,id,stamp+30*day),
      ]);
      return json({id,recovery},200,{'Set-Cookie':cookie(session,30*day)});
    }

    const session=sessionHash && await first('SELECT user_id FROM sessions WHERE hash=? AND expires>?',sessionHash,stamp);
    if (!session) stop(401,'Connect a cloud account first.');
    const id=session.user_id;
    if(path==='/api/session' && method==='GET') return json({id});
    if(path==='/api/logout' && method==='POST'){
      await run('DELETE FROM sessions WHERE hash=?',sessionHash);
      return json({signedOut:true},200,{'Set-Cookie':cookie('',0)});
    }
    if(path==='/api/ledger' && request.headers.get('X-RW-Account')!==id) stop(403,'The linked account changed.');
    if(path==='/api/ledger' && method==='GET'){
      const current=await first('SELECT revision,op,ledger FROM users WHERE id=?',id);
      return json({revision:current.revision,operation:current.op,ledger:current.ledger?JSON.parse(current.ledger):null});
    }
    if(path==='/api/ledger' && method==='PUT'){
      const {revision,operation,ledger}=await readBody(request,maxLedger);
      assert(Number.isSafeInteger(revision) && revision>=0 && validId(operation),'Invalid ledger revision.');
      try {validateLedger(ledger);} catch {stop(400,'Invalid ledger contents.');}
      const result=await run('UPDATE users SET ledger=?,revision=revision+1,op=? WHERE id=? AND revision=?',
        JSON.stringify(ledger),operation,id,revision);
      if(result.meta.changes) return json({revision:revision+1});
      const current=await first('SELECT revision,op FROM users WHERE id=?',id);
      if(current.op===operation && current.revision===revision+1) return json({revision:current.revision});
      return json({error:'The cloud ledger changed.',revision:current.revision},409);
    }

    if(path==='/api/circles' && method==='GET'){
      return json({circles:await all('SELECT c.id,c.name,c.owner FROM members m JOIN circles c ON c.id=m.circle_id WHERE m.user_id=? ORDER BY c.created DESC',id)});
    }
    if(path==='/api/circles' && method==='POST'){
      const {name,display}=await readBody(request,2048);
      assert(clean(name) && clean(display),'Enter a Circle name and display name.');
      const count=await first('SELECT COUNT(*) AS n FROM members WHERE user_id=?',id);
      if (count.n>=30) stop(409,'Circle limit reached.');
      const circle=uid();
      await env.DB.batch([
        q('INSERT INTO circles(id,name,owner) VALUES (?,?,?)',circle,name.trim(),id),
        q('INSERT INTO members(circle_id,user_id,name) VALUES (?,?,?)',circle,id,display.trim()),
      ]);
      return json({id:circle},201);
    }
    if(path==='/api/join' && method==='POST'){
      const {invite,display}=await readBody(request,2048);
      assert(tokenShape(invite) && clean(display),'Enter an invitation code and display name.');
      const hash=await digest(invite);
      const results=await env.DB.batch([
        q('INSERT OR IGNORE INTO members(circle_id,user_id,name) SELECT circle_id,recipient,? FROM invites WHERE hash=? AND recipient=? AND expires>? AND (SELECT COUNT(*) FROM members WHERE user_id=?)<30 AND (SELECT COUNT(*) FROM members WHERE circle_id=invites.circle_id)<30',display.trim(),hash,id,stamp,id),
        q('DELETE FROM invites WHERE hash=? AND recipient=? AND EXISTS (SELECT 1 FROM members WHERE circle_id=invites.circle_id AND user_id=?)',hash,id,id),
      ]);
      if(!results[0].meta.changes) stop(404,'Invite is unavailable, already used, or the Circle limit was reached.');
      return json({joined:true});
    }

    const match=path.match(/^\/api\/circles\/([a-f0-9-]{36})(?:\/(invite|expense|payment|confirm))?$/);
    if(!match) stop(404,'Unknown service.');
    const [,circle,action]=match;
    const membership=await first('SELECT c.owner FROM members m JOIN circles c ON c.id=m.circle_id WHERE m.circle_id=? AND m.user_id=?',circle,id);
    if(!membership) stop(404,'Circle unavailable.');
    if(!action && method==='GET'){
      const members=await all('SELECT user_id AS id,name FROM members WHERE circle_id=? ORDER BY user_id',circle);
      const activity=await all('SELECT id,author,recipient,kind,amount,note,shares,confirmed,confirmed_at,created FROM activity WHERE circle_id=? ORDER BY created DESC,id DESC LIMIT 500',circle);
      return json({members,activity:activity.map(event=>({...event,shares:event.shares?JSON.parse(event.shares):null}))});
    }
    if(method!=='POST') stop(405,'Method not allowed.');
    const input=await readBody(request,8192);
    if(action==='invite'){
      if(membership.owner!==id) stop(403,'Only the organizer can invite.');
      assert(validId(input.recipient) && input.recipient!==id,'Enter the recipient’s account code.');
      const recipient=await first('SELECT id FROM users WHERE id=?',input.recipient);
      if(!recipient) stop(404,'Account code is unavailable.');
      const invitation=token();
      await env.DB.batch([
        q('DELETE FROM invites WHERE recipient=? AND (circle_id=? OR expires<=?)',input.recipient,circle,stamp),
        q('INSERT INTO invites(hash,circle_id,recipient,expires) VALUES (?,?,?,?)',await digest(invitation),circle,input.recipient,stamp+2*day),
      ]);
      return json({invitation});
    }
    if(action==='confirm'){
      assert(validId(input.event),'Invalid payment.');
      const result=await run("UPDATE activity SET confirmed=1,confirmed_at=CURRENT_TIMESTAMP WHERE id=? AND circle_id=? AND recipient=? AND kind='payment' AND confirmed=0",input.event,circle,id);
      if(!result.meta.changes){
        const confirmed=await first("SELECT id FROM activity WHERE id=? AND circle_id=? AND recipient=? AND kind='payment' AND confirmed=1",input.event,circle,id);
        if(!confirmed) stop(404,'Pending payment unavailable.');
      }
      return json({confirmed:true});
    }
    assert(action==='expense'||action==='payment','Invalid Circle operation.');
    assert(validId(input.event) && positive(input.amount) && clean(input.note,160),'Enter an amount and description.');
    const prior=await first('SELECT id FROM activity WHERE id=? AND circle_id=? AND author=? AND kind=?',input.event,circle,id,action);
    if(prior) return json({id:input.event});
    const members=await all('SELECT user_id FROM members WHERE circle_id=? ORDER BY user_id',circle);
    const ids=members.map(m=>m.user_id), recipient=action==='payment'?input.recipient:null;
    if(action==='payment') assert(ids.includes(recipient) && id!==recipient,'Choose another member.');
    let shares=null;
    if(action==='expense'){
      const participants=Array.isArray(input.participants)?[...new Set(input.participants)].sort():[];
      assert(participants.length>0 && participants.length<=ids.length && participants.every(member=>ids.includes(member)) &&
        input.amount>=participants.length,'Choose Circle members and enough paise to split.');
      const base=Math.floor(input.amount/participants.length);
      shares=JSON.stringify(Object.fromEntries(participants.map((member,i)=>[member,base+(i<input.amount%participants.length?1:0)])));
    }
    const result=await run('INSERT OR IGNORE INTO activity(id,circle_id,author,recipient,kind,amount,note,shares) SELECT ?,?,?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM activity WHERE circle_id=?)<500',
      input.event,circle,id,recipient,action,input.amount,input.note.trim(),shares,circle);
    if(!result.meta.changes){
      const retry=await first('SELECT id FROM activity WHERE id=? AND circle_id=? AND author=? AND kind=?',input.event,circle,id,action);
      if(!retry) stop(409,'Circle activity limit reached, or the entry already exists.');
    }
    return json({id:input.event});
  } catch(e) {
    if(e instanceof Problem) return json({error:e.message},e.status);
    return json({error:'Cloud service could not complete the request.'},503);
  }
}
export default {fetch:handle};

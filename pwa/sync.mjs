
import {amount,money,today,uid,validateLedger} from './ledger.mjs';
import {downloadFile,privateBackup} from './receipts.mjs';
const encoder = new TextEncoder();
const fingerprint = async ledger => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',encoder.encode(JSON.stringify(ledger)))), n=>n.toString(16).padStart(2,'0')).join('');
let busy = false;
async function api(path, method='GET', payload, identity) {
  const response = await fetch('/api/'+path,{method,cache:'no-store',credentials:'same-origin',
    headers:{...(identity?{'X-RW-Account':identity}:{}),...(payload===undefined?{}:{'Content-Type':'application/json'})},
    ...(payload===undefined?{}:{body:JSON.stringify(payload)})});
  let data;
  try { data=await response.json(); } catch { throw Error('Cloud access is unavailable on this host.'); }
  if (!response.ok) throw Object.assign(Error(data.error || 'Cloud request failed.'),{status:response.status});
  return data;
}
export function renderCloud(ui) {
  const {cloud,route,getState,update,form,panel,list,row,esc,input,choose,price,flash,categoryField,bindCategory,readCategory,sharedExpense,clearShare} = ui;
  const buttons = new Map();
  function action(label,run,primary=false) {
    const id=uid();
    buttons.set(id,run);
    return '<button type="button" '+(primary?'class="primary" ':'')+'data-cloud="'+id+'">'+label+'</button>';
  }
  cloud.onclick = async event => {
    const button=event.target.closest('[data-cloud]');
    if(!button || busy) return;
    busy=true;
    button.disabled=true;
    try { await buttons.get(button.dataset.cloud)?.(); }
    catch(e) {flash(e.message);}
    finally { busy=false;button.disabled=false;}
  };
  const updateQuiet = fn => update(fn,false);
  const syncChanges = async (identity,choice) => {
    let state=getState();
    if(state.sync?.id!==identity) throw Error('This cloud account is not linked to the local ledger.');
    const remote=await api('ledger','GET',undefined,identity);
    state=getState();
    if(state.sync?.id!==identity) throw Error('The linked account changed.');
    let binding=state.sync;
    if(binding.pending?.operation===remote.operation && remote.revision===binding.revision+1) {
      await updateQuiet(next=>{
        next.sync={id:identity,revision:remote.revision,hash:binding.pending.hash};
      });
      state=getState();
      binding=state.sync;
    }
    const hash=await fingerprint(state.ledger);
    const localChanged=hash!==binding.hash;
    const remoteChanged=remote.revision!==binding.revision;
    if(!choice && remoteChanged && !localChanged && remote.ledger) {
      validateLedger(remote.ledger);
      const cloudHash=await fingerprint(remote.ledger);
      await update(next=>{
        if(next.version!==state.version) throw Error('The local ledger changed. Try again.');
        next.ledger=remote.ledger;
        next.sync={id:identity,revision:remote.revision,hash:cloudHash};
      });
      return flash('Cloud ledger downloaded.');
    }
    if(remoteChanged && localChanged && !choice) {
      form('Both ledgers changed','<p>Download a backup of both copies before choosing which replaces the other.</p>'+
        '<div class="actions"><button type="button" data-copy="device">Download device copy</button><button type="button" data-copy="cloud">Download cloud copy</button></div>'+
        '<div class="fields">'+choose('Keep this copy','choice',[['','Choose a copy'],['device','Device ledger'],['cloud','Cloud ledger']])+'</div>',
        f=>syncChanges(identity,{kind:f.choice,revision:remote.revision,version:state.version}),'Apply choice',el=>{
          for(const button of el.querySelectorAll('[data-copy]')) button.onclick=()=>{
            const data=button.dataset.copy==='cloud'?remote.ledger:privateBackup(state);
            downloadFile(JSON.stringify(data,null,2),'application/json','keepaside-'+button.dataset.copy+'.json');
          };
        });
      return false;
    }
    if(!localChanged && !remoteChanged && !choice) return flash('Ledger is up to date.');
    if(choice && (choice.revision!==remote.revision || choice.version!==state.version)) throw Error('A ledger changed again. Close this dialog and review the new copies.');
    if(choice?.kind==='cloud') {
      validateLedger(remote.ledger);
      const cloudHash=await fingerprint(remote.ledger);
      await update(next=>{
        if(next.version!==state.version) throw Error('The local ledger changed. Try again.');
        next.ledger=remote.ledger;
        next.sync={id:identity,revision:remote.revision,hash:cloudHash};
      });
      return flash('Cloud copy restored.');
    }
    const revision=remote.revision;
    const operation=!remoteChanged && binding.pending?.hash===hash?binding.pending.operation:uid();
    const payload={revision,operation,ledger:state.ledger};
    if(encoder.encode(JSON.stringify(payload)).length>512*1024) throw Error('This ledger exceeds the 512 KiB cloud limit. Keep local backups.');
    await updateQuiet(next=>{
      if(next.version!==state.version) throw Error('The local ledger changed. Try again.');
      next.sync={id:identity,revision,hash:binding.hash,pending:{operation,hash}};
    });
    const result=await api('ledger','PUT',payload,identity);
    await update(next=>{
      if(next.sync?.pending?.operation!==operation) throw Error('Sync changed in another tab. Refresh cloud status.');
      next.sync={id:identity,revision:result.revision,hash};
    });
    flash('Device ledger uploaded.');
  };

  function signIn(create) {
    form(create?'Create cloud account':'Connect another device',create?
      '<p>Save your recovery key immediately. It signs in to this account from other devices.</p>':
      '<div class="fields"><label>Recovery key<input name="key" required pattern="[a-f0-9]{64}" type="password" autocomplete="off"></label></div>',async (f,element)=>{
      const result=await api('session','POST',create?{create:true}:{key:f.key.trim()});
      if(create) {
        element.onsubmit=event=>event.preventDefault();
        const destination=element.querySelector('[role=alert]');
        destination.insertAdjacentHTML('beforebegin','<label>Save this recovery key<input readonly value="'+esc(result.recovery)+'"></label><button type="button" data-done>Done</button>');
        element.querySelector('button[type=submit]').remove();
        element.querySelector('[data-done]').onclick=()=>{element.closest('dialog').close();void refresh();};
      } else await refresh();
      return !create;
    },create?'Create account':'Connect');
  }
  function rotateKey(identity) {
    const replacement = Array.from(crypto.getRandomValues(new Uint8Array(32)), byte=>byte.toString(16).padStart(2,'0')).join('');
    form('Replace recovery key',
      '<p>Save the replacement key before submitting. The previous key and every other signed-in browser will lose access.</p>'+
      '<label>Replacement recovery key<input readonly value="'+esc(replacement)+'"></label>'+
      '<div class="fields"><label>Current recovery key<input name="current" required pattern="[a-f0-9]{64}" type="password" autocomplete="off"></label></div>',
      async fields=>{
        await api('rotate-key','POST',{current:fields.current,replacement},identity);
        flash('Recovery key replaced. Other sessions signed out.');
      },'Replace key');
  }
  async function settings(identity) {
    const binding=getState().sync;
    cloud.innerHTML=panel('Cloud account',identity?
      '<p>Account code for Circle invitations</p><p><code>'+esc(identity)+'</code></p><p>'+
      (binding?.id===identity?'This ledger is linked. Sync uploads or downloads your personal ledger when requested. The hosting operator can read cloud copies.':
        'Link this local ledger explicitly to sync it with this account.')+'</p><div class="actions">'+
      (binding?.id===identity?action('Sync now',()=>syncChanges(identity)):action('Link personal ledger',()=>{
        form('Link this personal ledger','<p>If the cloud account already has a ledger, review both copies before replacing either one. Download a local backup from Settings first.</p>',
          async ()=>{
            await updateQuiet(next=>{next.sync={id:identity,revision:0,hash:null};});
            return syncChanges(identity);
          },'Link and sync');
      }))+action('Replace recovery key',()=>rotateKey(identity))+action('Sign out',async ()=>{await api('logout','POST',{},identity);await refresh();})+'</div>':
      '<p>Use a recovery key for optional personal sync and shared Circles. Save the key somewhere private because there is no email reset.</p><div class="actions">'+
      action('Create cloud account',()=>signIn(true))+action('Connect with key',()=>signIn(false))+'</div>');
  }
  async function circles(identity) {
    if(!identity) {
      cloud.innerHTML=panel('Share expenses','<p>Create an account to start a Circle or join one by invitation.</p><div class="actions">'+
        action('Create cloud account',()=>signIn(true),true)+action('Connect with key',()=>signIn(false))+'</div>');
      return;
    }
    const data=await api('circles','GET',undefined,identity);
    cloud.innerHTML=(sharedExpense?'<p>Choose a Circle for this expense.</p>':'')+panel('Your Circles',
      list(data.circles.map(c=>row(esc(c.name),action(sharedExpense?'Choose':'Open',()=>openCircle(c,identity,sharedExpense)))),'Create a Circle or ask an organizer for an invite.')+
      '<div class="actions">'+action('Create Circle',()=>form('Create a Circle','<div class="fields">'+input('Circle name','name')+input('Your display name','display')+
      '</div>',async f=>{const created=await api('circles','POST',f,identity);await openCircle({...created,name:f.name,owner:identity},identity);} ),true)+action('Join Circle',()=>form('Join a Circle','<div class="fields">'+
      input('Invitation code','invite','', 'text',true,64)+input('Your display name','display')+'</div>',async f=>{await api('join','POST',f,identity);await refresh();}))+'</div>');
  }
  async function openCircle(circle,identity,prefillExpense) {
    const path='circles/'+circle.id;
    const data=await api(path,'GET',undefined,identity);
    const active = data.members.filter(member=>member.active);
    const activeIds = new Set(active.map(member=>member.id));
    const people = new Map(data.members.map(m=>[m.id,m.name]));
    const balances = new Map(data.members.map(m=>[m.id,0]));
    const adjust=(id,value)=>balances.set(id,balances.get(id)+value);
    for(const event of data.activity){
      if(event.kind==='expense') {
        adjust(event.author,event.amount);
        for(const [person,share] of Object.entries(event.shares)) adjust(person,-share);
      } else if(event.confirmed) {
        adjust(event.author,event.amount);adjust(event.recipient,-event.amount);
      }
    }
    const owes = [...balances].filter(([,v])=>v<0).map(([id,v])=>[id,-v]);
    const gets = [...balances].filter(([,v])=>v>0);
    const suggestions=[];
    for(const debtor of owes) for(const creditor of gets) {
      const transfer=Math.min(debtor[1],creditor[1]);
      if(!transfer) continue;
      suggestions.push([debtor[0],creditor[0],transfer]);
      debtor[1]-=transfer;creditor[1]-=transfer;
    }
    const change=(kind,prefill={})=>{
      const event=uid();
      const fields=price('Amount (₹)','amount',prefill.amount?(prefill.amount/100).toFixed(2):'')+
        input('Description','note',kind==='payment'?'Settlement':(prefill.note || prefill.category || '').slice(0,160),'text',true,160)+
        (kind==='payment'?choose('Recipient','recipient',active.filter(m=>m.id!==identity).map(m=>[m.id,m.name]),prefill.recipient):
          categoryField({...getState().ledger,entries:[...getState().ledger.entries,...data.activity]},'expense',prefill.category)+
          input('Date','date',prefill.date ?? today(),'date')+choose('Split method','split',[['equal','Equal'],['exact','Exact amounts'],['percent','Percentages']]));
      const splitFields = kind==='payment'?'':'<fieldset data-equal><legend>Split between</legend>'+active.map(m=>
        '<label class="check"><input type="checkbox" name="participant" value="'+esc(m.id)+'" checked>'+esc(m.name)+'</label>').join('')+
        '</fieldset><fieldset data-custom hidden><legend data-split-label></legend><div class="fields">'+
        active.map(m=>'<label>'+esc(m.name)+'<input name="share-'+m.id+'" inputmode="decimal" pattern="[0-9]{1,9}([.][0-9]{1,2})?" disabled></label>').join('')+
        '</div></fieldset>';
      form(kind==='payment'?'Record a payment':'Add shared expense','<div class="fields">'+fields+'</div>'+splitFields,async(f,el)=>{
        const values = new FormData(el);
        const parts = Object.fromEntries(active.filter(m=>values.get('share-'+m.id)).map(m=>[m.id,amount(values.get('share-'+m.id))]));
        await api(path+'/'+kind,'POST',{event,amount:amount(f.amount),note:f.note,recipient:f.recipient,
          category:readCategory(f) || undefined,date:f.date,split:f.split,participants:values.getAll('participant'),parts},identity);
        await openCircle(circle,identity);
      },'Save',el=>{
        if(kind==='payment') return;
        bindCategory(el);
        el.elements.category.required = false;
        const equal = el.querySelector('[data-equal]');
        const custom = el.querySelector('[data-custom]');
        el.elements.split.onchange=()=>{
          const isEqual = el.elements.split.value==='equal';
          equal.hidden = equal.disabled = !isEqual;
          custom.hidden = custom.disabled = isEqual;
          for (const field of custom.querySelectorAll('input')) field.disabled = isEqual;
          custom.querySelector('[data-split-label]').textContent = el.elements.split.value==='exact'?'Amount in ₹ per member':'Percentage per member';
        };
        el.elements.split.onchange();
      });
    };
    const names = data.members.map(member=>row(esc(member.name)+(member.active?'':' <small>Former member</small>'),
      circle.owner===identity && member.id!==identity && member.active?action('Remove',()=>form('Remove '+esc(member.name),
        '<p>This member loses access immediately. Earlier expenses and payments stay in the Circle history.</p>',async ()=>{
          await api(path+'/remove','POST',{member:member.id},identity);
          await openCircle(circle,identity);
        },'Remove member')):''));
    cloud.innerHTML=panel(esc(circle.name),'<div class="actions">'+action('All Circles',refresh)+action('Add expense',()=>change('expense'),true)+
      (active.length>1?action('Record payment',()=>change('payment')):'')+
      (circle.owner===identity?action('Invite member',()=>form('Invite member',input('Recipient account code','recipient'),async(f,el)=>{
        const result=await api(path+'/invite','POST',f,identity);
        el.querySelector('[role=alert]').insertAdjacentHTML('beforebegin','<label>Share this code with the recipient (expires in 48 hours)<input readonly value="'+esc(result.invitation)+'"></label>');
        el.querySelector('button[type=submit]').remove();
        return false;
      },'Create invitation')):'')+'</div>')+
      panel('Balances',list(suggestions.map(([from,to,n])=>row(esc(people.get(from))+' pays '+esc(people.get(to))+' · '+money(n),
        from===identity && activeIds.has(to)?action('Record payment',()=>change('payment',{recipient:to,amount:n})):'')), 'Everyone is settled.'))+
      panel('Shared expenses and payments',list(data.activity.map(e=>row('<strong>'+esc(e.note)+'</strong> · '+money(e.amount)+
        '<br><small>'+esc(people.get(e.author))+(e.kind==='payment'?' → '+esc(people.get(e.recipient))+' · '+(e.confirmed?'Confirmed':'Awaiting confirmation'):(e.category?' · '+esc(e.category):''))+
        ' · '+esc(e.expense_date ?? e.created.slice(0,10))+'</small>',e.kind==='payment'&&!e.confirmed&&e.recipient===identity?
        action('Confirm receipt',()=>form('Confirm receipt','<p>Confirm you received '+money(e.amount)+' from '+esc(people.get(e.author))+'.</p>',async ()=>{
          await api(path+'/confirm','POST',{event:e.id},identity);await openCircle(circle,identity);
        },'Confirm receipt')):'')), 'No shared expenses or payments.'))+
      panel('Members',list(names,'No members.'));
    if (prefillExpense) { clearShare(); change('expense',prefillExpense); }
  }
  async function refresh() {
    try {
      let identity;
      try {identity=(await api('session')).id;} catch(e) {if(e.status!==401) throw e;}
      if(!cloud.isConnected) return;
      await (route==='circles'?circles(identity):settings(identity));
    } catch(e) {
      if(cloud.isConnected) cloud.innerHTML=panel('Cloud access','<p>'+esc(navigator.onLine?e.message:'Cloud access resumes when you are online.')+'</p>');
    }
  }
  void refresh();
}

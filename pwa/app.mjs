
import {amount,balance,categoryFor,importPreview,isCleared,money,movement,payBill,plan,today,uid,validateLedger} from './ledger.mjs';
import {load,save} from './store.mjs';
import {renderCloud} from './sync.mjs';
import {categoryOptions,categoryIcon,customCategory} from './categories.mjs';
import {checkReceipts,downloadFile,prepareReceipt,privateBackup,readBackup} from './receipts.mjs';

const main = document.querySelector('main'), editor = document.querySelector('#editor'), notice = document.querySelector('#notice');
const routes = ['overview','ledger','plan','accounts','circles','settings'];
let state, filter = '', categoryFilter = '', kindFilter = '', monthFilter = '', selected = new Set(), timer, revisionBusy = false;
let renderedRoute, selecting = false, sharedExpense;
const openGroups = new Set();
const themeKey = 'keepaside-appearance';
function appearance(theme) {
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
}
try { appearance(localStorage.getItem(themeKey)); } catch { /* Use the system theme when storage is unavailable. */ }
const channel = 'BroadcastChannel' in window ? new BroadcastChannel('rupeeweave-updates') : null;
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const route = () => routes.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
const heading = (title,subtitle,action='') => '<div class="heading"><div><h1>'+title+'</h1>'+(subtitle?'<p class="muted">'+subtitle+'</p>':'')+'</div>'+action+'</div>';
const button = (label,action,id='',primary=false) => '<button type="button" '+(primary?'class="primary" ':'')+'data-action="'+action+'" data-id="'+esc(id)+'">'+label+'</button>';
const row = (left,right) => '<div class="row"><div>'+left+'</div><div class="actions">'+right+'</div></div>';
const panel = (title,content) => '<section class="panel"><h2>'+title+'</h2>'+content+'</section>';
const disclosure = (id,title,content) => '<details class="group" data-group="'+id+'" '+(openGroups.has(id)?'open':'')+'><summary>'+title+'</summary><div class="group-body">'+content+'</div></details>';
const list = (items,empty) => items.length ? '<ul class="items">'+items.map(item=>'<li>'+item+'</li>').join('')+'</ul>' : '<p class="muted">'+empty+'</p>';
const input = (label,key,value='',type='text',required=true,max=80) => '<label>'+label+'<input name="'+key+'" type="'+type+'" value="'+esc(value)+'" '+(required?'required ':'')+'maxlength="'+max+'"></label>';
const price = (label,key,value='',signed=false) => '<label>'+label+'<input name="'+key+'" inputmode="decimal" value="'+esc(value)+'" pattern="'+(signed?'-?':'')+'[0-9]{1,9}([.][0-9]{1,2})?" required></label>';
const choose = (label,key,options,value='') => '<label>'+label+'<select aria-label="'+esc(label)+'" name="'+key+'" required>'+options.map(([id,name])=>'<option value="'+esc(id)+'" '+(value===id?'selected':'')+'>'+esc(name)+'</option>').join('')+'</select></label>';
const categoryField = (ledger,kind,current,label='Category',placeholder) =>
  '<div>'+choose(label,'category',categoryOptions(ledger,kind,current,placeholder),current)+
  '<div data-custom-category hidden>'+input('Custom category','customCategory','')+'</div></div>';
function bindCategory(form) {
  const category = form.elements.category;
  if (!category) return;
  const custom = form.querySelector('[data-custom-category]');
  const update = () => {
    custom.hidden = form.elements.customCategory.disabled = category.value!==customCategory;
    if (!custom.hidden) form.elements.customCategory.focus();
  };
  if (category.options[0].textContent==='Leave as is') category.required = false;
  category.onchange = update;
  update();
}
const readCategory = f => f.category===customCategory ? f.customCategory.trim() : f.category;
const check = (label,key,value) => '<label class="check"><input type="checkbox" name="'+key+'" '+(value?'checked':'')+'>'+label+'</label>';
const asPrice = p => p == null ? '' : (p/100).toFixed(2);
const accounts = () => state.ledger.accounts.map(a=>[a.id,a.name]);
const transactionButton = () => button('<span aria-hidden="true">+</span> Add transaction','entry','',true);
const accountName = id => state.ledger.accounts.find(a=>a.id===id)?.name ?? '';
const errorText = e => e instanceof Error ? e.message : 'The operation could not be completed.';
function flash(text) {
  notice.textContent = text;
  clearTimeout(timer);
  timer = setTimeout(()=>{ notice.textContent = ''; },5500);
}
async function update(change, redraw=true) {
  if (revisionBusy) throw Error('A change is already being saved.');
  revisionBusy = true;
  const next = structuredClone(state);
  try {
    change(next);
    validateLedger(next.ledger);
    state = await save(next,state.version);
    channel?.postMessage(state.version);
  } finally { revisionBusy = false; }
  if (redraw) render();
}
const commit = (change,redraw) => update(next=>change(next.ledger),redraw);
let editorTrigger;
editor.addEventListener('close',async ()=>{
  if (editor.open) return;
  const content = editor.firstChild;
  if (editorTrigger && !editorTrigger.isConnected && document.activeElement===document.body) {
    main.focus({preventScroll:true});
  }
  editorTrigger = null;
  await Promise.allSettled(editor.getAnimations().map(animation=>animation.finished));
  if (!editor.open && editor.firstChild===content) editor.replaceChildren();
});
editor.addEventListener('cancel',event=>{
  if (editor.querySelector('[type=submit]:disabled')) event.preventDefault();
});
const upsert = (ledger,key,record) => {
  const index = ledger[key].findIndex(item=>item.id===record.id);
  if (index < 0) ledger[key].push(record);
  else ledger[key][index] = record;
};
function form(title,fields,onSave,label='Save',setup) {
  editor.innerHTML = '<form><h2 id="form-title">'+title+'</h2>'+fields+'<p role="alert"></p><footer class="actions form-actions"><button class="primary" type="submit">'+label+'</button><button type="button" data-cancel>Cancel</button></footer></form>';
  const element = editor.querySelector('form');
  const cancel = element.querySelector('[data-cancel]');
  cancel.onclick = () => editor.close();
  element.onsubmit = async event => {
    event.preventDefault();
    const submit = element.querySelector('button[type=submit]'), error = element.querySelector('[role=alert]');
    const before = timer;
    error.textContent = '';
    submit.disabled = cancel.disabled = true;
    try {
      if (await onSave(Object.fromEntries(new FormData(element)),element) !== false && editor.open && element.isConnected) {
        editor.close();
        if (timer===before && /^(Save|Remove|Delete)/.test(label)) flash(/^(Remove|Delete)/.test(label) ? 'Removed.' : 'Saved.');
      }
    }
    catch (e) { error.textContent = errorText(e); }
    finally { submit.disabled = cancel.disabled = false; }
  };
  setup?.(element);
  if (!editor.open) {
    editorTrigger = document.activeElement;
    editor.showModal();
  }
}
function addAccount(id) {
  const account = state.ledger.accounts.find(a=>a.id===id);
  form(account?'Edit account':'Add account','<div class="fields">'+input('Name','name',account?.name)+
    choose('Type','kind',[['bank','Bank'],['cash','Cash'],['card','Credit card']],account?.kind)+
    price('Starting balance (₹)','opening',asPrice(account?.opening ?? 0),true)+'</div><p class="muted" data-card-hint hidden>Use a minus sign for an amount you owe.</p>',
    f=>commit(l=>upsert(l,'accounts',{id:account?.id ?? uid(),name:f.name.trim(),kind:f.kind,opening:amount(f.opening,true)})),
    'Save',el=>{
      const hint = el.querySelector('[data-card-hint]');
      const updateHint = ()=>{hint.hidden=el.elements.kind.value!=='card';};
      el.elements.kind.onchange = updateHint;
      updateHint();
    });
}
function addEntry(id,template=false) {
  const item = state.ledger[template?'templates':'entries'].find(e=>e.id===id);
  const firstAccount = accounts().length ? null : {id:uid(),name:'Cash',kind:'cash',opening:0};
  const choices = firstAccount ? [[firstAccount.id,firstAccount.name]] : accounts();
  const kinds = [['expense','Expense'],['income','Income']];
  if (choices.length > 1) kinds.push(['transfer','Transfer']);
  form(item && !template?'Edit transaction':'Add transaction',
    '<fieldset class="kind-picker"><legend class="sr-only">Type</legend>'+kinds.map(([kind,label])=>
      '<label><input type="radio" name="kind" value="'+kind+'" '+((item?.kind ?? 'expense')===kind?'checked':'')+'><span>'+label+'</span></label>').join('')+'</fieldset>'+
    '<div class="entry-amount">'+price('Amount (₹)','amount',asPrice(item?.amount))+'</div>'+
    '<div class="fields entry-fields"><div data-category><label>Category<select name="category" aria-label="Category"></select></label>'+
    '<div data-custom-category hidden>'+input('Custom category','customCategory','')+'</div></div>'+
    '<div data-destination>'+choose('To account','to',choices,item?.to)+'</div>'+
    input('Merchant or note','note',item?.note,'text',false,240)+
    '<div '+(choices.length===1?'hidden':'')+'>'+choose('Account','account',choices,item?.account ?? choices[0][0])+'</div>'+
    input('Date','date',item?.date ?? today(),'date')+'</div>'+
    '<details class="entry-options"><summary>More options</summary><div class="fields">'+
    input('Tags','tags',item?.tags,'text',false,160)+check('Cleared','cleared',!template && item?.cleared)+
    '<div data-destination-clear>'+check('Destination account cleared','clearedTo',!template && (item?.clearedTo ?? item?.cleared))+'</div>'+
    input('Template name','template','','text',false)+
    '<label>Receipt image (optional)<input type="file" name="receipt" accept="image/jpeg,image/png,image/webp"></label></div></details>',
    async f=>{
      const id = !template && item ? item.id : uid();
      const receipt = f.receipt.size ? await prepareReceipt(f.receipt) : null;
      await update(next=>{
        const l = next.ledger;
        if (firstAccount) l.accounts.push(firstAccount);
        const category = f.kind==='transfer' ? 'Transfer' : readCategory(f) || categoryFor(l,f.note) || 'Uncategorized';
        if (f.category===customCategory && !readCategory(f)) throw Error('Enter a category name.');
        const entry = {kind:f.kind,account:f.account,to:f.kind==='transfer'?f.to:'',amount:amount(f.amount),
          note:f.note.trim(),category,tags:f.tags.trim()};
        const clearing = f.kind === 'transfer' ? {clearedTo:f.clearedTo==='on'} : {};
        upsert(l,'entries',{...entry,id,date:f.date,cleared:f.cleared==='on',...clearing});
        if (f.template.trim()) upsert(l,'templates',{...entry,id:uid(),name:f.template.trim()});
        if (receipt) {
          next.receipts[id] = receipt;
          checkReceipts(next.receipts);
        }
      });
    },'Save transaction',el=>{
      const category = el.elements.category;
      const custom = el.querySelector('[data-custom-category]');
      const destination = el.querySelector('[data-destination]');
      const destinationClear = el.querySelector('[data-destination-clear]');
      const categoryGroup = el.querySelector('[data-category]');
      const savedCategories = new Map(item && item.kind!=='transfer' ? [[item.kind,item.category]] : []);
      const showCustom = () => {
        custom.hidden = el.elements.customCategory.disabled = category.disabled || category.value!==customCategory;
      };
      const refresh = () => {
        const kind = el.elements.kind.value, transferring = kind==='transfer';
        destination.hidden = destinationClear.hidden = !transferring;
        el.elements.to.disabled = el.elements.clearedTo.disabled = !transferring;
        categoryGroup.hidden = category.disabled = transferring;
        if (transferring) {
          for (const option of el.elements.to.options) option.disabled = option.value===el.elements.account.value;
          if (el.elements.to.selectedOptions[0]?.disabled || !el.elements.to.value) {
            el.elements.to.value = [...el.elements.to.options].find(option=>!option.disabled).value;
          }
        } else {
          const current = savedCategories.get(kind) ?? '';
          category.replaceChildren(...categoryOptions(state.ledger,kind,current).map(([value,label])=>new Option(label,value,false,value===current)));
        }
        showCustom();
      };
      el.querySelector('.kind-picker').onchange = refresh;
      el.elements.account.onchange = refresh;
      category.onchange = () => {
        savedCategories.set(el.elements.kind.value,category.value);
        showCustom();
        if (!custom.hidden) el.elements.customCategory.focus();
      };
      el.elements.amount.setAttribute('autofocus','');
      refresh();
    });
}
const sorts = (a,b) => b.date.localeCompare(a.date) || b.id.localeCompare(a.id);
const entryLabel = e => '<span class="entry-icon" aria-hidden="true">'+categoryIcon(e.category)+'</span><span><strong>'+esc(e.note || e.category)+'</strong><br><small>'+esc([e.date,accountName(e.account),e.kind==='transfer'?'→ '+accountName(e.to):e.category,e.tags,e.kind==='transfer'?(e.cleared && isCleared(e,e.to)?'Both cleared':''):(e.cleared?'Cleared':'')] .filter(Boolean).join(' · '))+'</small></span>';
const entryAmount = e => '<strong class="amount-'+e.kind+'">'+({expense:'−',income:'+',transfer:''}[e.kind])+money(e.amount)+'</strong>';
function spending(entries,date) {
  const totals = new Map();
  for (const entry of entries) {
    if (entry.kind!=='expense' || entry.date.slice(0,7)!==date.slice(0,7) || entry.date>date) continue;
    totals.set(entry.category,(totals.get(entry.category) ?? 0)+entry.amount);
  }
  const categories = [...totals].sort((a,b)=>b[1]-a[1] || a[0].localeCompare(b[0]));
  if (!categories.length) return '<p class="muted">This month’s expenses will appear here by category.</p>';
  const total = categories.reduce((sum,[,value])=>sum+value,0);
  const chart = categories.length>5
    ? [...categories.slice(0,5),['Remaining categories',categories.slice(5).reduce((sum,[,value])=>sum+value,0)]]
    : categories;
  return '<div class="chart">'+chart.map(([name,value])=>{
    const share = Math.round(value/total*100);
    return '<details><summary><span>'+esc(name)+'<strong>'+money(value)+'</strong></span>'+
      '<progress aria-label="'+esc(name)+' share of spending" max="'+total+'" value="'+value+'"></progress></summary>'+
      '<p class="muted">'+share+'% of '+money(total)+' spent this month</p></details>';
  }).join('')+'</div>';
}
function overview() {
  const ledger = state.ledger, date = today(), month = date.slice(0,7);
  const totals = {income:0, expense:0};
  for (const entry of ledger.entries) {
    if (entry.kind!=='transfer' && entry.date.slice(0,7)===month && entry.date<=date) totals[entry.kind] += entry.amount;
  }
  const total = ledger.accounts.reduce((sum,account)=>sum+balance(ledger,account,date),0);
  const period = new Intl.DateTimeFormat('en-IN',{month:'long',year:'numeric'}).format(new Date(date+'T12:00:00'));
  return heading('Personal','',transactionButton())+
    '<section class="balance-card" aria-labelledby="balance-title"><div class="balance-top"><h2 id="balance-title">Balance</h2><strong>'+money(total)+'</strong></div>'+
    '<div class="balance-period">'+esc(period)+'</div><dl class="month-totals">'+
    '<div><dt>Income</dt><dd>'+money(totals.income)+'</dd></div><div><dt>Expenses</dt><dd>'+money(totals.expense)+'</dd></div></dl></section>';
}
function accountsPage() {
  const date = today(), ledger = state.ledger;
  return '<a class="back" href="#settings">‹ Settings</a>'+heading('Accounts','',button('Add account','account','',true))+
    list(ledger.accounts.map(a=>row('<strong>'+esc(a.name)+'</strong><br><small>'+money(balance(ledger,a,date,true))+' cleared</small>',
      '<strong>'+money(balance(ledger,a,date))+'</strong>'+button('Edit','account',a.id)+button('Reconcile','reconcile',a.id))),
    'Add a bank, cash or card account.');
}
function ledgerRows() {
  const entries = state.ledger.entries.filter(e=>[e.note,e.category,e.tags,accountName(e.account)].some(v=>v.toLowerCase().includes(filter.toLowerCase()))
    && (!categoryFilter || e.category===categoryFilter) && (!kindFilter || e.kind===kindFilter)
    && (!monthFilter || e.date.startsWith(monthFilter)));
  return list(entries.toSorted(sorts).map(e=>row(
    (selecting?'<label class="check entry-label"><input type="checkbox" data-select="'+e.id+'" '+(selected.has(e.id)?'checked':'')+
      ' aria-label="Select '+esc(e.note||e.category)+'">'+entryLabel(e)+'</label>':'<div class="entry-label">'+entryLabel(e)+'</div>'),
    entryAmount(e)+(!selecting?button('Edit','entry',e.id)+(state.receipts[e.id]?button('Receipt','receipt-view',e.id):'')+
      (e.kind==='expense' && navigator.onLine?button('Share','share',e.id):''):''))),
  filter || categoryFilter || kindFilter || monthFilter ? 'No transactions match.' : 'Your transactions will appear here.');
}
function ledgerPage() {
  const categories = [...new Set(state.ledger.entries.map(e=>e.category))].sort();
  return heading('Transactions','',transactionButton())+
    (state.ledger.entries.length?'<div class="transaction-tools">'+input('Search transactions','search',filter,'search',false)+
      choose('Category','categoryFilter',[['','All categories'],...categories.map(c=>[c,c])],categoryFilter)+'</div>'+
      '<div class="actions transaction-actions">'+button(selecting?'Done':'Select','select-mode')+(selecting?button('Edit selected','bulk'):'')+'</div>':'')+
    (categories.length?disclosure('history-filters','More filters','<div class="fields">'+
      choose('Type','kindFilter',[['','All types'],['expense','Expenses'],['income','Income'],['transfer','Transfers']],kindFilter)+
      input('Month','monthFilter',monthFilter,'month',false)+'</div>'):'')+
    '<div id="results">'+ledgerRows()+'</div>'+
    (state.ledger.templates.length?disclosure('templates','Templates',list(state.ledger.templates.map(t=>row(esc(t.name),
      button('Use','template',t.id)+button('Delete','remove','templates/'+t.id))),'')):'');
}
const planning = {
  budgets:{title:'Category budgets',one:'budget',fields:(r)=>categoryField(state.ledger,'expense',r.category)+price('Monthly cap (₹)','amount',asPrice(r.amount))+
    input('First month','start',r.start ?? today().slice(0,7),'month')+check('Carry over unused budget','rollover',r.rollover),
  read:f=>({category:readCategory(f),amount:amount(f.amount),start:f.start,rollover:f.rollover==='on'}),
  detail:r=>esc(r.category)+'<br><small>'+money(r.spent)+' of '+money(r.cap)+' used</small>'},
  goals:{title:'Savings goals',one:'goal',fields:r=>input('Name','name',r.name)+price('Target (₹)','target',asPrice(r.target))+price('Reserved (₹)','saved',asPrice(r.saved ?? 0)),
  read:f=>({name:f.name.trim(),target:amount(f.target),saved:amount(f.saved)}),
  detail:r=>esc(r.name)+'<br><small>'+money(r.saved)+' of '+money(r.target)+' reserved</small>'},
  bills:{title:'Bills',one:'bill',fields:r=>input('Name','name',r.name)+price('Amount due (₹)','amount',asPrice(r.amount))+
    input('Next due date','due',r.due ?? today(),'date')+choose('Repeat','repeat',[['once','Once'],['monthly','Monthly']],r.repeat),
  read:(f,r)=>({name:f.name.trim(),amount:amount(f.amount),due:f.due,repeat:f.repeat,anchor:f.due===r.due?r.anchor:Number(f.due.slice(-2))}),
  detail:r=>'<strong>'+esc(r.name)+'</strong><br><small>'+money(r.amount)+' · '+esc(r.due)+(r.due<today()?' · Overdue':'')+'</small>'},
  rules:{title:'Category rules',one:'rule',fields:r=>input('When note contains','match',r.match)+categoryField(state.ledger,'',r.category,'Use category'),
  read:f=>({match:f.match.trim(),category:readCategory(f)}),detail:r=>esc(r.match)+' → '+esc(r.category)},
};
function planPage() {
  const projection = plan(state.ledger,today());
  return heading('Plan','')+
    ['bills','budgets','goals','rules'].map(key=>{
      const config = planning[key], records = key==='budgets'?projection.budgets:state.ledger[key];
      return disclosure('plan-'+key,config.title,list(records.map(r=>row(config.detail(r),
        (key==='bills'?button('Record payment','pay',r.id):'')+button('Edit','plan-edit',key+'/'+r.id)+button('Delete','remove',key+'/'+r.id))), '')+
        button('Add '+config.one,'plan-edit',key));
    }).join('')+
    (state.ledger.entries.length?disclosure('spending','Spending by category',spending(state.ledger.entries,today())):'');
}
function settings() {
  return heading('Settings','')+
    '<a class="settings-link" href="#accounts">Accounts <span aria-hidden="true">›</span></a>'+
    panel('Appearance','<div class="fields">'+choose('Theme','theme',[['system','System'],['light','Light'],['dark','Dark']],document.documentElement.dataset.theme ?? 'system')+'</div>')+
    '<div id="cloud"></div>'+
    disclosure('settings-data','Backups and files','<div class="actions">'+button('Download backup','backup')+button('Restore backup','restore')+
      button('Import CSV','csv')+button('Export transactions CSV','export-csv')+'</div>')+
    disclosure('settings-receipts','Receipts',list(Object.keys(state.receipts).map(id=>{
      const entry = state.ledger.entries.find(item=>item.id===id);
      return row(esc(entry?.note || entry?.category || 'Receipt from an earlier transaction'),button('View','receipt-view',id)+button('Remove','receipt-remove',id));
    }), 'No receipts stored on this device.'))+
    disclosure('settings-install','Install Keepaside','<p>On Android, choose Install or Add to Home screen in the browser menu. On iPhone, use Safari’s Share menu and choose Add to Home Screen.</p>');
}
function render() {
  const current = route(), changed = renderedRoute!==current;

  renderedRoute = current;
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === '#'+(current==='accounts'?'settings':current)) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
  const connection = document.querySelector('#connection');
  connection.textContent = navigator.onLine ? '' : 'Offline';
  connection.toggleAttribute('data-offline',!navigator.onLine);
  main.classList.toggle('route-enter',changed);
  main.innerHTML = {overview,ledger:ledgerPage,plan:planPage,accounts:accountsPage,settings,circles:()=>heading('Circles','')+'<div id="cloud"></div>'}[current]();
  main.setAttribute('aria-busy','false');
  if (current==='settings') {
    main.querySelector('[name=theme]').onchange = event=>{
      const theme = event.target.value;
      appearance(theme);
      try { localStorage.setItem(themeKey,theme); } catch { flash('Theme changed for this session.'); }
    };
  }
  if (current==='ledger') {
    const search = main.querySelector('[name=search]');
    if (search) search.oninput = event => {filter=event.target.value; main.querySelector('#results').innerHTML=ledgerRows();};
    const category = main.querySelector('[name=categoryFilter]');
    if (category) category.onchange = event => {categoryFilter=event.target.value; main.querySelector('#results').innerHTML=ledgerRows();};
    const kind = main.querySelector('[name=kindFilter]'), month = main.querySelector('[name=monthFilter]');
    if (kind) kind.onchange = event=>{kindFilter=event.target.value; main.querySelector('#results').innerHTML=ledgerRows();};
    if (month) month.onchange = event=>{monthFilter=event.target.value; main.querySelector('#results').innerHTML=ledgerRows();};
    main.querySelector('#results').onchange = event => {
      const id = event.target.dataset.select;
      if (id) event.target.checked?selected.add(id):selected.delete(id);
    };
  }
  const cloud = document.querySelector('#cloud');
  if (cloud) {
    cloud.innerHTML = '<div class="skeleton skeleton-tile" aria-hidden="true"></div>';
    renderCloud({cloud,route:current,getState:()=>state,update,form,button,panel,list,row,esc,input,choose,price,flash,categoryField,bindCategory,readCategory,
      sharedExpense,clearShare:()=>{sharedExpense=undefined;}});
  }
}
const actions = {
  'select-mode'() { selecting = !selecting; selected.clear(); render(); main.querySelector('[data-action="select-mode"]')?.focus(); },
  share(id) {
    sharedExpense = state.ledger.entries.find(entry=>entry.id===id);
    location.hash = 'circles';
  },
  account:addAccount, entry:addEntry, template:id=>addEntry(id,true),
  reconcile(id) {
    const account = state.ledger.accounts.find(a=>a.id===id);
    form('Reconcile '+esc(account.name),'<div class="fields">'+
      input('Statement date','date',today(),'date')+price('Statement closing balance (₹)','closing','',true)+
      '</div><p id="reconcile-result" role="status"></p><fieldset><legend>Uncleared entries</legend><div data-matches></div></fieldset>',(f,el)=>{
      const ids = new Set(new FormData(el).getAll('match'));
      return commit(ledger=>{
        for (const entry of ledger.entries) {
          if (!ids.has(entry.id) || entry.date > f.date || !movement(entry,id)) continue;
          if (entry.kind === 'transfer' && entry.to === id) entry.clearedTo = true;
          else {
            if (entry.kind === 'transfer') entry.clearedTo = isCleared(entry,entry.to);
            entry.cleared = true;
          }
        }
      });
    },'Mark selected cleared',el=>{
      const matches = el.querySelector('[data-matches]');
      const summary = el.querySelector('#reconcile-result');
      const showDifference = ()=>{
        const ledger = state.ledger, date = el.elements.date.value;
        const selected = new Set(new FormData(el).getAll('match'));
        const checked = ledger.entries.filter(e=>selected.has(e.id)).reduce((sum,e)=>sum+movement(e,id),0);
        const subtotal = balance(ledger,account,date,true) + checked;
        let text = 'Cleared balance ' + money(subtotal);
        if (el.elements.closing.value && el.elements.closing.validity.valid) {
          const delta = amount(el.elements.closing.value,true) - subtotal;
          text += delta === 0 ? ' · Matches statement' : ' · Difference ' + money(delta);
        }
        summary.textContent = text;
      };
      const showMatches = ()=>{
        const entries = state.ledger.entries.filter(e=>e.date<=el.elements.date.value && movement(e,id) && !isCleared(e,id)).toSorted(sorts);
        matches.innerHTML = list(entries.slice(0,100).map(entry=>'<label class="check"><input name="match" type="checkbox" value="'+entry.id+'">'+
          esc(entry.date+' · '+(entry.note || entry.category)+' · '+money(movement(entry,id)))+'</label>'),'No uncleared entries by this date.');
        if (entries.length > 100) matches.insertAdjacentHTML('beforeend','<p class="muted">Showing the most recent 100 uncleared entries.</p>');
        showDifference();
      };
      el.elements.date.onchange = showMatches;
      el.elements.closing.oninput = showDifference;
      matches.onchange = showDifference;
      showMatches();
    });
  },
  'receipt-view'(id) {
    const data = state.receipts[id];
    if (!data) throw Error('Receipt unavailable.');
    editor.innerHTML = '<h2 id="form-title">Receipt</h2><img class="receipt-image" alt="Saved receipt" src="'+esc(data)+'">'+
      '<div class="actions"><a class="button" href="'+esc(data)+'" download="keepaside-receipt.jpg">Download image</a><button type="button" data-close>Close</button></div>';
    editor.querySelector('[data-close]').onclick = ()=>editor.close();
    editorTrigger = document.activeElement;
    editor.showModal();
  },
  'receipt-remove'(id) {
    form('Remove receipt','<p>Remove this image from the device. The transaction remains in your ledger.</p>',
      ()=>update(next=>{delete next.receipts[id];}),'Remove receipt');
  },
  'plan-edit'(value) {
    const [key,id] = value.split('/'), config = planning[key], item = state.ledger[key].find(r=>r.id===id) ?? {};
    form((id?'Edit ':'Add ')+config.one,'<div class="fields">'+config.fields(item)+'</div>',
      f=>commit(l=>upsert(l,key,{id:id ?? uid(),...config.read(f,item)})),'Save',bindCategory);
  },
  pay(id) {
    if (!accounts().length) {addAccount(); return;}
    form('Record bill payment','<div class="fields">'+choose('Paid from','account',accounts())+input('Payment date','date',today(),'date')+'</div>',
      f=>commit(l=>payBill(l,l.bills.find(b=>b.id===id),f.account,f.date)));
  },
  remove(value) {
    const [key,id] = value.split('/');
    form('Delete item','<p>Remove this item from your ledger?</p>',()=>commit(l=>{l[key]=l[key].filter(r=>r.id!==id);}), 'Delete');
  },
  bulk() {
    if (!selected.size) {flash('Select at least one transaction.'); return;}
    form('Edit '+selected.size+' selected','<div class="fields">'+categoryField(state.ledger,'','','New category','Leave as is')+
      input('Replace tags','tags','','text',false,160)+choose('Statement status','cleared',[['keep','Leave as is'],['yes','Mark cleared'],['no','Mark uncleared']])+
      choose('Action','action',[['edit','Update selected'],['delete','Delete selected']])+'</div>',async f=>{
      await commit(l=>{
        if(f.action==='delete') l.entries=l.entries.filter(e=>!selected.has(e.id));
        else for (const e of l.entries.filter(e=>selected.has(e.id))) {
          if(readCategory(f) && e.kind!=='transfer') e.category=readCategory(f);
          if(f.tags.trim()) e.tags=f.tags.trim();
          if(f.cleared!=='keep') {
            e.cleared=f.cleared==='yes';
            if (e.kind==='transfer') e.clearedTo=e.cleared;
          }
        }
      },false);
      selected.clear(); render();
    },'Apply',bindCategory);
  },
  csv() {
    if (!accounts().length) { addAccount(); return; }
    let preview;
    form('Import transaction CSV','<p>Use Date (YYYY-MM-DD) and Amount. Optional columns are Type, Category, and Note or Description. Without Type, negative amounts are expenses and positive amounts are income.</p><div class="fields">'+
      choose('Account','account',accounts())+'<label>CSV file<input type="file" name="file" accept=".csv,text/csv" required></label></div><div id="preview"></div>', async (f,el)=>{
      if(!preview) {
        if(f.file.size>2_000_000) throw Error('Choose a CSV file smaller than 2 MB.');
        preview = importPreview(state.ledger,await f.file.text(),f.account);
        const ready = preview.filter(p=>p.status==='ready').length;
        el.querySelector('#preview').innerHTML = '<p>'+ready+' ready · '+preview.filter(p=>p.status==='duplicate').length+' duplicates · '+preview.filter(p=>p.status==='invalid').length+' invalid</p>'+
          list(preview.slice(0,10).map(p=>esc('Row '+p.line+' · '+p.status+(p.entry?' · '+p.entry.date+' · '+money(p.entry.amount)+' · '+p.entry.note:''))), 'No rows found.');
        el.querySelector('button[type=submit]').textContent='Import '+ready+' rows';
        return false;
      }
      const current = importPreview(state.ledger,await f.file.text(),f.account);
      if(current.map(p=>p.status).join()!==preview.map(p=>p.status).join()) throw Error('The ledger changed. Reopen the import to refresh the preview.');
      await commit(l=>l.entries.push(...current.filter(p=>p.status==='ready').map(p=>p.entry)));
      flash('CSV import complete.');
    },'Preview',el=>{el.onchange=()=>{preview=null;el.querySelector('#preview').replaceChildren();el.querySelector('button[type=submit]').textContent='Preview';};});
  },
  'export-csv'() {
    const text = value => {
      const clean = /^[\s]*[-+=@]/.test(value) ? "'" + value : value;
      return '"' + clean.replace(/"/g,'""') + '"';
    };
    const lines = ['Date,Type,Amount,Category,Note,Account,To Account,Tags,Cleared,Destination Cleared',...state.ledger.entries.toSorted(sorts).map(e=>
      [e.date,e.kind,asPrice(e.amount),text(e.category),text(e.note),text(accountName(e.account)),text(accountName(e.to)),text(e.tags),e.cleared?'Yes':'No',e.kind==='transfer'?(isCleared(e,e.to)?'Yes':'No'):''].join(','))];
    const url = URL.createObjectURL(new Blob(['\uFEFF'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'}));
    const link=document.createElement('a'); link.href=url; link.download='keepaside-transactions-'+today()+'.csv'; link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  },
  backup() {
    downloadFile(JSON.stringify(privateBackup(state),null,2),'application/json','keepaside-'+today()+'.json');
  },
  restore() {
    let preview;
    form('Restore a Keepaside backup','<p>Download a backup first. Restoring replaces this device’s ledger and receipt archive.</p><label>JSON backup<input type="file" name="backup" accept=".json,application/json" required></label><p id="backup-preview"></p>',async (f,el)=>{
      if (!preview) {
        if (f.backup.size>24_000_000) throw Error('Choose a backup smaller than 24 MB.');
        preview=readBackup(JSON.parse(await f.backup.text()));
        el.querySelector('#backup-preview').textContent=preview.ledger.accounts.length+' accounts, '+preview.ledger.entries.length+' transactions and '+Object.keys(preview.receipts).length+' receipts are ready to restore.';
        el.querySelector('button[type=submit]').textContent='Replace ledger';
        return false;
      }
      await update(next=>{next.ledger=preview.ledger;next.receipts=preview.receipts;});
      flash('Backup restored.');
    },'Preview',el=>{el.onchange=()=>{preview=null;el.querySelector('#backup-preview').textContent='';el.querySelector('button[type=submit]').textContent='Preview';};});
  },
};
main.addEventListener('toggle', event=>{
  const group = event.target.dataset?.group;
  if (group) event.target.open ? openGroups.add(group) : openGroups.delete(group);
},true);
main.addEventListener('click', event=>{
  const target = event.target.closest('[data-action]');
  if (!target || !actions[target.dataset.action]) return;
  try {actions[target.dataset.action](target.dataset.id);}
  catch(e) {flash(errorText(e));}
});
document.querySelector('.skip').addEventListener('click',event=>{event.preventDefault(); main.focus();});
try {
  state = await load();
  render();
  addEventListener('hashchange',()=>{
    if (route()!=='circles') sharedExpense=undefined;
    render(); main.focus({preventScroll:true}); window.scrollTo(0,0);
  });
  addEventListener('online',render);
  addEventListener('offline',render);
  channel?.addEventListener('message',async ()=>{if (!revisionBusy) {state=await load();render();}});
  navigator.serviceWorker?.register('./sw.js').catch(()=>flash('Offline installation could not be set up.'));
} catch(e) {
  main.setAttribute('aria-busy','false');
  main.textContent = errorText(e);
}

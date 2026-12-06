
export const newLedger = () => ({ schema: 1, accounts: [], entries: [], budgets: [], goals: [], bills: [], rules: [], templates: [] });
export const uid = () => crypto.randomUUID();
export const today = (now = new Date()) => new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
export const money = (paise) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(paise / 100);
export function amount(value, signed = false) {
  const text = String(value).trim();
  if (!/^-?\d{1,9}(\.\d{1,2})?$/.test(text) || (!signed && text.startsWith('-'))) throw Error('Enter an amount with up to two decimal places.');
  const [whole, fraction = ''] = text.replace('-', '').split('.');
  return (Number(whole) * 100 + Number(fraction.padEnd(2, '0'))) * (text.startsWith('-') ? -1 : 1);
}
export const validDate = v => typeof v === 'string' && /^(19|20)\d\d-\d\d-\d\d$/.test(v) && Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0, 10) === v;
export const validId = v => typeof v === 'string' && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(v);
export const whole = v => Number.isSafeInteger(v) && Math.abs(v) < 100_000_000_000;
export const positive = v => whole(v) && v > 0;
const str = (v, n = 80) => typeof v === 'string' && v.length <= n;
const name = v => str(v) && v.trim().length > 0;
const entryFields = 'kind amount account to category note tags';
export function validateLedger(data) {
  if (!data || data.schema !== 1 || !Array.isArray(data.accounts)) throw Error('Unsupported ledger format.');
  const accounts = new Set(data.accounts.map(a => a?.id));
  const entry = e => ['income','expense','transfer'].includes(e.kind) && positive(e.amount) && accounts.has(e.account)
    && (e.kind === 'transfer' ? accounts.has(e.to) && e.to !== e.account : e.to === '')
    && name(e.category) && str(e.note, 240) && str(e.tags, 160);
  const checks = {
    accounts: ['name kind opening', a => name(a.name) && ['cash','bank','card'].includes(a.kind) && whole(a.opening)],
    entries: [entryFields + ' date cleared clearedTo', e => entry(e) && validDate(e.date) && typeof e.cleared === 'boolean' &&
      (!Object.hasOwn(e,'clearedTo') || (e.kind === 'transfer' && typeof e.clearedTo === 'boolean'))],
    budgets: ['category amount start rollover', b => name(b.category) && positive(b.amount) && /^20\d\d-(0[1-9]|1[0-2])$/.test(b.start) && typeof b.rollover === 'boolean'],
    goals: ['name target saved', g => name(g.name) && positive(g.target) && whole(g.saved) && g.saved >= 0 && g.saved <= g.target],
    bills: ['name amount due repeat anchor', b => name(b.name) && positive(b.amount) && validDate(b.due) && ['once','monthly'].includes(b.repeat) && Number.isInteger(b.anchor) && b.anchor >= 1 && b.anchor <= 31],
    rules: ['match category', r => name(r.match) && name(r.category)],
    templates: [entryFields + ' name', t => name(t.name) && entry(t)],
  };
  if (Object.keys(data).some(key => key !== 'schema' && !Object.hasOwn(checks, key))) throw Error('Unsupported ledger field.');
  for (const [key,[fields,check]] of Object.entries(checks)) {
    const rows = data[key], allowed = new Set(('id ' + fields).split(' '));
    if (!Array.isArray(rows) || rows.length > (key === 'entries' ? 10000 : 250) ||
        new Set(rows.map(r => r?.id)).size !== rows.length ||
        rows.some(r => !validId(r?.id) || !Object.keys(r).every(k => allowed.has(k)) || !check(r))) throw Error('Check the ' + key + ' in this ledger.');
  }
  if (new Set(data.budgets.map(b => b.category.toLowerCase())).size !== data.budgets.length) throw Error('Set one budget per category.');
  return data;
}
export function balance(ledger, account, through, cleared = false) {
  return ledger.entries.reduce((total, e) => {
    if (e.date > through || (cleared && !isCleared(e,account.id))) return total;
    return total + movement(e,account.id);
  }, account.opening);
}
export function isCleared(entry, account) {
  return entry.kind === 'transfer' && entry.to === account ? entry.clearedTo ?? entry.cleared : entry.cleared;
}
export function movement(entry, account) {
  if (entry.account === account) return entry.kind === 'income' ? entry.amount : -entry.amount;
  return entry.kind === 'transfer' && entry.to === account ? entry.amount : 0;
}
export function nextMonth(day, anchor = Number(day.slice(-2))) {
  const [year, month] = day.split('-').map(Number);
  const last = new Date(Date.UTC(year, month + 1, 0));
  last.setUTCDate(Math.min(anchor, last.getUTCDate()));
  return last.toISOString().slice(0, 10);
}
export function plan(ledger, date) {
  const month = date.slice(0, 7), next = nextMonth(month + '-01');
  const liquid = new Set(ledger.accounts.filter(a => a.kind !== 'card').map(a => a.id));
  const cash = ledger.accounts.filter(a => liquid.has(a.id)).reduce((sum,a) => sum + balance(ledger,a,date),0);
  const debt = ledger.accounts.filter(a => !liquid.has(a.id)).reduce((sum,a) => sum + Math.max(0,-balance(ledger,a,date)),0);
  const monthIndex = m => Number(m.slice(0,4)) * 12 + Number(m.slice(5,7));
  const due = ledger.bills.filter(b => b.due < next).reduce((sum,b) => {
    const count = b.repeat === 'monthly' ? monthIndex(next) - monthIndex(b.due) : 1;
    return sum + b.amount * count;
  },0);
  const reserved = ledger.goals.reduce((sum,g) => sum + g.saved,0);
  const planned = ledger.entries.filter(e => e.date > date && e.date < next).reduce((sum,e) => {
    if (e.kind === 'transfer') return sum + e.amount * (Number(liquid.has(e.to)) - Number(liquid.has(e.account)));
    return sum + (liquid.has(e.account) ? e.amount * (e.kind === 'income' ? 1 : -1) : 0);
  },0);
  const budgets = ledger.budgets.map(b => {
    const elapsed = monthIndex(month) - monthIndex(b.start);
    const expenses = ledger.entries.filter(e => e.kind === 'expense' && e.category.toLowerCase() === b.category.toLowerCase());
    const spent = expenses.filter(e => e.date.startsWith(month) && e.date <= date).reduce((sum,e) => sum + e.amount,0);
    const prior = expenses.filter(e => e.date.slice(0,7) >= b.start && e.date.slice(0,7) < month).reduce((sum,e) => sum + e.amount,0);
    const cap = elapsed < 0 ? 0 : b.amount + (b.rollover ? Math.max(0,elapsed * b.amount - prior) : 0);
    return { ...b, cap, spent };
  });
  return {cash,debt,due,reserved,budgets,forecast:cash + planned - due,safe:Math.max(0,cash - debt - due - reserved)};
}
export function payBill(ledger, bill, account, date) {
  ledger.entries.push({id:uid(),kind:'expense',amount:bill.amount,account,to:'',category:'Bills',note:bill.name,tags:'',date,cleared:false});
  if (bill.repeat === 'once') ledger.bills = ledger.bills.filter(b => b.id !== bill.id);
  else bill.due = nextMonth(bill.due,bill.anchor);
}
export const categoryFor = (ledger, text) => ledger.rules.find(r => text.toLowerCase().includes(r.match.toLowerCase()))?.category;
export function allocateSplit(total, parts, mode) {
  const ordered = Object.entries(parts).sort(([a],[b])=>a.localeCompare(b,'en'));
  if (!positive(total) || !ordered.length || (mode==='equal' && total<ordered.length) ||
      ordered.some(([id,value])=>!validId(id) || !positive(value))) throw Error('Enter valid split shares.');
  if (mode === 'equal') {
    const base = Math.floor(total / ordered.length);
    return Object.fromEntries(ordered.map(([id],index)=>[id,base + (index < total % ordered.length ? 1 : 0)]));
  }
  const sum = ordered.reduce((current,[,value])=>current+value,0);
  if (mode === 'exact' && sum === total) return Object.fromEntries(ordered);
  if (mode !== 'percent' || sum !== 10000) throw Error(mode==='exact'?'Exact shares must add up to the expense.':'Percentages must add up to 100%.');
  const weighted = ordered.map(([id,weight])=>({id,share:Math.floor(total*weight/10000),remainder:total*weight%10000}));
  const extra = total - weighted.reduce((current,part)=>current+part.share,0);
  weighted.sort((a,b)=>b.remainder-a.remainder || a.id.localeCompare(b.id,'en'));
  return Object.fromEntries(weighted.map(({id,share},index)=>[id,share+Number(index<extra)]));
}
export function parseCsv(input) {
  const rows = [];
  let row = [], field = '', quoted = false, closed = false;
  const end = () => { row.push(field); field = ''; closed = false; };
  const newline = () => { end(); if (row.some(Boolean)) rows.push(row); row = []; };
  for (const ch of input.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n')) {
    if (quoted) {
      if (ch === '"') { quoted = false; closed = true; } else field += ch;
    } else if (ch === '"' && closed) {
      quoted = true; closed = false; field += '"';
    } else if (ch === '"' && field === '') quoted = true;
    else if (ch === ',') end();
    else if (ch === '\n') newline();
    else if (closed || ch === '"') throw Error('Malformed CSV quotation.');
    else field += ch;
  }
  if (quoted) throw Error('A quoted CSV field was left open.');
  newline();
  return rows;
}
export function importPreview(ledger, input, account) {
  const [headers,...rows] = parseCsv(input);
  const columns = headers?.map(h => h.trim().toLowerCase()) ?? [];
  if (!['date','amount'].every(k => columns.includes(k)) || !ledger.accounts.some(a => a.id === account)) throw Error('Choose an account and provide Date and Amount columns.');
  if (rows.length > 5000) throw Error('Import at most 5,000 rows at a time.');
  const key = e => JSON.stringify([e.account,e.date,e.kind,e.amount,e.note.trim().toLowerCase()]);
  const saved = new Map(), seen = new Map();
  for (const e of ledger.entries) saved.set(key(e), 1 + (saved.get(key(e)) ?? 0));
  return rows.map((row,index) => {
    try {
      const get = k => row[columns.indexOf(k)]?.trim() || '';
      const date = get('date'), signed = amount(get('amount'),true);
      const kind = (get('type') || (signed < 0 ? 'expense' : 'income')).toLowerCase();
      const note = get('note') || get('description') || get('merchant');
      const category = get('category') || categoryFor(ledger,note) || 'Uncategorized';
      if (row.length !== columns.length || !validDate(date) || !signed || !['income','expense'].includes(kind)
          || (signed < 0 && kind === 'income') || !str(note,240) || !name(category)) throw Error();
      const entry = {id:uid(),date,amount:Math.abs(signed),kind,category,note,account,cleared:false,tags:'',to:''};
      const occurrence = 1 + (seen.get(key(entry)) ?? 0);
      seen.set(key(entry),occurrence);
      return {line:index+2,status:occurrence <= (saved.get(key(entry)) ?? 0) ? 'duplicate' : 'ready',entry};
    } catch { return {line:index+2,status:'invalid'}; }
  });
}

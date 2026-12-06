const expenses = [
  ['Food','🍽️'], ['Groceries','🛒'], ['Rent','🏠'], ['Bills','🧾'], ['Transport','🚌'],
  ['Shopping','🛍️'], ['Health','✚'], ['Education','📚'], ['Entertainment','🎟️'], ['Other','•••'],
];
const income = [
  ['Allowance','👛'], ['Salary','💼'], ['Scholarship','🎓'], ['Gift','🎁'], ['Other Income','↓'],
];
const shapes = new Map([...expenses,...income,['Transfer','⇄'],['Uncategorized','•']]);
export const categoryIcon = name => shapes.get(name) ?? '◇';
export const customCategory = 'custom:'.padEnd(81,'-');

export function categoryOptions(ledger,kind,current='',placeholder='Choose a category') {
  const defaults = kind==='income' ? income : kind==='expense' ? expenses : [...expenses,...income];
  const saved = [...ledger.entries,...ledger.templates]
    .filter(entry=>entry.category && entry.kind!=='transfer' && (!kind || entry.kind===kind)).map(entry=>entry.category);
  if (kind!=='income') saved.push(...ledger.budgets.map(budget=>budget.category));
  const names = new Set([...defaults.map(([name])=>name),...saved,current]);
  names.delete('');
  return [['',placeholder],...[...names].map(name=>[name,categoryIcon(name)+'  '+name]),[customCategory,'＋  Custom category']];
}

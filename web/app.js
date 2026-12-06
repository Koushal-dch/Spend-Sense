"use strict";

const root = document.querySelector("#app");
const sheet = document.querySelector("#sheet");
const toastRegion = document.querySelector("#toast-region");
const incomingKey = location.hash.slice(1);
if (incomingKey) {
  sessionStorage.setItem("spendsense-window-key", incomingKey);
  window.history.replaceState(null, "", location.pathname);
}
const key = incomingKey || sessionStorage.getItem("spendsense-window-key") || "";
const expenseCats = ["Food", "Groceries", "Rent", "Bills", "Transport", "Shopping", "Health", "Education", "Entertainment", "Other"];
const incomeCats = ["Allowance", "Salary", "Scholarship", "Gift", "Other Income"];
const pages = {
  personal: [["overview", "Overview", "◫"], ["history", "History", "≡"],
             ["insights", "Insights", "▥"], ["planning", "Planning", "⌑"]],
  circle: [["overview", "Overview", "◫"], ["expenses", "Expenses", "≡"],
           ["members", "Members", "◉"], ["bills", "Bills", "◷"],
           ["settlements", "Settlements", "↔"], ["insights", "Insights", "▥"]]
};
const colors = ["#6c61d8", "#379b89", "#5479cc", "#c1754a", "#9874bd", "#76639c"];
const rupees = new Intl.NumberFormat("en-IN", {style:"currency", currency:"INR", minimumFractionDigits:0, maximumFractionDigits:2});
const shortMonth = new Intl.DateTimeFormat("en-IN", {month:"short"});
const longMonth = new Intl.DateTimeFormat("en-IN", {month:"long", year:"numeric"});
const friendlyDate = new Intl.DateTimeFormat("en-IN", {day:"numeric", month:"short", year:"numeric"});
const memory = {personal:"overview", circle:"overview"};
const filters = {query:"", month_filter:"", category:"", type:"", sort:"Newest"};
const circleFilters = {query:"", member:"", category:""};
let state = null;
let space = "personal";
let page = "overview";
let selectedMonth = "";
let plan = "budget";
let toastTimer;
let requestNumber = 0;
let showingIntro = false;
let activeForm = null;
let submitting = false;
let stopping = false;
let renderedView = "";
let sheetTrigger;
const pendingActions = new WeakSet();

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
  })[char]);
}
const rs = value => rupees.format(Number(value) || 0);
const monthDate = value => new Date(value + "-10T12:00:00");
const monthLabel = value => longMonth.format(monthDate(value));
const printedDay = value => friendlyDate.format(new Date(value + "T12:00:00"));
const initial = name => esc(Array.from(name || "?")[0].toUpperCase());
const org = () => state.circle?.organizer === state.profile?.id;
const personName = id => state.circle?.members.find(person => person.id === id)?.name || "Former member";

async function api(action, args = {}) {
  const response = await fetch("/api", {
    method:"POST",
    headers:{"Content-Type":"application/json", "X-SpendSense-Key":key},
    body: JSON.stringify({action,args})
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Keepaside could not complete that action.");
  return result;
}

async function load({quiet=false} = {}) {
  const ticket = ++requestNumber;
  const data = await api("state", {space, ...(selectedMonth ? {month:selectedMonth} : {})});
  if (ticket !== requestNumber) return;
  if (quiet && JSON.stringify(data) === JSON.stringify(state)) return;
  state = data;
  selectedMonth = state.month || state.today.slice(0,7);
  appearance();
  if (!showingIntro) render();
}

function appearance() {
  document.documentElement.dataset.theme = state.settings.theme;
  document.documentElement.dataset.space = space;
  document.documentElement.dataset.reduce = String(state.settings.reduce_motion);
}

function button(label, action, options = {}) {
  const style = options.style || "";
  const attributes = Object.entries(options.attrs || {}).map(([key, value]) =>
    " " + key + '="' + esc(value) + '"').join("");
  return '<button type="button" class="button ' + style + '" data-action="' + action +
    '"' + attributes + (options.disabled ? " disabled" : "") + ">" + esc(label) + "</button>";
}

function brand() {
  return '<div class="brand"><span class="brand-mark" aria-hidden="true"></span><span>Keepaside</span></div>';
}

function render() {
  const previous = document.activeElement;
  const focusAction = previous?.dataset.action;
  const focusKey = previous?.dataset.key;
  const view = state.profile ? [state.profile.id,space,page,plan].join("/") : "welcome";
  const animate = renderedView !== view;
  renderedView = view;
  root.setAttribute("aria-busy", "false");
  if (!state.profile) {
    root.innerHTML = welcome();
  } else {
    const section = pages[space].find(([id]) => id === page)?.[1] || "Overview";
    const tools = button(state.settings.theme === "dark" ? "Light" : "Dark", "theme",
                         {attrs:{"aria-label":"Switch appearance"}}) + button("Settings", "settings");
    root.innerHTML = '<div class="shell">' + rail() +
      '<main class="workspace' + (animate ? ' route-enter' : '') + '" id="main" tabindex="-1"><div class="toolbar"><span class="breadcrumb">' +
      (space === "personal" ? "Personal Space" : "My Circle") + ' / ' + esc(section) +
      '</span><div class="toolbar-actions">' + tools + "</div></div>" +
      (space === "personal" ? personalPage() : circlePage()) + "</main></div>";
  }
  if (focusAction && !sheet.open) {
    const candidate = Array.from(root.querySelectorAll("[data-action]")).find(element =>
      element.dataset.action === focusAction && element.dataset.key === focusKey);
    candidate?.focus({preventScroll:true});
  }
}

function welcome() {
  const profiles = (state.profiles || []).map(profile =>
    '<button class="button" type="button" data-action="choose-profile" data-key="' + esc(profile.id) +
    '"><span class="avatar" aria-hidden="true">' + initial(profile.name) + "</span>" +
    esc(profile.name) + "</button>").join("");
  return '<main class="welcome"><section class="card welcome-panel">' + brand() +
    '<h1>' + (profiles ? "Who’s using Keepaside?" : "Create your profile") + "</h1>" +
    '<p class="muted">' + (profiles ? "Choose your profile to open your finances."
      : "Create a profile to track your spending, or bring over your existing SpendSense data.") + "</p>" +
    (profiles ? '<div class="profile-list">' + profiles + "</div>" : "") +
    '<div class="button-row">' + button("Add person", "add-profile", {style:"primary"}) +
    (!profiles ? button("Import SpendSense data", "import") : "") + button(
      state.settings.theme === "dark" ? "Light mode" : "Dark mode", "theme", {style:"text"}) +
    "</div></section></main>";
}

function rail() {
  const switches = ["personal","circle"].map(name => '<button type="button" data-action="space" data-key="' +
    name + '" aria-pressed="' + (space === name) + '">' + (name === "personal" ? "Personal" : "Circle") + "</button>").join("");
  const nav = pages[space].map(([id,label,symbol]) => '<button type="button" data-action="page" data-key="' + id +
    '"' + (page === id ? ' aria-current="page"' : "") + '><span class="symbol" aria-hidden="true">' +
    symbol + '</span><span class="nav-label">' + label + "</span></button>").join("");
  return '<aside class="rail">' + brand() + '<div class="space-choice" role="group" aria-label="Choose space">' +
    switches + '</div><nav class="nav" aria-label="Sections">' + nav +
    '</nav><div class="rail-footer"><p class="rail-status">Offline · Stored on this PC</p>' +
    '<button class="profile-button" type="button" data-action="switch-person"><span class="avatar" aria-hidden="true">' +
    initial(state.profile.name) + '</span><span class="profile-name">' + esc(state.profile.name) +
    '</span><span class="symbol" aria-hidden="true">↗</span><span class="visually-hidden">Switch person</span></button></div></aside>';
}

function header(title, subtitle, actions = "") {
  return '<header class="page-head"><div><h1>' + esc(title) + '</h1><p class="muted">' +
    esc(subtitle) + '</p></div><div class="button-row">' + actions + "</div></header>";
}

function card(title, content, options = {}) {
  const heading = title ? '<div class="card-head"><div><h2>' + esc(title) + "</h2>" +
    (options.subtitle ? '<p class="muted">' + esc(options.subtitle) + "</p>" : "") +
    "</div>" + (options.action || "") + "</div>" : "";
  return '<section class="card ' + (options.span || "") + '">' + heading + content + "</section>";
}

function hero(title, amount, detail) {
  return '<section class="hero span-7"><p class="label">' + esc(title) + '</p>' +
    '<strong class="amount">' + esc(amount) + '</strong><p class="detail">' + esc(detail) + "</p></section>";
}

function metric(label, amount, mark) {
  return '<div class="card metric"><span class="metric-icon" aria-hidden="true">' + mark +
    '</span><p class="metric-label">' + esc(label) + '</p><strong title="' + esc(amount) + '">' +
    esc(amount) + "</strong></div>";
}

function empty(text, action = "") {
  return '<div class="empty"><p>' + esc(text) + "</p>" + action + "</div>";
}

function progress(value, label) {
  const pct = Math.max(0, Math.round(value) || 0);
  return '<div class="progress" role="progressbar" aria-label="' + esc(label) +
    '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + Math.min(100,pct) +
    '" aria-valuetext="' + pct + '%"><span class="' + (pct > 100 ? "over" : pct >= 80 ? "warning" : "") +
    '" style="width:' + Math.min(100,pct) + '%"></span></div>';
}

function budgetCard(spent, budget, editable) {
  const cap = budget || 0;
  const remaining = cap - spent;
  const pct = cap ? spent / cap * 100 : 0;
  let content = cap ? '<div class="metric-summary"><strong>' + rs(Math.abs(remaining)) + '</strong><span class="pill ' +
    (pct > 100 ? "danger" : pct >= 80 ? "warning" : "") + '">' + (remaining < 0 ? "Over budget" : "Remaining") +
    "</span></div>" + progress(pct,"Budget used") + '<p class="muted">' + rs(spent) + " spent of " +
    rs(cap) + " · " + Math.round(pct) + "% used</p>"
    : empty(budget === null ? "No budget was recorded for this month." : "Set a budget to see how much you have left.");
  return card(space === "personal" ? "Monthly budget" : "Shared budget", content, {
    span:"span-7", action:editable ? button("Set budget","budget",{style:"small"}) : ""
  });
}

function categoryCard(data) {
  const items = Object.entries(data).sort((a,b) => b[1]-a[1]).filter(([,n]) => n > 0);
  const total = items.reduce((sum,[,n]) => sum+n,0);
  if (!total) return card("Spending breakdown", empty("Spending by category will appear here."),{span:"span-5"});
  const entries = items.slice(0,5);
  if (items.length > 5) entries.push(["Other categories",items.slice(5).reduce((sum,[,n]) => sum+n,0)]);
  let position = 0;
  const slices = entries.map(([,n], i) => {
    const from = position;
    position += n / total * 100;
    return colors[i] + " " + from.toFixed(2) + "% " + position.toFixed(2) + "%";
  });
  const legend = entries.map(([name,amount], i) => '<li><span><i class="swatch" style="background:' +
    colors[i] + '" aria-hidden="true"></i>' + esc(name) + "</span><strong>" +
    rs(amount) + "</strong></li>").join("");
  return card("Spending breakdown", '<div class="breakdown"><div class="donut" aria-hidden="true" style="background:conic-gradient(' +
    slices.join(",") + ')"><span class="donut-label">' + entries.length +
    (entries.length === 1 ? " category" : " categories") +
    "</span></div><ul class='legend'>" + legend + "</ul></div>", {span:"span-5"});
}

function table(headers, rows, emptyText) {
  if (!rows.length) return empty(emptyText);
  return '<div class="table-wrap" tabindex="0" role="region" aria-label="Data table"><table><thead><tr>' +
    headers.map(header => '<th scope="col"' + (header === "Amount" ? ' class="number"' : "") + ">" +
      esc(header) + "</th>").join("") + "</tr></thead><tbody>" + rows.join("") + "</tbody></table></div>";
}

function personalTable(rows, actions = true) {
  return table(["Date","Description","Category","Amount", ...(actions ? ["Actions"] : [])], rows.map(row =>
    "<tr><td>" + printedDay(row.date) + "</td><td><strong>" + esc(row.note || row.category) + "</strong>" +
    (row.shared ? ' <span class="pill">Shared</span>' : "") + "</td><td>" + esc(row.category) +
    '</td><td class="number ' + (row.type === "income" ? "income" : "") + '">' +
    (row.type === "income" ? "+" : "−") + rs(row.amount) + "</td>" + (actions ? '<td class="actions">' +
      button("Edit","personal-edit",{style:"small text",attrs:{"data-key":row.id}}) +
      button("Delete","personal-delete",{style:"small danger",attrs:{"data-key":row.id}}) + "</td>" : "") +
    "</tr>"), "No matching transactions.");
}

function checkFilters(rows, query, parts) {
  const needle = query.toLowerCase().trim();
  return needle ? rows.filter(row => parts(row).join(" ").toLowerCase().includes(needle)) : rows;
}

function filteredPersonal() {
  const rows = state.personal.rows.filter(row =>
    (!filters.month_filter || row.date.startsWith(filters.month_filter)) &&
    (!filters.category || row.category === filters.category) &&
    (!filters.type || row.type === filters.type));
  return checkFilters(rows, filters.query, row => [row.note,row.category,row.type,row.date,printedDay(row.date),row.amount])
    .sort((a,b) => filters.sort === "Highest amount"
      ? b.amount-a.amount || b.date.localeCompare(a.date) || b.id-a.id
      : (filters.sort === "Oldest" ? 1 : -1) * (a.date.localeCompare(b.date) || a.id-b.id));
}

function options(items, current) {
  return items.map(value => {
    const [key,label] = Array.isArray(value) ? value : [value,value];
    return '<option value="' + esc(key) + '"' + (String(key) === String(current) ? " selected" : "") +
      ">" + esc(label) + "</option>";
  }).join("");
}

function select(name,label,items,current,extra = "") {
  return '<label>' + esc(label) + '<select aria-label="' + esc(label) + '" name="' + name + '" ' + extra + ">" +
    options(items,current) + "</select></label>";
}

function input(name,label,value = "",type = "text",extra = "") {
  return '<label>' + esc(label) + '<input name="' + name + '" type="' + type + '" value="' +
    esc(value) + '" ' + extra + "></label>";
}

function checkbox(name,label,checked = false) {
  return '<label class="check"><input name="' + name + '" type="checkbox"' +
    (checked ? " checked" : "") + ">" + esc(label) + "</label>";
}

function historyResults() {
  const rows = filteredPersonal();
  return '<p class="search-results">' + rows.length + " transaction(s)</p>" + personalTable(rows);
}

function personalHistoryPage() {
  const months = [...new Set(state.personal.rows.map(row => row.date.slice(0,7)))].sort().reverse();
  const cats = [...new Set([...expenseCats,...incomeCats,...state.personal.rows.map(row => row.category)])].sort();
  return header("History","Search, review and export your private transactions.",
    button("Export report","export") + button("+ Transaction","personal-add",{style:"primary"})) +
    card("", '<div class="filters">' +
    input("query","Search",filters.query,"search",'data-filter placeholder="Note, category, amount…"') +
    select("month_filter","Month",[["","All months"],...months.map(value => [value,monthLabel(value)])],filters.month_filter,"data-filter") +
    select("category","Category",[["","All categories"],...cats],filters.category,"data-filter") +
    select("type","Type",[["","All types"],["expense","Expense"],["income","Income"]],filters.type,"data-filter") +
    select("sort","Sort",["Newest","Oldest","Highest amount"],filters.sort,"data-filter") +
    '</div><div id="results">' + historyResults() + "</div>");
}

function monthControls() {
  const current = state.today.slice(0,7);
  return '<div class="button-row" role="group" aria-label="Select month">' +
    button("‹","month-previous",{style:"icon-only",attrs:{"aria-label":"Previous month"},disabled:selectedMonth <= "1900-01"}) +
    '<strong>' + esc(monthLabel(selectedMonth)) + "</strong>" +
    button("›","month-next",{style:"icon-only",attrs:{"aria-label":"Next month"},disabled:selectedMonth >= current}) + "</div>";
}

function comparison(series, names) {
  if (!series.some(([,first,second]) => first || second)) return empty("No recorded activity in these six months.");
  const max = Math.max(1,...series.flatMap(row => row.slice(1)).map(v => v || 0));
  const groups = series.map(([key,first,second]) => {
    const title = monthLabel(key) + " · " + names[0] + " " + rs(first) + " · " + names[1] +
      " " + (second === null ? "unknown" : rs(second));
    return '<details class="chart-group" name="comparison-point"><summary aria-label="' + esc(title) +
      '"><span class="chart-pair" aria-hidden="true">' +
      '<span class="chart-bar" style="height:' + Math.max(0,100*(first || 0)/max).toFixed(2) + '%"></span>' +
      '<span class="chart-bar alt" style="height:' + Math.max(0,100*(second || 0)/max).toFixed(2) + '%"></span>' +
      '</span><small aria-hidden="true">' + esc(shortMonth.format(monthDate(key))) + '</small>' +
      '<span class="chart-point" aria-hidden="true"><strong>' + esc(monthLabel(key)) + '</strong><br>' +
      esc(names[0]) + ' ' + rs(first) + '<br>' + esc(names[1]) + ' ' + (second === null ? "Unknown" : rs(second)) + '</span></summary></details>';
  }).join("");
  const details = series.map(([key,first,second]) => '<tr><td>' + esc(monthLabel(key)) + '</td><td class="number">' +
    rs(first) + '</td><td class="number">' + (second === null ? "Unknown" : rs(second)) + "</td></tr>");
  return '<div class="chart" role="group" aria-label="Six-month comparison">' + groups + '</div><div class="chart-key">' +
    names.map((name,i) => '<span><i class="swatch" style="background:' +
      (i ? "color-mix(in srgb, var(--accent) 39%, var(--line))" : "var(--accent)") +
      '" aria-hidden="true"></i>' + esc(name) + "</span>").join("") + '</div>' +
    '<details><summary>View chart values</summary>' + table(["Month",...names],details,"") + "</details>";
}

function insightPage(series,names,notes) {
  return header("Insights","Six months ending in " + monthLabel(selectedMonth),monthControls()) +
    '<div class="overview-grid">' + card(names.join(" and "),comparison(series,names),{span:"span-8"}) +
    card("Observations",notes.length ? '<ul class="notes">' + notes.map(note => "<li>" + esc(note) + "</li>").join("") +
      "</ul>" : empty("Insights appear as you add records."),{span:"span-4"}) + "</div>";
}

function personalPage() {
  const data = state.personal;
  if (page === "history") return personalHistoryPage();
  if (page === "insights") return insightPage(data.series,["Income","Expenses"],data.insights) + categoryCard(data.categories);
  if (page === "planning") return planning();
  return header("Personal",monthLabel(selectedMonth),button("+ Add transaction","personal-add",{style:"primary"})) +
    '<section class="hero personal-summary" aria-label="Balance and monthly totals"><p class="label">Balance</p>' +
    '<strong class="amount">' + rs(data.balance) + '</strong><dl class="personal-totals">' +
    '<div><dt>Income</dt><dd>' + rs(data.income) + '</dd></div>' +
    '<div><dt>Expenses</dt><dd>' + rs(data.spent) + '</dd></div></dl></section>';
}

function planning() {
  const data = state.personal;
  const nav = [["budget","Monthly budget"],["goals","Savings goals"],["category","Category budgets"],["recurring","Recurring transactions"]]
    .map(([id,label]) => button(label,"plan",{attrs:{"data-key":id,"aria-pressed":plan === id}})).join("");
  let panel;
  if (plan === "budget") {
    panel = budgetCard(data.spent,data.budget,true);
  } else if (plan === "goals") {
    const rows = data.goals.map(goal => "<tr><td><strong>" + esc(goal.name) + "</strong>" +
      progress(goal.saved/goal.target*100,"Goal progress") + '</td><td class="number">' + rs(goal.saved) +
      " / " + rs(goal.target) + '</td><td class="actions">' +
      button("Allocate / release","goal-allocate",{style:"small",attrs:{"data-key":goal.id}}) +
      button("Remove","goal-remove",{style:"small danger",attrs:{"data-key":goal.id}}) + "</td></tr>");
    panel = card("Savings goals",table(["Goal","Amount","Actions"],rows,"Add a goal to start reserving money."),
      {subtitle:"Unallocated balance " + rs(data.balance - data.reserved),action:button("+ Goal","goal-add",{style:"primary"})});
  } else if (plan === "category") {
    const rows = Object.entries(data.category_budgets).sort().map(([name,limit]) => {
      const spent = data.categories[name] || 0;
      return "<tr><td><strong>" + esc(name) + "</strong>" + progress(spent/limit*100,name + " budget") +
        '</td><td class="number">' + rs(spent) + " / " + rs(limit) + '</td><td class="actions">' +
        button("Edit limit","category-budget",{style:"small",attrs:{"data-key":name}}) + "</td></tr>";
    });
    panel = card("Category budgets",table(["Category","Amount","Actions"],rows,"Set a limit for a category."),
      {subtitle:monthLabel(selectedMonth),action:button("Set category limit","category-budget",{style:"primary"})});
  } else {
    const rows = data.recurring.map(schedule => "<tr><td><strong>" + esc(schedule.note || schedule.category) +
      "</strong></td><td>Day " + schedule.due_day + ' · ' + esc(schedule.type) + '</td><td class="number">' +
      rs(schedule.amount) + '</td><td class="actions">' + button("Edit","recurring-edit",{style:"small",attrs:{"data-key":schedule.id}}) +
      button("Remove","recurring-remove",{style:"small danger",attrs:{"data-key":schedule.id}}) + "</td></tr>");
    panel = card("Recurring transactions",table(["Schedule","Timing","Amount","Actions"],rows,"No recurring transactions yet."),
      {subtitle:"Due entries are recorded when you unlock this profile.",action:button("+ Schedule","recurring-add",{style:"primary"})});
  }
  return header("Planning","Manage limits, savings and scheduled transactions.") +
    '<div class="tabs" role="group" aria-label="Planning sections">' + nav + "</div>" + panel;
}


function filteredCircle() {
  const rows = state.circle.rows.filter(row =>
    (!circleFilters.member || row.member === circleFilters.member) &&
    (!circleFilters.category || row.category === circleFilters.category));
  return checkFilters(rows,circleFilters.query,row => [row.note,row.category,personName(row.member),row.amount]);
}

function circleTable(rows, actions = true) {
  return table(["Date","Description","Added by","Amount",...(actions ? ["Actions"] : [])],rows.map(row => {
    const edit = actions && (org() || row.member === state.profile.id);
    return "<tr><td>" + printedDay(row.date) + "</td><td><strong>" + esc(row.note || row.category) +
      "</strong>" + (row.split ? ' <span class="pill">Split</span>' : "") + '<br><span class="muted">' +
      esc(row.category) + "</span></td><td>" + esc(personName(row.member)) + '</td><td class="number ' +
      (row.kind === "contribution" ? "income" : "") + '">' + (row.kind === "contribution" ? "+" : "−") +
      rs(row.amount) + "</td>" + (actions ? '<td class="actions">' +
        (edit && row.kind === "expense" ? button("Edit","circle-edit",{style:"small text",attrs:{"data-key":row.id}}) : "") +
        (edit ? button("Delete","circle-delete",{style:"small danger",attrs:{"data-key":row.id}}) : "") +
        "</td>" : "") + "</tr>";
  }),"No entries for these filters.");
}

function circlePage() {
  const circle = state.circle;
  if (!circle) return header("My Circle","Share a household budget and track expenses together.") +
    card("Get started",'<p class="muted">' + esc(state.circle_error || "Create a Circle or choose the shared JSON file from an existing one.") +
      '</p><div class="button-row" style="margin-top:16px">' +
      (!state.linked ? button("Create Circle","circle-create",{style:"primary"}) : "") +
      button("Join a Circle","circle-join") + (state.linked ? button("Unlink","circle-leave",{style:"danger"}) : "") + "</div>");
  if (page === "expenses") return circleExpenses(circle);
  if (page === "members") return circleMembers(circle);
  if (page === "bills") return circleBills(circle);
  if (page === "settlements") return circleSettlements(circle);
  if (page === "insights") {
    const notes = circle.series.some(row => row[2] === null)
      ? ["Budget values appear from the first recorded budget onward."]
      : ["The shared budget and expenses are recorded independently of Personal Space."];
    return insightPage(circle.series,["Expenses","Budget"],notes) + categoryCard(circle.stats.by_cat);
  }
  const bill = circle.bills.find(item => ["today","overdue","soon"].includes(item.status));
  const status = bill ? (bill.status === "overdue" ? "Overdue since " : "Due ") + printedDay(bill.due) : "";
  const n = circle.members.length;
  const budgetEditable = org() && selectedMonth === state.today.slice(0,7);
  return header(circle.name,n + " member" + (n === 1 ? "" : "s") + " · " + (org() ? "Organizer" : "Member"),
      button("Contribute","circle-contribute") + button("+ Add expense","circle-add",{style:"primary"})) +
    '<div class="overview-grid">' + (bill ? '<div class="notice span-12"><strong>' + esc(bill.name) +
    '</strong><span>' + esc(status) + ' · ' + rs(bill.amount) + "</span>" +
    button("Mark paid","bill-pay",{style:"small",attrs:{"data-key":bill.id}}) + "</div>" : "") +
    hero("Shared spending",rs(circle.stats.spent),monthLabel(selectedMonth)) +
    '<section class="metrics span-5" aria-label="Circle totals">' + metric("Contributed",rs(circle.stats.contributed),"↓") +
    metric("Pending settlements",String(circle.outstanding.length),"↔") + "</section>" +
    budgetCard(circle.stats.spent,circle.budget,budgetEditable) + "</div>";
}

function circleExpenses(circle) {
  const categories = [...new Set([...expenseCats,...circle.rows.map(row => row.category)])].sort();
  return header("Expenses",monthLabel(selectedMonth),monthControls() + button("+ Expense","circle-add",{style:"primary"})) +
    card("Shared entries",'<div class="filters circle-filters">' +
      input("query","Search",circleFilters.query,"search",'data-circle-filter placeholder="Search Circle entries…"') +
      select("member","Member",[["","All members"],...circle.members.map(member => [member.id,member.name])],circleFilters.member,"data-circle-filter") +
      select("category","Category",[["","All categories"],...categories],circleFilters.category,"data-circle-filter") +
      '</div><div id="results">' + circleTable(filteredCircle()) + "</div>",{
        action:button("Activity","activity",{style:"small"}) + button("Export report","export",{style:"small"})
      });
}

function circleMembers(circle) {
  const rows = circle.members.map(person => {
    const stats = circle.stats.by_member[person.id] || {spent:0,contributed:0};
    return "<tr><td><strong>" + esc(person.name) + "</strong>" +
      (person.id === circle.organizer ? ' <span class="pill">Organizer</span>' : "") + "</td><td>" +
      rs(stats.contributed) + "</td><td>" + rs(stats.spent) + "</td><td>" +
      (person.allowance > 0 ? rs(person.allowance) + " · " + rs(person.allowance-stats.spent) + " left" : "No limit") +
      '</td><td class="actions">' + (org() ? button("Set allowance","allowance",
        {style:"small",attrs:{"data-key":person.id}}) : "") + "</td></tr>";
  });
  return header("Members",monthLabel(selectedMonth),button("Circle file","invite") + button("Leave Circle","circle-leave",{style:"danger"})) +
    card("Members and allowances",table(["Member","Contributed","Spent","Allowance","Actions"],rows,"No members."),
      {subtitle:"Allowances are monthly spending limits that show warnings."});
}

function circleBills(circle) {
  const rows = circle.bills.map(bill => "<tr><td><strong>" + esc(bill.name) +
    '</strong><br><span class="muted">' + esc(bill.category) + '</span></td><td>' + printedDay(bill.due) +
    ' <span class="pill ' + (bill.status === "overdue" ? "danger" : bill.status === "today" ? "warning" : "") +
    '">' + esc(bill.status) + '</span></td><td class="number">' + rs(bill.amount) + '</td><td class="actions">' +
    button("Mark paid","bill-pay",{style:"small",attrs:{"data-key":bill.id}}) +
    (org() ? button("Edit","bill-edit",{style:"small text",attrs:{"data-key":bill.id}}) +
      button("Remove","bill-remove",{style:"small danger",attrs:{"data-key":bill.id}}) : "") + "</td></tr>");
  return header("Recurring bills","Track due dates and record each payment once.",
    org() ? button("+ Bill","bill-add",{style:"primary"}) : "") +
    card("Bill schedule",table(["Bill","Next due","Amount","Actions"],rows,"No recurring bills yet."));
}

function circleSettlements(circle) {
  const pending = circle.outstanding.map(([payer,recipient,amount],i) => "<tr><td>" + esc(personName(payer)) +
    "</td><td>" + esc(personName(recipient)) + '</td><td class="number">' + rs(amount/100) +
    '</td><td class="actions">' + (org() || state.profile.id === payer ?
    button("Record payment","settle",{style:"small",attrs:{"data-key":i}}) : "") + "</td></tr>");
  const completed = [...circle.settlements].reverse().map(row => "<tr><td>" + printedDay(row.date) +
    "</td><td>" + esc(personName(row.payer)) + "</td><td>" + esc(personName(row.recipient)) +
    '</td><td class="number">' + rs(row.paise/100) + "</td></tr>");
  return header("Settlements","Record repayments between members after splitting an expense.") +
    '<div class="overview-grid">' + card("Outstanding payments",
      table(["Payer","Recipient","Amount","Actions"],pending,"No outstanding split balances."),{span:"span-12"}) +
    card("Payment history",table(["Date","Payer","Recipient","Amount"],completed,"No settlements recorded."),{span:"span-12"}) + "</div>";
}

function showForm(title, body, options = {}) {
  const form = '<form class="sheet-content"><header><h2 id="sheet-title">' + esc(title) +
    '</h2>' + button("×","dismiss",{style:"text icon-only",attrs:{"aria-label":"Close dialog"}}) +
    '</header><div class="form-body">' + body + '</div><p class="error" role="alert"></p>' +
    '<footer class="form-footer">' + button(options.submit ? "Cancel" : "Done","dismiss") +
    (options.submit ? '<button type="submit" class="button primary">' + esc(options.caption || "Save") +
      "</button>" : "") + "</footer></form>";
  sheet.innerHTML = form;
  activeForm = options;
  if (!sheet.open) {
    sheetTrigger = document.activeElement;
    sheet.showModal();
  }
  sheet.querySelector("input:not([readonly]), select, button[type=submit]")?.focus();
}

function closeSheet() {
  if (sheet.open) sheet.close();
}

function showError(error) {
  if (sheet.open) {
    sheet.querySelector(".error").textContent = error.message;
  } else {
    notify(error.message);
  }
}

function notify(message, options = {}) {
  if (!message) return;
  clearTimeout(toastTimer);
  toastRegion.innerHTML = '<div class="toast"><span>' + esc(message) + "</span>" +
    (options.undo ? button("Undo","undo",{style:"small",attrs:{"data-key":options.undo}}) : "") +
    (options.report ? button("Open","open-report",{style:"small",attrs:{"data-key":options.report}}) : "") +
    "</div>";
  toastTimer = setTimeout(() => { toastRegion.innerHTML = ""; }, options.undo ? 5000 : 4500);
}

async function commit(action,args,options = {}) {
  const result = await api(action,args);
  if (options.reset) {
    space = "personal";
    page = "overview";
    memory.personal = memory.circle = "overview";
    selectedMonth = "";
    plan = "goals";
    Object.assign(filters,{query:"",month_filter:"",category:"",type:"",sort:"Newest"});
    Object.assign(circleFilters,{query:"",member:"",category:""});
    toastRegion.innerHTML = "";
  }
  if (result.intro) {
    closeSheet();
    await intro();
  } else {
    await load();
    closeSheet();
  }
  notify(result.notice,result);
  return result;
}

function confirm(title, text, action, values, caption = "Confirm") {
  showForm(title,'<p class="muted">' + esc(text) + "</p>",{caption,submit:() => commit(action,values)});
}

function dateField(value) {
  return input("date","Date",value,"date",'required min="1900-01-01" max="2100-12-31"');
}

function amountField(value, label = "Amount (₹)") {
  return input("amount",label,value,"text",'required inputmode="decimal" autocomplete="off" placeholder="0.00"');
}

function values(form) {
  return Object.fromEntries(new FormData(form));
}

function formChange(form, name, callback) {
  form.elements.namedItem(name).addEventListener("change",callback);
}

function password(name,label) {
  return input(name,label,"","password",'inputmode="numeric" autocomplete="off" maxlength="6"');
}

function beginProfile(id) {
  return api("select_profile",{id}).then(async result => {
    if (result.needs_pin) {
      showForm("Unlock " + result.name, password("pin","Profile PIN"),{
        caption:"Unlock",submit:form => commit("unlock",values(form),{reset:true})
      });
    } else {
      space = "personal";
      page = "overview";
      selectedMonth = "";
      if (result.intro) await intro();
      else await load();
      notify(result.notice);
    }
  });
}

async function intro() {
  showingIntro = true;
  await load();
  if (state.settings.reduce_motion || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    showingIntro = false;
    render();
    return;
  }
  root.innerHTML = '<main class="intro"><div class="intro-content"><span class="brand-mark" aria-hidden="true">K</span>' +
    '<h1>Keepaside</h1><p class="muted">Your money. Made simple.</p>' +
    '<button class="button text" type="button">Skip introduction</button></div></main>';
  const skipButton = root.querySelector(".intro button");
  await new Promise(resolve => {
    function finish() {
      clearTimeout(timer);
      window.removeEventListener("keydown",escape);
      showingIntro = false;
      render();
      root.querySelector("main")?.focus({preventScroll:true});
      resolve();
    }
    function escape(event) {
      if (event.key === "Escape") finish();
    }
    const timer = setTimeout(finish,1200);
    skipButton.addEventListener("click",finish,{once:true});
    window.addEventListener("keydown",escape);
    skipButton.focus({preventScroll:true});
  });
}

function settings() {
  const s = state.settings;
  showForm("Settings",select("theme","Appearance",[["light","Light"],["dark","Dark"]],s.theme) +
    checkbox("show_intro","Show intro once per launch",s.show_intro) +
    checkbox("reduce_motion","Reduce motion",s.reduce_motion) +
    '<div class="settings-file"><h3>Profile privacy</h3><div class="button-row">' +
      button(state.pin_set ? "Change or remove PIN" : "Set profile PIN","pin") +
      button("Switch person","switch-person") + "</div></div>" +
    '<div class="settings-file"><h3>Local data</h3><div class="button-row">' +
      button("Export backup","backup") + button("Restore backup","restore") + "</div></div>" +
    '<div class="settings-file"><h3>Application</h3><div class="button-row">' + button("Close Keepaside","exit") +
    "</div></div>",{caption:"Save settings",submit:form => commit("settings",{theme:form.elements.theme.value,
      show_intro:form.elements.show_intro.checked,reduce_motion:form.elements.reduce_motion.checked})});
}

function pinForm() {
  showForm(state.pin_set ? "Change or remove PIN" : "Set profile PIN",
    '<p class="muted">Use 4 to 6 digits. Your PIN controls access in the app.</p>' +
    (state.pin_set ? password("current","Current PIN") : "") +
    password("pin",state.pin_set ? "New PIN (blank to remove)" : "New PIN") + password("confirm","Confirm new PIN"),{
      submit:form => {
        const data = values(form);
        if (!state.pin_set && !data.pin) throw new Error("Enter a PIN.");
        return commit("pin",data);
      }
    });
}

const categoryIcons = new Map([...expenseCats,...incomeCats].map((name,index)=>[name,
  ["🍽️","🛒","🏠","🧾","🚌","🛍️","✚","📚","🎟️","•••","👛","💼","🎓","🎁","↓"][index]]));
const customOption = "custom:".padEnd(81,"-");
function categoryChoices(kind,rows,current) {
  const defaults = kind === "income" ? incomeCats : expenseCats;
  const names = new Set([...defaults,...rows.filter(row=>!row.type || row.type===kind).map(row=>row.category),current]);
  names.delete(undefined);
  names.delete("Contribution");
  return [...Array.from(names,name=>[name,(categoryIcons.get(name) || "◇")+"  "+name]),[customOption,"＋  Custom category"]];
}
const customCategoryField = () => '<div data-custom-category hidden>' +
  input("custom_category","Custom category","","text",'maxlength="80" required disabled') + "</div>";
function bindCustomCategory(form) {
  const update = () => {
    const custom = form.elements.category.value === customOption;
    form.querySelector("[data-custom-category]").hidden = form.elements.custom_category.disabled = !custom;
  };
  formChange(form,"category",update);
  return update;
}
const chosenCategory = data => data.category === customOption ? data.custom_category : data.category;

function personalForm(row) {
  const current = row?.type || "expense";
  const list = current === "income" ? incomeCats : expenseCats;
  const cats = categoryChoices(current,state.personal.rows,row?.category);
  const canShare = !row && state.personal.linked;
  showForm(row ? "Edit transaction" : "Add transaction",
    '<div class="field-grid">' +
    select("type","Type",[["expense","Expense"],["income","Income"]],current) +
    amountField(row?.amount) + "</div><div class='field-grid'>" +
    select("category","Category",cats,row?.category || list[0]) + dateField(row?.date || state.today) +
    "</div>" + input("note","Note",row?.note || "","text",'maxlength="60" autocomplete="off"') +
    customCategoryField() +
    (canShare ? '<div id="share-expense">' + checkbox("share","Also add to Circle") +
      '<p class="muted">Copies the amount, category, note and date to the linked Circle.</p></div>' : ""),{
    caption:row ? "Save changes" : "Add transaction",
    submit:form => {
      const {custom_category,...data} = values(form);
      return commit("personal_save",{...data,category:chosenCategory({...data,custom_category}),id:row?.id,share:form.elements.share?.checked || false});
    }
  });
  const form = sheet.querySelector("form");
  const updateCategory = bindCustomCategory(form);
  formChange(form,"type",() => {
    const kind = form.elements.type.value;
    form.elements.category.innerHTML = options(categoryChoices(kind,state.personal.rows,row?.type===kind?row.category:undefined),"");
    updateCategory();
    const share = form.querySelector("#share-expense");
    if (share) {
      share.hidden = kind === "income";
      if (share.hidden) form.elements.share.checked = false;
    }
  });
}

function goalForm(goal) {
  showForm(goal ? goal.name : "Add savings goal",
    (goal ? select("operation","Action",[["allocate","Allocate"],["release","Release"]],"allocate")
      : input("name","Goal name","","text",'required maxlength="30"')) + amountField("",
        goal ? "Amount (₹)" : "Target amount (₹)"),{
    submit:form => commit("goal",{...values(form),id:goal?.id,operation:goal ? form.elements.operation.value : "add"})
  });
}

function categoryForm(name) {
  const list = state.personal.category_budgets;
  const current = name || expenseCats[0];
  showForm("Category budget",select("category","Category",expenseCats,current) +
    amountField(list[current] || "","Monthly limit (₹)") + '<p class="muted">Enter 0 to remove the limit.</p>',{
    submit:form => commit("category_budget",values(form))
  });
  const form = sheet.querySelector("form");
  formChange(form,"category",() => { form.elements.amount.value = list[form.elements.category.value] || ""; });
}

function recurringForm(item) {
  const kind = item?.type || "expense";
  showForm(item ? "Edit recurring transaction" : "Add recurring transaction",
    '<div class="field-grid">' + select("type","Type",[["expense","Expense"],["income","Income"]],kind) +
    select("category","Category",kind === "expense" ? expenseCats : incomeCats,item?.category) + "</div>" +
    '<div class="field-grid">' + amountField(item?.amount) +
    input("due_day","Day of month",item?.due_day || Number(state.today.slice(-2)),"number",'required min="1" max="31"') +
    "</div>" + input("note","Note",item?.note || "","text",'maxlength="60"') +
    (!item ? input("starts","Start date",state.today,"date",'required min="1900-01-01" max="2100-12-31"') : ""),{
      submit:form => commit("recurring",{...values(form),operation:item ? "edit" : "add",
        id:item?.id,due_day:Number(form.elements.due_day.value)})
    });
  const form = sheet.querySelector("form");
  formChange(form,"type",() => {
    form.elements.category.innerHTML = options(form.elements.type.value === "expense" ? expenseCats : incomeCats,"");
  });
}

function circleEntryForm(row,kind) {
  const contribution = kind === "contribution";
  const circle = state.circle;
  const shares = row?.split || {};
  const list = circle.members.map(member => '<div class="split-row">' +
    checkbox("member_" + member.id,member.name,Object.hasOwn(shares,member.id)) +
    input("share_" + member.id,member.name + " share",Object.hasOwn(shares,member.id) ? shares[member.id]/100 : "",
      "text",'inputmode="decimal"') + "</div>").join("");
  showForm(row ? "Edit shared expense" : contribution ? "Add contribution" : "Add shared expense",
    '<div class="field-grid">' + amountField(row?.amount) + dateField(row?.date || state.today) +
    "</div>" + (!contribution ? select("category","Category",categoryChoices("expense",circle.rows,row?.category),row?.category || expenseCats[0]) + customCategoryField() : "") +
    input("note","Note",row?.note || "","text",'maxlength="60" autocomplete="off"') +
    (!contribution ? select("split","Split method",[["","No split"],["equal","Equal shares"],
      ["exact","Exact amounts"],["percentage","Percentages"]],row?.split ? "exact" : "") +
      '<div id="split-members" hidden><p class="muted" id="split-help"></p><div class="split-items">' +
      list + "</div></div>" : ""),{
    caption:row ? "Save changes" : "Record entry",
    submit:form => {
      const data = values(form);
      const entries = {};
      if (data.split) {
        for (const member of circle.members) {
          if (form.elements.namedItem("member_" + member.id).checked) {
            entries[member.id] = data.split === "equal" ? "0" : data["share_" + member.id];
          }
        }
      }
      return commit("circle_save",{kind,id:row?.id,amount:data.amount,category:chosenCategory(data),
        date:data.date,note:data.note,split:data.split,shares:entries});
    }
  });
  if (contribution) return;
  const form = sheet.querySelector("form");
  bindCustomCategory(form);
  function updateSplit() {
    const mode = form.elements.split.value;
    form.querySelector("#split-members").hidden = !mode;
    form.querySelector("#split-help").textContent = mode === "equal" ?
      "Check all participants, including the payer if they took part." :
      mode === "exact" ? "Check participants and enter each share in rupees." :
      "Check participants and enter percentages adding to 100.";
    for (const member of circle.members) {
      const box = form.elements.namedItem("share_" + member.id);
      box.disabled = mode === "equal";
      box.parentElement.hidden = mode === "equal";
    }
  }
  formChange(form,"split",updateSplit);
  updateSplit();
}

function billForm(bill) {
  showForm(bill ? "Edit recurring bill" : "Add recurring bill",
    input("name","Bill name",bill?.name || "","text",'required maxlength="30"') +
    '<div class="field-grid">' + amountField(bill?.amount) +
    input("due_day","Day of month",bill?.due_day || 1,"number",'required min="1" max="31"') + "</div>" +
    select("category","Category",expenseCats,bill?.category || "Bills"),{
      submit:form => commit("bill",{...values(form),operation:bill ? "edit" : "add",id:bill?.id,
        due_day:Number(form.elements.due_day.value)})
    });
}

function pathPicker(kind,label,initial = "") {
  return '<div class="path-picker">' + input("path",label,initial,"text",'required autocomplete="off"') +
    (state.native_picker ? button("Browse","pick",{attrs:{"data-key":kind}}) : "") + "</div>";
}

function circleJoinForm() {
  const list = state.local_circles;
  const local = list.length ? select("local","Circles found on this PC",
      [["","Select a Circle"],...list.map(item => [item.path,item.name])],"") : "";
  showForm("Join a Circle",local + pathPicker("open-circle","Shared Circle JSON file"),{
    caption:"Link Circle",submit:form => commit("circle_join",values(form))
  });
  const form = sheet.querySelector("form");
  if (list.length) formChange(form,"local",() => { form.elements.path.value = form.elements.local.value; });
}

function fileForm(mode) {
  const info = {
    export:["Export local backup","A backup includes financial records and PIN hashes for local profiles. Choose a private location.","save-backup","Backup ZIP"],
    restore:["Restore local backup","Choose a ZIP to preview the files it contains.","open-backup","Backup ZIP"],
    import:["Import SpendSense data","Choose settings.json in the old data folder. Keepaside will copy the recognized files.","open-settings","Old settings.json"]
  }[mode];
  showForm(info[0],'<p class="muted">' + esc(info[1]) + "</p>" + pathPicker(info[2],info[3]),{
    caption:"Preview",submit:async form => backupPreview(await api("backup_prepare",{mode,...values(form)}))
  });
}

function backupPreview(result) {
  if (result.verify) {
    showForm("Verify backup access",'<p class="muted">Enter the profile PIN for ' + esc(result.verify) +
      " to continue.</p>" + password("pin","Profile PIN"),{
      backup:true,caption:"Verify",submit:async form => backupPreview(await api("backup_verify",values(form)))
    });
    return;
  }
  const heading = result.mode === "export" ? "Save backup" : result.mode === "import" ? "Confirm import" : "Confirm restore";
  const info = result.mode === "export" ? "Save the local data in the selected ZIP file." :
    result.profiles + " personal file(s), " + result.circles + " Circle file(s), settings " +
    (result.settings_included ? "included." : "absent.") + (result.mode === "restore" ?
      " Confirm to replace matching local files." : " The original files will stay in their current folder.");
  showForm(heading,'<p class="muted">' + esc(info) + "</p>",{
    backup:true,caption:heading,submit:() => commit("backup_commit",{},{reset:result.mode !== "export"})
  });
}

function reportForm() {
  showForm("Export report",'<p class="muted">' +
    (space === "circle" ? "Exports all entries for the selected Circle month." : "Exports the current Personal History filters.") +
    "</p>" + pathPicker("save-report","CSV or TXT file"),{
    caption:"Export",submit:form => commit("export",{...values(form),space,month:selectedMonth,
      ...(space === "personal" ? filters : {})})
  });
}


const actions = {
  "add-profile": () => showForm("Add person",input("name","Name","","text",'required maxlength="20"'),{
    caption:"Create profile",submit:form => commit("create_profile",values(form),{reset:true})}),
  "choose-profile": id => beginProfile(id),
  "switch-person": () => commit("lock",{},{reset:true}),
  "theme": () => commit("settings",{theme:state.settings.theme === "dark" ? "light" : "dark"}),
  "settings": () => settings(),
  "pin": () => pinForm(),
  "space": async name => {
    if (space === name) return;
    space = name;
    page = memory[name];
    selectedMonth = state.today.slice(0,7);
    await load();
  },
  "page": async name => {
    if (!pages[space].some(item => item[0] === name)) return;
    page = memory[space] = name;
    if ((name === "overview" || name === "planning") && selectedMonth !== state.today.slice(0,7)) {
      selectedMonth = state.today.slice(0,7);
      await load();
    } else render();
  },
  "plan": name => { plan = name; render(); },
  "month-previous": () => changeMonth(-1),
  "month-next": () => changeMonth(1),
  "personal-add": () => personalForm(),
  "personal-edit": key => personalForm(state.personal.rows.find(row => row.id === Number(key))),
  "personal-delete": key => {
    const row = state.personal.rows.find(transaction => transaction.id === Number(key));
    confirm("Delete transaction",row?.shared ?
      "Delete the private transaction? The independent Circle entry remains in the Circle." :
      "Delete this private transaction?", "personal_delete",{id:Number(key)},"Delete");
  },
  "budget": () => showForm(space === "personal" ? "Monthly budget" : "Shared monthly budget",
    amountField((space === "personal" ? state.personal : state.circle).setting_budget,"Monthly limit (₹)") +
    '<p class="muted">Enter 0 to remove the budget.</p>',{
      submit:form => commit(space === "personal" ? "personal_budget" : "circle_budget",values(form))
    }),
  "category-budget": key => categoryForm(key),
  "goal-add": () => goalForm(),
  "goal-allocate": key => goalForm(state.personal.goals.find(goal => goal.id === key)),
  "goal-remove": key => confirm("Remove this goal?","Its reserved money becomes available again.",
    "goal",{operation:"remove",id:key},"Remove goal"),
  "recurring-add": () => recurringForm(),
  "recurring-edit": key => recurringForm(state.personal.recurring.find(item => item.id === key)),
  "recurring-remove": key => confirm("Remove this schedule?","Transactions that were already recorded stay in History.",
    "recurring",{operation:"remove",id:key},"Remove schedule"),
  "circle-create": () => showForm("Create a Circle",input("name","Circle name","","text",'required maxlength="32"') +
    amountField("0","Monthly budget (₹)"),{caption:"Create Circle",submit:form => commit("circle_create",values(form))}),
  "circle-join": () => circleJoinForm(),
  "circle-leave": () => confirm("Leave this Circle?","Your profile will unlink from the Circle. Existing shared entries stay in its file.",
    "circle_leave",{},"Unlink"),
  "circle-add": () => circleEntryForm(null,"expense"),
  "circle-contribute": () => circleEntryForm(null,"contribution"),
  "circle-edit": key => circleEntryForm(state.circle.rows.find(row => row.id === Number(key)),"expense"),
  "circle-delete": key => confirm("Delete shared entry?","This removes the entry from the Circle.",
    "circle_delete",{id:Number(key)},"Delete"),
  "invite": () => showForm("Shared Circle file",'<p class="muted">Give a member access to this JSON file through a shared folder. They can select it using Join a Circle.</p>' +
    input("location","Location",state.circle.path,"text","readonly")),
  "allowance": key => {
    const person = state.circle.members.find(member => member.id === key);
    showForm("Allowance for " + person.name,amountField(person.allowance,"Monthly limit (₹)") +
      '<p class="muted">Enter 0 for no limit. An allowance shows warnings and still lets members record expenses.</p>',
      {submit:form => commit("allowance",{...values(form),member:key})});
  },
  "bill-add": () => billForm(),
  "bill-edit": key => billForm(state.circle.bills.find(bill => bill.id === Number(key))),
  "bill-remove": key => confirm("Remove recurring bill?","Past payments stay in the shared expense history.",
    "bill",{operation:"remove",id:Number(key)},"Remove bill"),
  "bill-pay": key => {
    const bill = state.circle.bills.find(item => item.id === Number(key));
    return commit("bill",{operation:"pay",id:bill.id,occurrence:bill.occurrence});
  },
  "activity": () => {
    const rows = state.circle.activity.map(row => "<tr><td>" + esc(row.at.replace("T"," ")) +
      "</td><td>" + esc(personName(row.actor)) + "</td><td>" + esc(row.action) + "</td></tr>");
    showForm("Circle activity",table(["When","Member","Action"],rows,"No Circle activity yet."));
  },
  "settle": key => {
    const [payer,recipient,amount] = state.circle.outstanding[Number(key)];
    showForm("Record a settlement",'<p class="muted">' + esc(personName(payer)) + " paid " +
      esc(personName(recipient)) + ".</p>" + amountField((amount/100).toFixed(2)),{
      caption:"Record payment",submit:form => commit("settlement",{...values(form),payer,recipient})
    });
  },
  "export": () => reportForm(),
  "open-report": path => api("open_file",{path}),
  "undo": token => commit("undo",{token}),
  "backup": () => fileForm("export"),
  "restore": () => fileForm("restore"),
  "import": () => fileForm("import"),
  "pick": async kind => {
    const result = await api("pick",{kind});
    const field = sheet.querySelector('input[name="path"]');
    if (field && result.path) {
      field.value = result.path;
      field.focus();
    }
  },
  "dismiss": () => dismiss(),
  "exit": async () => {
    stopping = true;
    await api("close");
    closeSheet();
    root.innerHTML = '<main class="welcome"><div class="card welcome-panel">' + brand() +
      "<h1>Keepaside is closed.</h1><p class='muted'>You can close this window.</p></div></main>";
  }
};

async function changeMonth(offset) {
  const d = monthDate(selectedMonth);
  d.setMonth(d.getMonth()+offset);
  const key = String(d.getFullYear()).padStart(4,"0") + "-" + String(d.getMonth()+1).padStart(2,"0");
  if (key >= "1900-01" && key <= state.today.slice(0,7)) {
    selectedMonth = key;
    await load();
  }
}

async function dismiss() {
  const wasBackup = activeForm?.backup;
  closeSheet();
  if (wasBackup) await api("backup_cancel");
}

document.addEventListener("click", async event => {
  const item = event.target.closest("button[data-action]");
  if (!item || item.disabled || stopping || pendingActions.has(item)) return;
  const action = actions[item.dataset.action];
  if (!action || (submitting && sheet.contains(item))) return;
  pendingActions.add(item);
  try {
    await action(item.dataset.key);
  } catch (error) {
    showError(error);
  } finally {
    pendingActions.delete(item);
  }
});

sheet.addEventListener("submit", async event => {
  event.preventDefault();
  if (!activeForm?.submit || submitting) return;
  submitting = true;
  const submitButton = event.target.querySelector("button[type=submit]");
  submitButton.disabled = true;
  sheet.querySelector(".error").textContent = "";
  try {
    await activeForm.submit(event.target);
  } catch (error) {
    showError(error);
  } finally {
    submitButton.disabled = false;
    submitting = false;
  }
});

sheet.addEventListener("cancel", event => {
  event.preventDefault();
  if (!submitting) dismiss().catch(showError);
});

sheet.addEventListener("close",async () => {
  if (sheet.open) return;
  const content = sheet.firstChild;
  if (sheetTrigger && !sheetTrigger.isConnected && document.activeElement === document.body) {
    const replacement = Array.from(root.querySelectorAll("[data-action]")).find(element =>
      element.dataset.action === sheetTrigger.dataset.action && element.dataset.key === sheetTrigger.dataset.key);
    (replacement || root.querySelector("main"))?.focus({preventScroll:true});
  }
  sheetTrigger = null;
  await Promise.allSettled(sheet.getAnimations().map(animation => animation.finished));
  if (!sheet.open && sheet.firstChild === content) {
    sheet.replaceChildren();
    activeForm = null;
  }
});

root.addEventListener("input", event => {
  const field = event.target;
  const result = root.querySelector("#results");
  if (field.hasAttribute("data-filter") && result) {
    filters[field.name] = field.value;
    result.innerHTML = historyResults();
  } else if (field.hasAttribute("data-circle-filter") && result) {
    circleFilters[field.name] = field.value;
    result.innerHTML = circleTable(filteredCircle());
  }
});

window.addEventListener("keydown", event => {
  if (event.ctrlKey && event.key.toLowerCase() === "n" && state?.profile && !sheet.open && !showingIntro) {
    event.preventDefault();
    if (space === "personal") personalForm();
    else if (state.circle) circleEntryForm(null,"expense");
  }
});

load().catch(error => {
  root.setAttribute("aria-busy","false");
  root.innerHTML = '<main class="welcome"><div class="card welcome-panel">' + brand() +
    '<h1>Keepaside could not open.</h1><p class="muted">' + esc(error.message) + "</p></div></main>";
});
setInterval(() => {
  if (!stopping && state?.profile && space === "circle" && !sheet.open && !showingIntro &&
      !document.activeElement?.hasAttribute("data-circle-filter")) {
    load({quiet:true}).catch(() => {});
  }
},3000);


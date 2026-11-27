# SpendSense - Personal Space + Shared Circle

A Python / Tkinter expense tracker with two completely separate spaces:

* **My Personal Space**: private income, personal budget, personal expenses.
* **My Circle**: a shared space for a family or flatmates: shared budget,
  who spent what, allowances, recurring bills.

## Run it

```
cd spendsense_circle
python3 main.py
```

Needs only Python 3.8+ with Tkinter.
Linux: `sudo apt install python3-tk`. Windows/Mac: included with python.org Python.

Run the automatic tests (no window needed): `python3 test_logic.py`

## First-time walk-through (about 2 minutes)

1. **Add person** `Dad`. Add some income and expenses in *My Personal Space*.
2. Switch to **My Circle** (top toggle) and **Create a Circle** ("Sharma Family").
3. Back in Personal, add an expense and tick **Also add to Circle**.
4. Top-right profile menu, **Switch person**, **Add person** `Son`, open
   *My Circle*, **Join a Circle** and pick "Sharma Family".
5. As Dad (organizer): **Members**, **Set allowance** for Son; **Bills**, add Wi-Fi.
6. As Son: add a shared expense and watch the budget bar and allowance react.

## Project structure

| File | Job |
|---|---|
| `main.py` | Starts the app |
| `app.py` | Main window, top toggle, profile picker, safe Circle read-modify-write, alerts, toast |
| `personal_view.py` | My Personal Space (Overview + History tabs, Add/Edit pop-up) |
| `circle_view.py` | My Circle (Overview, Expenses, Members, Bills tabs + dialogs) |
| `widgets.py` | Reusable flat UI parts: buttons, pill toggle, tabs, progress bar, donut, table, dialog |
| `theme.py` | Colours and fonts (light / dark) |
| `logic.py` | All rules and calculations. **No Tkinter**, easy to test |
| `storage.py` | JSON reading/writing, validation, schema |
| `test_logic.py` | 18 automatic tests of the rules and the file handling |

## How privacy works (the key idea for the viva)

```
data/
  settings.json                who uses this app + theme
  personal_dad.json            PRIVATE: income, personal budget, personal expenses
  personal_son.json            PRIVATE
  circle_sharma-family.json    SHARED: members, shared budget, shared expenses
```

* The Circle screens only ever open the **Circle file**. The code in
  `circle_view.py` never reads a personal file, so personal income cannot
  leak into the Circle.
* The Circle file stores *contributions* (amounts a person chooses to put in),
  never anyone's income.
* The only bridge is the **Also add to Circle** checkbox. It is **off by
  default**, appears only for **new expenses**, and copies one expense
  (amount, category, note, date) into the Circle.

## Data schema

`personal_<id>.json`
```
{ "profile": {"id": "son", "name": "Son"}, "budget": 8000.0,
  "circle_file": null | "<path>",
  "transactions": [ {"id": 1, "type": "expense"|"income", "amount": 250.0,
                     "category": "Food", "note": "Lunch",
                     "date": "2026-11-14", "shared": false} ],
  "next_id": 2 }
```

`circle_<name>.json`
```
{ "name": "Sharma Family", "organizer": "dad", "budget": 30000.0,
  "members": [ {"id": "dad", "name": "Dad", "allowance": 0.0} ],
  "transactions": [ {"id": 1, "kind": "expense"|"contribution",
                     "member": "dad", "amount": 1200.0,
                     "category": "Groceries", "note": "", "date": "2026-11-14"} ],
  "bills": [ {"id": 1, "name": "Wi-Fi", "amount": 999.0, "due_day": 5,
              "category": "Bills", "last_paid": "2026-10",
              "created": "2026-09-01"} ] }
```

## Requirement checklist

| Requirement | Where |
|---|---|
| Privacy-first shared budget | Separate files; contributions only (`storage.py`, `circle_view.py`) |
| Personal vs Circle dual view | Top pill toggle in `app.py` |
| Member attribution | Every Circle entry has `member`; shown in the "Added by" column |
| Clean, non-congested UI | Tabs per space; adding happens in pop-ups; one idea per card |
| Budget alerts Green, Yellow, Red + 80% alert | `logic.budget_level`, `ProgressBar`, pop-up warning |
| Contribution summary | "Members" card: contributed / spent per person |
| Filter by member / category | Filters on the Expenses tab |
| Export monthly report | "Export report" (.csv for Excel or .txt) |
| Allowance sub-limit | Organizer: Members, Set allowance; shown to everyone |
| Recurring bills + Mark Paid | Banner on Circle overview; Bills tab |
| "Also add to Circle" checkbox | Add transaction pop-up in Personal Space |

## Honest limitations (good to say in the viva)

* **No server.** Each person runs the app on their own device and the Circle
  is a shared file (for example in a shared folder). The app re-reads the
  latest file before every change and checks for changes every 3 seconds, but
  it is not real-time like WhatsApp.
* **No passwords.** Anyone at your computer could switch to your profile. The
  privacy here is *between the personal and shared data*, not a lock screen.
  A PIN per person would be the next step.
* **Roles are enforced by the app, not by the file.** A person who edits the
  JSON by hand could bypass them (a real product would use a server).

## Reset everything

Close the app and delete the `data` folder.

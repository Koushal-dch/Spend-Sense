# Keepaside for Windows

**Your money. Made simple.**

Keepaside is a portable, offline desktop application for personal finances and shared household expenses. This release uses a redesigned HTML, CSS and JavaScript interface in a Microsoft Edge app window and keeps the SpendSense finance engine and JSON data format.

## Open the app

1. Extract the entire Windows x64 ZIP into a writable folder such as Documents.
2. Open the extracted **Keepaside** folder and double-click **Keepaside.exe**.
3. Create a profile, or select **Import SpendSense data** before adding a new profile. Choose `settings.json` in the old installation's `data` folder and confirm the preview. Existing PINs, personal transactions, Circle data, and schedules migrate with the recognized files.

The ZIP includes the application runtime. You need an x64 Windows installation with Microsoft Edge or Chrome. No Python installation, Node installation, account, or internet connection is needed. The app uses a dedicated browser window without a normal browsing toolbar. A downloaded unsigned executable can trigger Windows publisher prompts.

Keepaside creates a `data` folder beside the executable on first use. Keep the extracted folder together. For a move to a different PC, export a backup first or copy the whole data folder when the app is closed.

## What you can do

| Area | Features |
| --- | --- |
| Personal Space | Add and edit income and expenses. View monthly balances, budget, and spending chart. Filter, sort, export, and undo deletions in History. |
| Insights and planning | Browse six months of data. Set category budgets, reserve money for savings goals, and schedule private monthly income or expenses. |
| My Circle | Create or link a Circle JSON. See spending, members, contributions, allowances and bills. Edit permitted expenses, split costs by equal shares, exact amounts or percentages, and track settlements and activity. |
| Settings and privacy | Switch light and dark appearance, skip or disable the intro, enable Reduce Motion, lock individual profiles with a PIN, and export or restore private backups. |

Use the sidebar to switch Personal and Circle. **Ctrl+N** opens the Add form for the active space. Dialogs support normal keyboard navigation and Escape. An Undo action appears for five seconds after a deletion.

## Data and recovery

- Import copies the existing files. It keeps the original installation available. Local Circles imported from the same data folder are relinked to the new copies. External Circle paths remain linked to the original files.
- Share only the `circle_*.json` file using a shared folder. A Circle contains Circle data. **Also add to Circle** on a new personal expense is the only bridge and deliberately copies amount, category, note and date with member attribution. Its checkbox starts clear.
- Personal profiles keep their PIN material and data locally. PINs are salted and hashed and enter a 30-second cooldown after five wrong attempts. A PIN is a convenience lock. Files and ZIP backups are plain local data that someone with filesystem access can read.
- The app keeps up to two validated prior versions of each changed JSON. A restore previews what it will replace and confirms before writing. Other protected profiles may need to verify their PIN. A copied backup contains private data and belongs in a private location.
- Multiple cooperating desktop processes serialize writes to the same physical file. Independently synchronized file copies can still conflict. Own-file and organizer permissions are enforced by the app.

## Source and development

`desktop.py` serves the app over a loopback-only connection with a per-launch token. `web/` contains the interface. `Launcher.cs` builds the Windows executable and provides native file pickers. `engine/` in the release contains the existing business and storage logic. The app has no CDN assets or public web endpoint. The CPython license is in `runtime/LICENSE.txt`.

For the workspace source layout, run `python desktop.py --serve` from this folder using Python 3.12 and open the printed local URL in a browser. Source mode accepts paths typed into file forms. The portable executable supplies Windows file pickers. To build the ZIP, run `python package_windows.py --python-runtime "<extracted CPython 3.12 x64 embeddable package>"` from the source folder. The build uses the Windows .NET Framework C# compiler. Run `python -m unittest -v test_desktop` for the service tests.

## Check on your Windows display

1. Open the executable from the complete extracted folder. Check the window and taskbar icon, create a sample profile, and verify Light, Dark, and Reduce Motion.
2. Resize the app or move it between monitors. Check that tables scroll, forms keep their buttons visible, and keyboard focus remains visible.
3. Browse to an existing Circle file or deliberately share a new sample expense. Review the Circle totals, record an example settlement, then delete and undo an entry.
4. Use Browse on backup and restore to exercise the native Windows dialogs. Cancel a preview, then confirm using fictional or copied data.

# Keepaside

**Your money. Made simple.**

Keepaside is an INR ledger for one person's finances and shared household expenses. The web app works offline after its first successful load and can be installed from a phone browser. A Cloudflare Workers deployment adds optional personal sync and Circles. The portable Keepaside Windows app retains the SpendSense data format and workflow.

## Run and install

| Use | Steps |
| --- | --- |
| Local web app | Install Node.js 24 or newer. Run `npm ci`, `npm run build`, and `npm run preview`. Open `http://127.0.0.1:4173/`. |
| Android | Open the deployed HTTPS URL in Chrome. Use its **Install app** or **Add to Home screen** menu. |
| iPhone | Open the deployed HTTPS URL in Safari. Use **Share → Add to Home Screen** and open the resulting icon. |
| Windows | Extract the entire portable ZIP and run `Keepaside.exe` on x64 Windows with Edge or Chrome. See the [Windows guide](WINDOWS.md) for source and packaging commands. |

After the web app loads once, the service worker caches the app files and IndexedDB stores your personal ledger. Private browsing, browser storage eviction, clearing site data, and changing the hosting origin can affect access to that local copy. Keep a private backup before moving between browsers or origins. Play Store and App Store distribution are separate from browser installation. [PWA installation](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable) · [Google Play registration](https://support.google.com/googleplay/android-developer/answer/6112435) · [Apple Developer Program](https://developer.apple.com/help/account/membership/program-enrollment/)

## Daily workflows

- **Accounts and statements.** Enter the opening balance when you start tracking. Enter outstanding card debt as a negative opening balance. Use a transfer from bank to card to record a repayment. Select posted entries during reconciliation and compare the cleared balance through the statement date. Transfers and card repayments clear independently on their two accounts.
- **Ledger.** Add income, expenses and transfers. Save a repeatable entry as a template. Filter by category or search by account, note, category and tag. Select multiple rows to update their categories, tags and cleared status or delete them. The first matching merchant rule supplies a blank category.
- **CSV.** Choose the receiving account and preview the ready, duplicate and invalid row counts. Use ISO dates in `Date`, positive amounts with `Type` set to `Income` or `Expense`, or signed `Amount` with negative debits when `Type` is omitted. `Category`, `Note`, `Description`, and `Merchant` are optional. Preview compares repeated occurrences using account, date, direction, amount and normalized note. CSV transfers are excluded from import. JSON backups preserve the full ledger.
- **Plan.** Set monthly category budgets and optional rollover, reserve part of your cash in goals, and record one-off or monthly reminders. Recording payment writes an expense and advances a monthly reminder. The date clamps to shorter months and returns to the original due day in longer months.
- **Circles.** Give the organizer your account code. The organizer issues a one-use code valid for 48 hours and bound to your cloud account. Members record expenses and split them equally, by exact amounts, or by percentages. Organizers can revoke future access while retaining shared history. The Circle calculates suggested payments. The payer records a payment and its recipient confirms receipt. Pending payments do not reduce suggested balances.
- **Backup and restore.** Settings exports a private JSON backup or a transaction CSV. A JSON backup includes the personal ledger and receipt archive and accepts earlier ledger-only JSON backups. Restore previews the counts before replacing this device’s copy. Keep exports private.

- **Receipts.** Attach JPEG, PNG, or WebP receipts while adding or editing transactions. Keepaside prepares a smaller JPEG, strips embedded metadata during re-encoding, and stores it on this device. View, download or remove images in Settings. Receipts remain in that archive when a transaction is deleted, and they travel only in private backups.

### Planning math

All amounts are integer paise. Account balances are opening balance plus income and incoming transfers, less expenses and outgoing transfers through the displayed date. Reconciliation applies the same calculation to cleared entries. Opening balances apply to every report date.

Safe to spend is cash and bank balances less outstanding card debt, unpaid reminders due through month end, and goal reservations, floored at zero. Month-end cash is current cash and bank balances plus signed future entries affecting those accounts through month end, less unpaid reminders. Avoid entering the same upcoming bill both as an unpaid reminder and as a scheduled entry. Budget rollovers add positive cumulative unused budgets from previous months; spending checked against a category budget excludes transfers.

## Move existing data

1. Close the Windows app and copy its data folder. Keep your original Windows installation and backup.
2. To move to another Windows installation, use **Import V3 data** with the old `settings.json`, or restore a Windows backup. The existing profile, PIN, planning, and local Circle files stay in the Windows data format.
3. To start on the web, unlock each profile in Windows and export its complete personal history as CSV. Create an account on the web, open **Settings → Import SpendSense CSV**, review the results and import. Use separate browser profiles if you require separate device-local ledgers. Set opening balances to match the period before the imported transactions to avoid double-counting.
4. Any previous RupeeWeave ledger opened on the same web origin loads from the same browser database. To switch origins, export the old ledger, then restore it in Keepaside.
5. Windows budgets, goals, schedules, local Circle files and PINs are not imported into the web ledger. Keep the old backups and re-create the plans or shared Circles you still use. Windows and web backups are different formats.

## Deploy on the Cloudflare free plan

Use a Cloudflare account on **Workers Free**. Cloudflare advertises that Workers can start without a credit card. Use the assigned `workers.dev` HTTPS address. The self-serve agreement restricts collecting or processing credit-card information on properties using free services. Keepaside stores user-defined account labels and ledger amounts and has no payment-card-number, bank credential, or payment-processing fields. Do not place those details in notes. Review the current provider terms for your intended use. [Workers Free and signup](https://www.cloudflare.com/products/workers/) · [Self-Serve Subscription Agreement](https://www.cloudflare.com/terms/)

1. Run `npm ci` and `npm run build`.
2. Run `npx wrangler login` on the deployment machine and confirm `npx wrangler whoami` shows the intended account.
3. Run `npx wrangler d1 create keepaside` for a new installation. For an existing deployment, keep its database and origin. Copy `wrangler.jsonc` to `wrangler.local.jsonc` in the repo root. In that copy set `database_name` to your D1 database name and replace the all-zero `database_id` with its ID. Keep the `DB` binding and the migrations directory. If Cloudflare asks for a `workers.dev` subdomain, enable one in the Cloudflare dashboard.
4. Run `npx wrangler d1 migrations apply DB --remote --config wrangler.local.jsonc`, then `npx wrangler deploy --config wrangler.local.jsonc`.
5. Open the exact HTTPS URL Wrangler reports. Confirm the home screen and manifest load, that `/api/session` returns 401 while signed out, and that a fictional test ledger survives reconnecting on a second browser. Confirm a new Circle invite and settlement with separate fictional accounts. Keep production and test databases separate.

Current checked limits on 6 December 2026 include 100,000 Worker requests per day and a 10 ms Worker CPU budget per invocation. Static asset requests bypass the Worker and are free and unlimited. D1 allows five million rows read and 100,000 rows written per day, with up to 500 MB per free database and 5 GB total across the account. At limits, cloud requests can fail while the on-device ledger stays usable. Keepaside caps cloud snapshots at 512 KiB and Circles at 30 members and 500 activity records. Keep periodic exports. [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) · [Static assets billing](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) · [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) · [D1 limits](https://developers.cloudflare.com/d1/platform/limits/)

Supabase Free offers 500 MB of database space, 50,000 monthly active users and 1 GB of file storage. Its project can pause after a week of low activity, and its default email sender serves approved team addresses only. The Workers design keeps static files and the API on one HTTPS origin and uses recovery keys without an email-delivery dependency. [Supabase pricing](https://supabase.com/pricing) · [Project pausing](https://supabase.com/docs/guides/platform/free-project-pausing) · [Auth mail limits](https://supabase.com/docs/guides/auth/auth-smtp)

## Cloud and privacy

The application uses device-local data unless you explicitly create a cloud account and link the ledger. A randomly generated recovery key signs in on another device. Save it privately at creation. There is no email reset. Recovery keys, sessions and invitations are stored as hashes. Session cookies are same-origin, Secure, HttpOnly and SameSite Strict, expire after 30 days, and can be signed out individually. Replacing a recovery key requires the current key and revokes all other sessions. Cloud sync is manual and private ledgers are scoped to the authenticated user. Circles store only submitted shared entries. The server checks membership, organizer permissions, payment recipient, request origin, size, and record shape. A stale sync revision triggers review when both sides changed. Both copies can be downloaded before choosing one.

Cloud ledger contents use HTTPS in transit and are readable by the hosting operator. The app does not apply end-to-end encryption. Browser storage and exported backups are readable to people who can access the browser profile or files. Shared Circle actions need connectivity. Receipt attachments are device-local. Bill and subscription reminders appear in the app. Native app-store packages, background push and direct bank feeds are outside this implementation. The Windows loopback API serves only the Windows app and is never part of the hosted deployment.

## Verify and build

```sh
npm ci
npm run build
npm test
npx playwright install chromium
npm run test:browser
npx wrangler d1 migrations apply rupeeweave --local
npx wrangler deploy --dry-run
```

With `npm run dev:cloud` running on loopback, run `node --test tests/cloud-browser.test.mjs` in another terminal. `RUPEEWEAVE_BROWSER` optionally selects an installed Chromium-based browser. Run the two Python test suites separately because the Tk app and Windows web wrapper select different versions of the finance engine.

```powershell
python -m unittest -v test_logic
python -m unittest -v test_desktop
python package_windows.py --python-runtime "<unpacked Python 3.12 x64 embeddable runtime>"
```

GitHub Actions runs web and Windows tests and builds the portable ZIP. Deployment is a separate command using the owner's account.

## Brand

Keepaside is the working product name. It uses the tagline **Your money. Made simple.** The GitHub repository retains its original name and commit history.


# FinTrack — basic version

A phone-first personal expense tracker. Python renders HTML directly; there is no separate frontend framework or API layer.

## Start the project

### One-click setup on another Windows computer

Copy the source project (or extract `output/FinTrack-Windows-Setup.zip`), then double-click **Setup FinTrack.bat**. Keep `setup_windows.ps1` beside it. This supports Windows 10/11 on 64-bit Intel/AMD computers; it is not a macOS/Linux installer.

The first setup needs internet access and a few GB of free space. It finds a compatible Python 3.10–3.14 installation or downloads Python 3.12.10, creates `.venv`, installs `requirements.txt`, downloads MySQL 8.4 and MySQL Workbench if missing, and installs the Microsoft Visual C++ runtime if needed. Windows may ask for permission for that runtime or Workbench installation. Existing local or system-installed Workbench is reused. If missing, setup uses the normal Oracle MSI installer. Downloads use official Python, Oracle and Microsoft URLs; installers/executables are checked for their publisher signatures and Oracle archives for their published checksums.

Setup creates **Personal Expense Tracker**, its six tables and a Workbench connection. A fresh database gets a generated root password in `instance/mysql.json`. MySQL listens only on localhost. If port 3306 is busy, a free port between 3307 and 3326 is selected automatically. Existing project data/passwords are not reset. An incompatible older schema stops setup rather than deleting tables. Progress/errors go to `instance/setup.log`. An interrupted fresh database setup keeps `mysql.pending.json` so a retry can reuse its credentials.

If Workbench alone fails, setup reports that the app/database are ready (exit code 2); it does not reset or block FinTrack. Detailed component logs are `instance/workbench-install.log`, `instance/python-install.log` and `instance/vc-runtime-install.log`. Workbench is only a viewer; the app connects directly to MySQL.

After setup, use **Run FinTrack.bat** for the app or **Open MySQL UI.bat** for the database interface. Workbench may ask for the password from `instance/mysql.json`; it is not saved to the Workbench password field. Register a FinTrack app account separately on a fresh installation.

The distribution ZIP contains source files, not your `.venv`, `instance`, database, credentials or user data. Use it for a fresh computer. If moving an existing installation with its data, copy its complete `instance` folder as well and keep the same MySQL server version; setup rebases its local paths. Do not share that private folder as part of a public/source package.

Installation code is kept in `setup_windows.ps1`, separate from the four application Python files. To check an existing running setup without downloading software:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File setup_windows.ps1 -CheckOnly
```

### Run after setup

Double-click **Run FinTrack.bat**. It starts the configured local MySQL server, then Flask. Open http://127.0.0.1:5000 and sign in or register. Your existing registered account was preserved during simplification.

To start manually from this folder:

```powershell
.\.venv\Scripts\python.exe app.py
```

The local MySQL server starts automatically if needed. Keep the terminal open. Ctrl+C stops Flask; MySQL remains running. **Open MySQL UI.bat** opens the installed Workbench interface.

For a fresh Python environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

MySQL must already be installed/configured. Connection details are in `instance/mysql.json` (see `mysql.example.json`). The database is **Personal Expense Tracker**, host **127.0.0.1**, port **3306**, user **root**. Keep the password file private. `schema_mysql.sql` creates the six tables in an existing database. It does not migrate older installations automatically.

To use your phone, connect it to the computer's Wi-Fi network and open `http://YOUR-COMPUTER-IP:5000`. Find the address with `ipconfig`. The computer must remain on. This is a local academic project.

## Features

- Register, sign in and sign out. Passwords are hashed, and forms use CSRF protection.
- Add or delete manual expenses/income using fixed categories, an amount, date and optional note. A prominent Add transaction button on Overview jumps straight to the form.
- Create shortcuts with a name, amount and category. Tap them on Overview to record today’s expense. Remove shortcuts independently of the expenses already recorded. Undo an accidental tap by deleting its entry in Activity.
- Choose any month on Overview, Activity or Budget to inspect earlier expenditure.
- Set one budget per month. Only counted expenses reduce its remaining balance; income does not increase the budget automatically.
- Import a CSV or PDF table, check extracted expenses and total spending, then save. Credits are excluded.
- Choose whether the whole statement counts against the budget. Unchecked means reference only, excluded from budget totals, savings calculations and charts. Entries still appear in Activity.
- Activity separates **Manually maintained**, **According to statement**, and reference-only spending. Imported entries use the single category **Statement**.
- One pie chart shows category spending; one line chart shows daily spending. Both use counted expenses for the selected month. Empty days in completed periods are zero; future days are blank.
- Add/deduct savings manually with a note. Deductions cannot exceed the recorded savings balance.
- On the first visit in a new month, positive remaining budget is recorded as savings and the last budget amount is copied to the current month. This happens when using the app, not through a background scheduler. The dashboard shows the latest month's automatic savings.

### Statement format

No fixed bank template is required. The importer detects headings after title/account information and recognises names such as Posting Date, Narration, Transaction Details, Paid Out/Paid In, Withdrawal/Deposit, Debit/Credit and Amount/Type. Columns may be reordered. CSV supports commas, semicolons, tabs and pipes, with UTF-8 or UTF-16 text.

PDF extraction first checks tables, then uses the positions of headings and words for borderless tables. Dated text lines with clear debit/credit indicators are also supported. Cover pages can be skipped and borderless statements can continue onto another page without repeating headings. Wrapped descriptions are joined. Scanned images still need a digital statement/CSV export; no OCR has been restored.

Spending is identified using debit/credit columns, transaction types, DR/CR amount suffixes, signed amounts or a consistent running balance with an opening balance. If an amount-only list contains expenses only, select **All listed amounts are expenses** before uploading. This option is not for mixed bank statements; explicit credits remain excluded. Ambiguous amounts, unreadable dates and unclear layouts stop extraction instead of guessing whether a balance/reference is an expense.

Dates support numeric day-first forms, ISO dates, named months and common two-digit years. Numeric dates that could mean either day/month or month/day are treated as day first. Always check dates and totals in the preview. Files are limited to 2 MB, 30 PDF pages and 2,000 imported expenses. Password-protected PDFs need an unlocked export. Unusual layouts may still require a CSV export.

Use `static/sample-statement.csv` as an example, not a mandatory template; its extracted spending is ₹2,110.

The bank-style columns `Serial No | Transaction Date | Value Date | Description | Cheque Number | Debit | Credit | Balance` are also supported, including headings split across lines. The transaction date is used when it precedes the value date. Serial/cheque numbers and the opening balance are not spending. A two-page PDF sample is available at `output/pdf/sample-bank-statement-50-transactions-november-2026.pdf`: 50 posted transactions in November 2026 (45 expenses and 5 credits), plus an opening-balance row. Expected imported spending is ₹20,612.00; leave **All listed amounts are expenses** unchecked.

The identical uploaded file is blocked for the same user. Overlapping statements and manual duplicates are **not automatically matched**. Leave a statement reference-only if its expenses are already in your manual records. To correct an import or change its budget choice, delete the statement and re-upload it. Deletion removes its imported entries only.

Older expenses and budgets can be corrected. This recalculates that month's automatic savings on the next request. If money was already deducted from savings, a historical correction can produce a negative balance; a message explains that in Savings. Savings records do not move actual bank money. Do not manually add the same budget remainder again.

## Small code structure

| File | Work |
|---|---|
| `app.py` | All page routes, authentication, budgets, transactions, savings and statement saving |
| `database.py` | Opens MySQL connections and runs parameterised SQL |
| `statement_parser.py` | Detects CSV/PDF layouts and extracts debit expenses |
| `mysql_database.py` | Starts the local MySQL server for the launchers |
| `schema_mysql.sql` | Defines the six database tables |
| `templates/layout.html` | Shared header, navigation, messages and footer |
| `templates/page.html` | Simple forms and page content |
| `templates/ledger.html` | Shared transaction list |
| `static/style.css` | Responsive phone-first styling |
| `static/charts.js` | Draws the two charts using local Chart.js |
| `tests/test_app.py` | Integration checks in a disposable MySQL database |

The browser submits an HTML form → a route in `app.py` validates it → `database.py` runs SQL → Flask renders the template. JavaScript is only needed to draw charts. All money is stored as integer paise to avoid floating-point calculation errors.

## Database tables

| Table | Stores |
|---|---|
| `users` | Name, email and password hash |
| `transactions` | Expense/income rows, source label and whether they count against budget |
| `budgets` | One amount per user/month |
| `statements` | Filename, file fingerprint, extracted preview, total and saved/draft status |
| `savings` | Signed manual amounts and one automatic amount per closed month |
| `shortcuts` | Saved names, amounts and categories for one-tap expenses |

All data belongs to a user. Deleting a statement cascades to its imported transactions. Repeating a statement save cannot insert its rows twice. Savings/month-end writes use transactions and a per-user lock. Simple manual forms use the normal submit-and-redirect flow; they do not provide advanced duplicate reconciliation.

Removed: receipt scanning/input, line-item categories, recurring bills, goals, custom accounts/categories, budget revision history, export, comparison modes, extra bar charts, SQLite fallback, and the separate source/reconciliation tables. Their routes, modules, templates and tables have been removed.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests create a random temporary MySQL database, run checks and drop that temporary database. They do not clear the project database. The configured database user needs permission to create/drop a test database.

Private recovery copies are in `instance/backups/`. Unused SQLite copies are archived in `legacy-sqlite-files.zip`; current PDF generation sources/screenshots are archived in `current-documentation-source.zip`. These archives are not used by the running app and are excluded from GitHub. Obsolete documentation, temporary test/browser files and downloaded installer caches have been removed.

The updated 24-page presentation guide is `output/pdf/FinTrack-Simplified-Project-Guide.pdf`. It explains every current feature, statement extraction/analysis, frontend-to-backend requests, MySQL connections, authentication, screenshots, numbered code excerpts and presentation questions. Its line references match the 18 December 2026 source snapshot.

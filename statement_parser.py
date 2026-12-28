"""Read varied statement layouts locally, without OCR or a bank-specific template."""
import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

ALIASES = {
    'date': ['date', 'transaction date', 'txn date', 'value date', 'posting date', 'posted date', 'transaction datetime'],
    'description': ['description', 'narration', 'particulars', 'remarks', 'details', 'transaction details', 'merchant', 'payee'],
    'debit': ['debit', 'withdrawal', 'withdrawals', 'withdraw', 'paid out', 'money out', 'payment', 'payments', 'spent', 'debits'],
    'credit': ['credit', 'deposit', 'deposits', 'paid in', 'money in', 'received', 'credits'],
    'amount': ['amount', 'transaction amount', 'txn amount', 'net amount'],
    'type': ['type', 'direction', 'transaction type', 'dr cr', 'debit credit', 'cr dr'],
    'balance': ['balance', 'running balance', 'closing balance', 'available balance'],
}
DATE = r'(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3,9})[-/. ,]+\d{2,4})'
DATED_LINE = re.compile(r'^\s*(' + DATE + r')\b')
MONEY = re.compile(r'(?<![\w/])(?:[-+]?\(?\s*(?:₹|INR|Rs\.?)\s*\d[\d,]*(?:\.\d{1,2})?\)?|[-+]?\(?\d[\d,]*\.\d{2}\)?|[-+]?\d[\d,]*\s*(?:DR|CR))\s*(?:DR|CR)?(?!\w)', re.I)


def header(value):
    text = re.sub(r'\b(inr|rs|rupees|amount|amt)\b|₹|\([^)]*\)', ' ', str(value or '').lower())
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


def field_name(value):
    cleaned = header(value)
    # Amount alone disappears during currency/amount-unit cleanup.
    if not cleaned and re.search(r'\b(amount|amt)\b', str(value), re.I):
        return 'amount'
    for field, aliases in ALIASES.items():
        if cleaned and cleaned in [header(alias) for alias in aliases]:
            return field
    return None


def columns_for(row):
    columns = {}
    for index, cell in enumerate(row):
        name = field_name(cell)
        if name:
            if name == 'date' and name in columns:
                continue
            if name in columns:
                return None
            columns[name] = index
    return columns if 'date' in columns and ('debit' in columns or 'amount' in columns) else None


def number(value):
    text = str(value or '').strip()
    negative = text.startswith('(') or text.startswith('-')
    cleaned = re.sub(r'(?i)INR|Rs\.?|₹|,|\s|DR|CR|[()]', '', text)
    try:
        result = Decimal(cleaned) if cleaned not in ('', '-') else Decimal(0)
        if not result.is_finite() or abs(result) > 100000000 or result * 100 != (result * 100).to_integral_value():
            raise ValueError('Invalid amount; use at most two decimal places.')
        return -abs(int(result * 100)) if negative else int(result * 100)
    except InvalidOperation:
        raise ValueError('An amount could not be read.') from None


def parse_date(value, today):
    text = re.sub(r'\s+', ' ', str(value or '').strip()).replace(',', '')
    # Ignore an optional time following a complete date.
    match = DATED_LINE.match(text)
    if match:
        text = match.group(1)
    for pattern in ('%Y-%m-%d', '%Y/%m/%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d %m %Y', '%d %b %Y', '%d-%b-%Y', '%d/%b/%Y', '%d %B %Y', '%d/%m/%y', '%d-%m-%y', '%d-%b-%y', '%d %b %y', '%m/%d/%Y'):
        try:
            parsed = datetime.strptime(text, pattern).date()
            if parsed > today:
                raise ValueError('Future expenses are not supported.')
            return parsed.isoformat()
        except ValueError as error:
            if str(error) == 'Future expenses are not supported.':
                raise
    raise ValueError('A transaction date could not be read. Please check the preview/source dates.')


def table_rows(table, today, expense_only=False, inherited=None):
    """Find headings after title/account rows, then read rows by their meaning."""
    found = next(((index, columns_for(row)) for index, row in enumerate(table[:50]) if columns_for(row)), None)
    if found:
        start, columns = found
        records = table[start + 1:]
    elif inherited:
        columns, records = inherited, table
    else:
        return None
    signed = any(str(row[columns['amount']] or '').strip().startswith(('-', '(')) for row in records if 'amount' in columns and len(row) > columns['amount'])
    expenses = []
    previous_balance = None
    for index, row in enumerate(records, 1):
        if not any(str(value or '').strip() for value in row):
            continue
        if columns_for(row):
            continue
        def field(name):
            position = columns.get(name)
            return str(row[position] or '').strip() if position is not None and position < len(row) else ''
        dated = bool(DATED_LINE.match(field('date')))
        if not dated:
            # Wrapped narration belongs to the previous expense; metadata/totals do not.
            description = field('description')
            if not field('date') and description and not any(field(key) for key in ('debit','credit','amount','balance')) and expenses:
                expenses[-1]['description'] = (expenses[-1]['description'] + ' ' + description)[:160]
            elif 'opening balance' in ' '.join(str(value or '') for value in row).lower() and field('balance'):
                previous_balance = number(field('balance'))
            elif any(DATED_LINE.match(str(value or '')) for value in row):
                raise ValueError(f'Row {index}: the date columns changed. Please check this statement.')
            elif any(field(key) for key in ('debit','credit','amount')):
                summary = ' '.join(str(value or '') for value in row).strip().lower()
                if not re.match(r'^(grand total|total\b|opening balance|closing balance|brought forward|carried forward)', summary):
                    raise ValueError(f'Row {index}: an amount has no readable date. Check this row before importing.')
            continue
        try:
            if len(row) <= max(columns.values()):
                raise ValueError('A transaction row has missing columns.')
            day = parse_date(field('date'), today)
            balance = number(field('balance')) if field('balance') else None
            if 'debit' in columns:
                debit, credit = number(field('debit')), number(field('credit'))
                if debit < 0 or credit < 0 or (debit and credit):
                    raise ValueError('Debit/credit columns are ambiguous.')
                value = debit
            else:
                raw = field('amount')
                value = number(raw)
                kind = field('type').lower().strip('. ')
                if re.search(r'cr\s*$', raw, re.I) or kind in ('credit','income','cr','deposit','received','money in'):
                    value = 0
                elif re.search(r'dr\s*$', raw, re.I) or kind in ('debit','expense','dr','withdrawal','payment','purchase','spent','money out') or expense_only:
                    value = abs(value)
                elif kind:
                    raise ValueError('Unrecognised transaction direction: ' + kind)
                elif signed:
                    value = abs(value) if value < 0 else 0
                elif balance is not None and previous_balance is not None and abs(balance - previous_balance) == abs(value):
                    value = abs(value) if balance < previous_balance else 0
                else:
                    raise ValueError('Cannot tell money out from money in. If this is an expense-only statement, select “All listed amounts are expenses” and upload again.')
            previous_balance = balance
            if value:
                expenses.append({'date':day, 'description':field('description')[:160] or 'Statement expense', 'amount':value})
        except ValueError as error:
            raise ValueError(f'Row {index}: {error}') from None
    return expenses, columns


def word_table(page, inherited=None):
    """Use header positions to preserve blank debit/credit columns in borderless PDFs."""
    lines = []
    for word in sorted(page.extract_words(), key=lambda w: (round(w['top'] / 3), w['x0'])):
        if not lines or abs(lines[-1][0]['top'] - word['top']) > 4:
            lines.append([])
        lines[-1].append(word)
    layout, first_row = inherited, 0
    for line_index, words in enumerate(lines):
        fields = []
        used = set()
        for index, word in enumerate(words):
            if index in used:
                continue
            # Prefer multiword headings, e.g. Value Date, Paid Out and Running Balance.
            for size in (3, 2, 1):
                group = words[index:index + size]
                if len(group) != size or any(group[j+1]['x0'] - group[j]['x1'] > 35 for j in range(len(group)-1)):
                    continue
                if size > 1 and sum(field_name(w['text']) in ('debit','credit','balance','description','date') for w in group) > 1:
                    continue
                name = field_name(' '.join(w['text'] for w in group))
                if name:
                    used.update(range(index, index + size))
                    if name != 'date' or not any(field[0] == 'date' for field in fields):
                        fields.append((name, word['x0'], group[-1]['x1']))
                    break
        names = [field[0] for field in fields]
        if not columns_for(names) or len(names) != len(set(names)):
            continue
        layout, first_row = fields, line_index + 1
        break
    if layout:
        boundaries = [(layout[i][2] + layout[i+1][1]) / 2 for i in range(len(layout)-1)]
        table = [[field[0] for field in layout]]
        for following in lines[first_row:]:
            row = [''] * len(layout)
            for word in following:
                center = (word['x0'] + word['x1']) / 2
                column = sum(center > boundary for boundary in boundaries)
                row[column] += (' ' if row[column] else '') + word['text']
            table.append(row)
        return table, layout
    return None, inherited


def text_rows(text, today, expense_only):
    """Last fallback for dated text lines with an explicit debit/credit indication."""
    expenses = []
    saw_date = False
    for line in text.splitlines():
        match = DATED_LINE.match(line)
        if not match:
            continue
        saw_date = True
        rest = line[match.end():].strip()
        amounts = list(MONEY.finditer(rest))
        if not amounts:
            # Also allow integer amounts at the end, but do not guess reference numbers.
            last = re.search(r'(?<!\S)[-+]?\d[\d,]*(?:\s*(?:DR|CR))?\s*$', rest, re.I)
            amounts = [last] if last else []
        if len(amounts) != 1:
            raise ValueError('A dated PDF row has multiple possible amounts or no readable amount. Upload a CSV export to avoid confusing a balance/reference with spending.')
        raw = amounts[0].group()
        value = number(raw)
        direction = re.search(r'\b(debit|credit|dr|cr|paid|received|purchase|withdrawal)\b', rest, re.I)
        if direction and direction.group().lower() in ('credit','cr','received'):
            continue
        if not expense_only and not (value < 0 or (direction and direction.group().lower() in ('debit','dr','paid','purchase','withdrawal'))):
            raise ValueError('This PDF has no clear debit/credit columns. If it lists only expenses, select “All listed amounts are expenses”.')
        if value:
            expenses.append({'date':parse_date(match.group(1),today), 'description':rest[:amounts[0].start()].strip()[:160] or 'Statement expense', 'amount':abs(value)})
    return expenses if saw_date else None


def parse_statement(data, filename, today, expense_only=False):
    if not data or len(data) > 2 * 1024 * 1024:
        raise ValueError('Choose a non-empty statement smaller than 2 MB.')
    expenses = []
    try:
        if filename.lower().endswith('.csv'):
            encoding = 'utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
            text = data.decode(encoding)
            result = None
            for separator in (',',';','\t','|'):
                try:
                    table = list(csv.reader(io.StringIO(text), delimiter=separator, strict=True))
                except csv.Error:
                    continue
                if any(columns_for(row) for row in table[:50]):
                    if len(table) > 2100:
                        raise ValueError('Import at most 2,000 transaction rows.')
                    result = table_rows(table,today,expense_only)
                    break
            if result is None:
                raise ValueError('Could not identify the date and amount columns. Keep the original column headings in your CSV export.')
            expenses = result[0]
        elif filename.lower().endswith('.pdf'):
            import pdfplumber
            inherited = None
            word_layout = None
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if not 1 <= len(pdf.pages) <= 30:
                    raise ValueError('Use a PDF with 1–30 pages.')
                for page in pdf.pages:
                    found = False
                    for table in page.extract_tables():
                        result = table_rows(table,today,expense_only)
                        if result is None and inherited and any(DATED_LINE.match(str(cell or '')) for row in table for cell in row):
                            result = table_rows(table,today,expense_only,inherited)
                        if result is not None:
                            rows, inherited = result
                            expenses.extend(rows)
                            found = True
                    if not found:
                        text = page.extract_text() or ''
                        if not text.strip():
                            raise ValueError('A PDF page is a scanned image with no selectable text. Use a digital statement or CSV export.')
                        table, word_layout = word_table(page, word_layout)
                        result = table_rows(table,today,expense_only) if table else None
                        if result is not None:
                            rows, inherited = result
                        else:
                            rows = text_rows(text,today,expense_only)
                        if rows is not None:
                            expenses.extend(rows)
        else:
            raise ValueError('Choose CSV or a text-based PDF statement.')
    except ValueError:
        raise
    except Exception:
        raise ValueError('This statement could not be read. Use an unlocked PDF or UTF-8/UTF-16 CSV export.') from None
    if len(expenses) > 2000:
        raise ValueError('Import at most 2,000 expense rows.')
    if not expenses:
        raise ValueError('No readable expenses were found. Credits, cover pages and summary totals are excluded. Scanned PDFs need a digital/CSV export.')
    return expenses

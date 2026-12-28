"""Statement layout checks, including real PDFs without table borders."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from statement_parser import parse_statement, table_rows

TODAY = date(2026,12,17)


def pdf_bytes(pages):
    """Small valid PDF fixture using built-in Helvetica; no document dependency."""
    objects = [b'', b'']
    objects.append(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
    page_ids = []
    for lines in pages:
        commands = []
        for x,y,text in lines:
            escaped=text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
            commands.append(f'BT /F1 10 Tf {x} {y} Td ({escaped}) Tj ET')
        content='\n'.join(commands).encode('ascii')
        content_id=len(objects)+1
        objects.append(b'<< /Length '+str(len(content)).encode()+b' >>\nstream\n'+content+b'\nendstream')
        page_id=len(objects)+1
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>'.encode())
        page_ids.append(page_id)
    objects[0]=b'<< /Type /Catalog /Pages 2 0 R >>'
    objects[1]=f'<< /Type /Pages /Count {len(page_ids)} /Kids [{" ".join(str(number)+" 0 R" for number in page_ids)}] >>'.encode()
    output=b'%PDF-1.4\n'; offsets=[0]
    for index,obj in enumerate(objects,1):
        offsets.append(len(output)); output+=f'{index} 0 obj\n'.encode()+obj+b'\nendobj\n'
    xref=len(output)
    output+=f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode()
    output+=b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    output+=f'trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
    return output


class StatementLayouts(unittest.TestCase):
    def parse(self,text,**options):
        return parse_statement(text.encode('utf-8'),'statement.csv',TODAY,**options)

    def test_preamble_semicolon_and_aliases(self):
        rows=self.parse('Bank statement\nAccount;Example\nPosting Date;Transaction Details;Paid Out (INR);Paid In (INR);Running Balance\n03-Nov-2026;Lunch;120.50;;879.50\n04-Nov-2026;Refund;;50;929.50\nTotal;;120.50;50;\n')
        self.assertEqual(sum(row['amount'] for row in rows),12050)

    def test_reordered_columns_and_two_dates(self):
        rows=self.parse('Narration,Value Date,Txn Date,Withdrawal Amt.,Deposit Amt.\nLunch,03/11/2026,02/11/2026,40,\n')
        self.assertEqual(rows[0]['amount'],4000)

    def test_serial_cheque_and_multiline_date_headers(self):
        table = [
            ['Serial\nNo','Transaction\nDate','Value\nDate','Description','Cheque\nNumber','Debit','Credit','Balance'],
            ['-','01-11-2026','01-11-2026','Opening Balance','-','-','-','524.90'],
            ['1','02-11-2026','03-11-2026','Salary','-','-','25,000.00','25,524.90'],
            ['2','03-11-2026','04-11-2026','Rent','410003','6,500.00','-','19,024.90'],
        ]
        rows, columns = table_rows(table,TODAY)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0],{'date':'2026-11-03','description':'Rent','amount':650000})
        self.assertEqual(columns['date'],1)

    def test_signed_amounts(self):
        rows=self.parse('Date,Merchant,Amount\n2026-11-03,Bus,-50\n2026-11-04,Refund,100\n2026-11-05,Food,(125.50)\n')
        self.assertEqual(sum(row['amount'] for row in rows),17550)

    def test_amount_suffixes(self):
        rows=self.parse('Date,Details,Amount\n03.11.2026,Food,100.00DR\n04.11.2026,Refund,50.00CR\n')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['amount'],10000)

    def test_expense_only_requires_choice(self):
        data='Date,Merchant,Amount\n03/11/2026,Cafe,100\n04/11/2026,Bus,50\n'
        with self.assertRaisesRegex(ValueError,'expense-only'):
            self.parse(data)
        self.assertEqual(sum(row['amount'] for row in self.parse(data,expense_only=True)),15000)

    def test_explicit_credit_excluded_even_with_expense_choice(self):
        rows=self.parse('Date,Details,Amount,Type\n03/11/2026,Lunch,100,Debit\n04/11/2026,Refund,40,Credit\n',expense_only=True)
        self.assertEqual(len(rows),1)

    def test_opening_balance_direction(self):
        rows=self.parse('Date,Details,Amount,Balance\n,Opening Balance,,1000\n03/11/2026,Lunch,100,900\n04/11/2026,Refund,50,950\n')
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['amount'],10000)

    def test_utf16_and_tab_separated(self):
        data='Date\tDetails\tDebit\tCredit\n03/11/26\tCafe\t75\t\n'.encode('utf-16')
        self.assertEqual(parse_statement(data,'bank.csv',TODAY)[0]['amount'],7500)

    def test_missing_amount_and_ambiguous_direction_fail(self):
        for data in ['Date,Details,Debit,Credit\n03/11/2026,Lunch\n', 'Date,Details,Amount\n03/11/2026,Lunch,100\n', 'Date,Details,Debit\n03/11/2026,Lunch,40\nwrong-date,Bus,50\n']:
            with self.assertRaises(ValueError): self.parse(data)

    def test_real_borderless_pdf_and_continuation_without_headers(self):
        header=[(35,730,'Transaction Date'),(155,730,'Description'),(330,730,'Debit'),(415,730,'Credit'),(505,730,'Balance')]
        first=header+[(35,705,'03/11/2026'),(155,705,'Lunch'),(330,705,'100.00'),(505,705,'900.00'),(35,680,'04/11/2026'),(155,680,'Refund'),(415,680,'50.00'),(505,680,'950.00')]
        second=[(35,730,'05/11/2026'),(155,730,'Bus'),(330,730,'25.00'),(505,730,'925.00')]
        rows=parse_statement(pdf_bytes([first,second]),'bank.pdf',TODAY)
        self.assertEqual(sum(row['amount'] for row in rows),12500)
        self.assertEqual([row['description'] for row in rows],['Lunch','Bus'])

    def test_pdf_cover_page_and_free_text(self):
        pages=[[(35,730,'Bank account statement'),(35,700,'Account holder: Example')],[(35,730,'03/11/2026 Cafe 75.00 DR'),(35,700,'04/11/2026 Refund 25.00 CR')]]
        rows=parse_statement(pdf_bytes(pages),'bank.pdf',TODAY)
        self.assertEqual(sum(row['amount'] for row in rows),7500)

    def test_pdf_ambiguous_multiple_amounts_rejected(self):
        with self.assertRaisesRegex(ValueError,'multiple possible amounts'):
            parse_statement(pdf_bytes([[(35,730,'03/11/2026 Cafe 75.00 DR 925.00')]]),'bank.pdf',TODAY)

    def test_scanned_page_not_silently_skipped(self):
        with self.assertRaisesRegex(ValueError,'scanned image'):
            parse_statement(pdf_bytes([[(35,730,'03/11/2026 Cafe 75.00 DR')],[]]),'bank.pdf',TODAY)


if __name__ == '__main__':
    unittest.main()

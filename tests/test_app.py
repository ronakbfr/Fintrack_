"""Integration tests use a temporary MySQL database, never the user's data."""
import io
import json
import sys
import unittest
import uuid
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pymysql
from app import amount, create_app, today
from database import execute, query, settings
from statement_parser import parse_statement

CSV = b"Date,Description,Debit,Credit\n2026-11-03,Food,100.25,\n2026-11-04,Salary,,5000\n2026-11-05,Bus,50,\n"


class BasicProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = settings().copy()
        cls.name = "fintrack_test_" + uuid.uuid4().hex
        cls.admin = pymysql.connect(host=cls.config['host'], port=cls.config['port'], user=cls.config['user'], password=cls.config['password'], autocommit=True)
        with cls.admin.cursor() as cursor:
            cursor.execute("CREATE DATABASE `" + cls.name + "` CHARACTER SET utf8mb4")
        cls.config['database'] = cls.name
        cls.app = create_app({'TESTING': True, 'MYSQL': cls.config, 'WTF_CSRF_ENABLED': False})

    @classmethod
    def tearDownClass(cls):
        with cls.admin.cursor() as cursor:
            cursor.execute("DROP DATABASE `" + cls.name + "`")
        cls.admin.close()

    def setUp(self):
        self.client = self.app.test_client()
        with self.app.app_context():
            for table in ['transactions', 'statements', 'budgets', 'savings', 'shortcuts', 'users']:
                execute('DELETE FROM ' + table)
        self.client.post('/register', data={'name':'Student','email':'student@example.com','password':'test-pass123'})
        with self.app.app_context():
            self.user = query('SELECT id FROM users', one=True)['id']

    def scalar(self, sql):
        with self.app.app_context():
            return next(iter(query(sql, one=True).values()))

    def upload(self, data=CSV):
        response = self.client.post('/imports', data={'statement': (io.BytesIO(data),'bank.csv')})
        self.assertEqual(response.status_code, 302)
        return response.location

    def manual(self, value='20.50', day='2026-11-02', kind='expense'):
        return self.client.post('/transactions', data={'amount':value,'date':day,'type':kind,'category':'Food','description':'Lunch'})

    def test_auth_and_password_hash(self):
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertNotEqual(self.scalar('SELECT password_hash FROM users'), 'test-pass123')
        self.client.post('/logout')
        self.assertEqual(self.client.get('/transactions').status_code,302)
        response=self.client.post('/login', data={'email':'student@example.com','password':'wrong'})
        self.assertIn(b'incorrect', response.data)
        self.assertEqual(self.client.post('/login', data={'email':'student@example.com','password':'test-pass123'}).status_code,302)

    def test_manual_and_history(self):
        self.manual()
        self.assertEqual(self.scalar('SELECT amount FROM transactions'),2050)
        page=self.client.get('/transactions?month=2026-11')
        self.assertIn(b'Manually maintained',page.data)
        self.assertIn(b'Lunch',page.data)
        self.assertNotIn(b'Lunch',self.client.get('/transactions?month=2026-10').data)

    def test_invalid_manual_inputs(self):
        for value in ['-1','0','NaN','Infinity','0.001','100000001']:
            self.manual(value)
        self.manual(day=(today()+timedelta(days=1)).isoformat())
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)

    def test_statement_preview_and_idempotent_save(self):
        location=self.upload()
        self.assertIn(b'150.25',self.client.get(location).data)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)
        for _ in range(2): self.client.post(location,data={'counts_budget':'yes'})
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),2)
        self.assertEqual(self.scalar('SELECT SUM(amount) FROM transactions WHERE counts_budget=1'),15025)
        page=self.client.get('/transactions?month=2026-11')
        self.assertIn(b'According to statement',page.data)

    def test_reference_statement_excluded_from_budget_and_chart(self):
        self.manual()
        self.client.post(self.upload())
        response=self.client.get('/?month=2026-11')
        text=response.data.decode()
        payload=json.loads(text.split('<script id="chart-data" type="application/json">')[1].split('</script>')[0])
        self.assertEqual(payload['amounts'],[2050])
        self.assertEqual(sum(value or 0 for value in payload['daily']),2050)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),3)

    def test_exact_duplicate_rejected(self):
        self.upload()
        response=self.client.post('/imports',data={'statement':(io.BytesIO(CSV),'another.csv')})
        self.assertIn(b'already been uploaded',response.data)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM statements'),1)

    def test_expense_only_upload_option(self):
        data=b'Transaction Date,Merchant,Amount\n03-Nov-2026,Cafe,75\n'
        response=self.client.post('/imports',data={'expense_only':'yes','statement':(io.BytesIO(data),'card.csv')})
        self.assertEqual(response.status_code,302)
        self.assertIn(b'75.00',self.client.get(response.location).data)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)

    def test_delete_statement_cascades_only_imported_rows(self):
        self.manual()
        location=self.upload()
        self.client.post(location,data={'counts_budget':'yes'})
        self.client.post(location+'/delete')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),1)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM statements'),0)

    def test_ownership(self):
        self.manual()
        location=self.upload()
        entry_id=self.scalar('SELECT id FROM transactions LIMIT 1')
        self.client.post('/register',data={'name':'Other','email':'other@example.com','password':'test-pass123'})
        self.assertEqual(self.client.get(location).status_code,404)
        self.client.post(location+'/delete')
        self.client.post(f'/transactions/{entry_id}/delete')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),1)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM statements'),1)

    def test_budget_and_month_end_savings(self):
        self.client.post('/budget',data={'month':'2026-11','amount':'1000'})
        self.manual('200')
        self.client.get('/savings')
        self.assertEqual(self.scalar("SELECT amount FROM savings WHERE auto_month='2026-11'"),80000)
        for _ in range(2): self.client.get('/')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM savings'),1)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM budgets'),2)
        self.manual('100')
        self.client.get('/savings')
        self.assertEqual(self.scalar("SELECT amount FROM savings WHERE auto_month='2026-11'"),70000)

    def test_counted_statements_reduce_month_end_savings(self):
        self.client.post('/budget',data={'month':'2026-11','amount':'1000'})
        self.client.post(self.upload(),data={'counts_budget':'yes'})
        self.client.get('/savings')
        self.assertEqual(self.scalar("SELECT amount FROM savings WHERE auto_month='2026-11'"),84975)

    def test_savings_add_deduct_limit(self):
        self.client.post('/savings',data={'kind':'add','amount':'500','note':'Pocket money'})
        self.client.post('/savings',data={'kind':'deduct','amount':'200'})
        response=self.client.post('/savings',data={'kind':'deduct','amount':'400'})
        self.assertIn(b'cannot deduct',response.data)
        self.assertEqual(self.scalar('SELECT SUM(amount) FROM savings'),30000)

    def test_income_does_not_count_as_spending(self):
        self.manual('1000',kind='income')
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM transactions WHERE type='expense'"),0)

    def test_forms_csrf_and_pages(self):
        for path in ['/','/transactions','/budget','/imports','/savings','/shortcuts']:
            self.assertEqual(self.client.get(path).status_code,200)
        self.assertEqual(self.client.get('/?month=bad').status_code,400)
        for path in ['/receipts','/bills']:
            self.assertEqual(self.client.get(path).status_code,404)
        self.app.config['WTF_CSRF_ENABLED']=True
        try:
            self.assertEqual(self.client.post('/logout').status_code,400)
        finally:
            self.app.config['WTF_CSRF_ENABLED']=False

    def test_shortcut_create_use_and_delete(self):
        response = self.client.post('/shortcuts', data={'name':'Tea','amount':'15','category':'Food'})
        self.assertEqual(response.status_code,302)
        shortcut_id = self.scalar('SELECT id FROM shortcuts')
        overview = self.client.get('/').data
        self.assertIn(b'Quick add',overview)
        self.assertIn(b'Tea',overview)
        self.assertIn(b'/transactions#add-transaction',overview)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)
        self.client.post(f'/shortcuts/{shortcut_id}/use')
        self.assertEqual(self.scalar('SELECT amount FROM transactions'),1500)
        self.assertEqual(self.scalar('SELECT source FROM transactions'),'manual')
        self.assertEqual(str(self.scalar('SELECT date FROM transactions')),today().isoformat())
        self.client.post(f'/shortcuts/{shortcut_id}/delete')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM shortcuts'),0)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),1)
        entry_id = self.scalar('SELECT id FROM transactions')
        self.client.post(f'/transactions/{entry_id}/delete')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)

    def test_shortcut_validation_and_ownership(self):
        for values in [{'name':'','amount':'10','category':'Food'}, {'name':'Tea','amount':'-1','category':'Food'}, {'name':'Tea','amount':'10','category':'Invalid'}]:
            self.client.post('/shortcuts',data=values)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM shortcuts'),0)
        self.client.post('/shortcuts',data={'name':'Tea','amount':'15','category':'Food'})
        shortcut_id=self.scalar('SELECT id FROM shortcuts')
        self.client.post('/register',data={'name':'Other','email':'other@example.com','password':'test-pass123'})
        self.assertNotIn(b'Tea',self.client.get('/shortcuts').data)
        self.assertEqual(self.client.post(f'/shortcuts/{shortcut_id}/use').status_code,404)
        self.client.post(f'/shortcuts/{shortcut_id}/delete')
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM shortcuts'),1)
        self.assertEqual(self.scalar('SELECT COUNT(*) FROM transactions'),0)

    def test_parser_validation(self):
        rows=parse_statement(CSV,'bank.csv',date(2026,12,17))
        self.assertEqual(sum(row['amount'] for row in rows),15025)
        typed=b'Date,Description,Amount,Type\n03/11/2026,Food,40,debit\n04/11/2026,Salary,100,credit\n'
        self.assertEqual(parse_statement(typed,'bank.csv',date(2026,12,17))[0]['amount'],4000)
        for data in [b'Date,Amount\n2026-11-03,100\n',b'Date,Debit,Credit\n2026-11-03,100,20\n',b'Date,Debit\n2026-11-03,1.001\n',b'Date,Debit\n2099-01-01,10\n']:
            with self.assertRaises(ValueError): parse_statement(data,'bank.csv',date(2026,12,17))

    def test_pdf_table_extraction(self):
        from unittest.mock import MagicMock
        pdf=MagicMock()
        pdf.__enter__.return_value.pages=[MagicMock()]
        pdf.__enter__.return_value.pages[0].extract_tables.return_value=[[['Date','Description','Debit','Credit'],['2026-11-03','Food','150','']]]
        with patch('pdfplumber.open',return_value=pdf):
            self.assertEqual(parse_statement(b'%PDF-1.4','bank.pdf',date(2026,12,17))[0]['amount'],15000)


if __name__ == '__main__':
    unittest.main()

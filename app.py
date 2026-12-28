"""FinTrack: authentication, expenses, budgets, statements and simple savings."""
import calendar
import hashlib
import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from pymysql import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from database import close_db, execute, get_db, init_db, query, settings
from statement_parser import parse_statement

CATEGORIES = ["Food", "Transport", "Groceries", "Bills", "Shopping", "Health", "Education", "Entertainment", "Other"]


def today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def money(value):
    return f"₹{int(value) / 100:,.2f}"


def amount(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 < number <= 100000000 or number * 100 != (number * 100).to_integral_value():
            raise ValueError("Enter a positive amount with at most two decimal places.")
        return int(number * 100)
    except (InvalidOperation, TypeError):
        raise ValueError("Enter a valid amount.") from None


def selected_month():
    month = request.values.get("month", today().strftime("%Y-%m"))
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) or month[:4] == "0000":
        abort(400, "Choose a valid month.")
    return month


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def total_spent(user_id, month):
    row = query("SELECT COALESCE(SUM(amount),0) AS total FROM transactions WHERE user_id=%s AND type='expense' AND counts_budget=1 AND LEFT(date,7)=%s", (user_id, month), one=True)
    return int(row["total"])


def close_months():
    """One savings entry per closed budget month, recalculated after history changes."""
    user_id, current = g.user["id"], today().strftime("%Y-%m")
    db = get_db()
    db.begin()
    try:
        query("SELECT id FROM users WHERE id=%s FOR UPDATE", (user_id,))
        budgets = query("SELECT * FROM budgets WHERE user_id=%s AND month<%s ORDER BY month", (user_id, current))
        for budget in budgets:
            saved = max(0, budget["amount"] - total_spent(user_id, budget["month"]))
            last_day = calendar.monthrange(int(budget["month"][:4]), int(budget["month"][5:]))[1]
            execute("INSERT INTO savings(user_id,amount,note,date,auto_month) VALUES(%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE amount=VALUES(amount)",
                    (user_id, saved, "Month-end budget balance", f"{budget['month']}-{last_day}", budget["month"]))
        if budgets:
            execute("INSERT IGNORE INTO budgets(user_id,month,amount) VALUES(%s,%s,%s)", (user_id, current, budgets[-1]["amount"]))
        db.commit()
    except Exception:
        db.rollback()
        raise


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    folder = Path(app.instance_path)
    folder.mkdir(exist_ok=True)
    secret = folder / "secret.key"
    if not secret.exists():
        secret.write_text(secrets.token_hex(32), encoding="utf-8")
    app.config.update(SECRET_KEY=secret.read_text(encoding="utf-8"), MYSQL=settings(),
                      MAX_CONTENT_LENGTH=2 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    if test_config:
        app.config.update(test_config)
    CSRFProtect(app)
    app.teardown_appcontext(close_db)
    app.jinja_env.filters["money"] = money

    @app.before_request
    def load_user():
        g.user = query("SELECT id,name,email FROM users WHERE id=%s", (session.get("user_id"),), one=True)
        if g.user and request.endpoint != "static":
            close_months()

    @app.after_request
    def headers(response):
        response.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Cache-Control": "no-store"})
        return response

    @app.errorhandler(CSRFError)
    def expired(error):
        return render_template("page.html", page="error", message="Refresh the page and submit the form again."), 400

    @app.errorhandler(404)
    @app.errorhandler(400)
    @app.errorhandler(413)
    def error_page(error):
        message = "Choose a statement smaller than 2 MB." if error.code == 413 else str(error.description)
        return render_template("page.html", page="error", message=message), error.code

    @app.route("/register", methods=["GET", "POST"])
    @app.route("/login", methods=["GET", "POST"])
    def login():
        register = request.path == "/register"
        if request.method == "POST":
            email, password = request.form.get("email", "").strip().lower(), request.form.get("password", "")
            name = request.form.get("name", "").strip()
            try:
                if register:
                    if not name or len(name) > 80 or "@" not in email or len(email) > 254 or not 8 <= len(password) <= 128:
                        raise ValueError("Enter your name, a valid email and a password of 8–128 characters.")
                    user_id = execute("INSERT INTO users(name,email,password_hash) VALUES(%s,%s,%s)", (name, email, generate_password_hash(password)))
                else:
                    user = query("SELECT * FROM users WHERE email=%s", (email,), one=True)
                    if not user or len(password) > 128 or not check_password_hash(user["password_hash"], password):
                        raise ValueError("Email or password is incorrect.")
                    user_id = user["id"]
                session.clear()
                session["user_id"] = user_id
                return redirect(url_for("dashboard"))
            except IntegrityError:
                flash("This email is already registered.")
            except ValueError as error:
                flash(str(error))
        return render_template("page.html", page="auth", register=register)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/")
    @app.get("/insights")
    @login_required
    def dashboard():
        month, user_id = selected_month(), g.user["id"]
        budget = query("SELECT amount FROM budgets WHERE user_id=%s AND month=%s", (user_id, month), one=True)
        rows = query("SELECT * FROM transactions WHERE user_id=%s AND LEFT(date,7)=%s ORDER BY date DESC,id DESC LIMIT 5", (user_id, month))
        categories = query("SELECT category,SUM(amount) AS amount FROM transactions WHERE user_id=%s AND type='expense' AND counts_budget=1 AND LEFT(date,7)=%s GROUP BY category ORDER BY amount DESC", (user_id, month))
        daily = query("SELECT DAY(date) AS day,SUM(amount) AS amount FROM transactions WHERE user_id=%s AND type='expense' AND counts_budget=1 AND LEFT(date,7)=%s GROUP BY DAY(date)", (user_id, month))
        days = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
        daily_map = {row["day"]: int(row["amount"]) for row in daily}
        values = [daily_map.get(day, 0) if month < today().strftime("%Y-%m") or (month == today().strftime("%Y-%m") and day <= today().day) else None for day in range(1, days + 1)]
        chart = {"categories": [row["category"] for row in categories], "amounts": [int(row["amount"]) for row in categories], "days": list(range(1, days + 1)), "daily": values}
        latest = query("SELECT * FROM savings WHERE user_id=%s AND auto_month IS NOT NULL ORDER BY auto_month DESC LIMIT 1", (user_id,), one=True)
        shortcuts = query("SELECT * FROM shortcuts WHERE user_id=%s ORDER BY id", (user_id,))
        return render_template("page.html", page="dashboard", month=month, budget=budget, spent=total_spent(user_id, month), rows=rows, chart=chart, latest=latest, shortcuts=shortcuts)

    @app.route("/shortcuts", methods=["GET", "POST"])
    @login_required
    def shortcuts():
        if request.method == "POST":
            try:
                value = amount(request.form.get("amount"))
                name, category = request.form.get("name", "").strip(), request.form.get("category")
                if not name or len(name) > 40 or category not in CATEGORIES:
                    raise ValueError("Enter a name of 1–40 characters and choose a category.")
                execute("INSERT INTO shortcuts(user_id,name,amount,category) VALUES(%s,%s,%s,%s)", (g.user["id"], name, value, category))
                flash("Shortcut created. Tap it on Overview to record an expense.")
                return redirect(url_for("shortcuts"))
            except ValueError as error:
                flash(str(error))
        rows = query("SELECT * FROM shortcuts WHERE user_id=%s ORDER BY id", (g.user["id"],))
        return render_template("page.html", page="shortcuts", shortcuts=rows, categories=CATEGORIES)

    @app.post("/shortcuts/<int:shortcut_id>/use")
    @login_required
    def use_shortcut(shortcut_id):
        row = query("SELECT * FROM shortcuts WHERE id=%s AND user_id=%s", (shortcut_id, g.user["id"]), one=True)
        if not row:
            abort(404)
        execute("INSERT INTO transactions(user_id,amount,type,category,description,date,source,counts_budget) VALUES(%s,%s,'expense',%s,%s,%s,'manual',1)", (g.user["id"], row["amount"], row["category"], row["name"], today()))
        flash(f"{row['name']} recorded for today. To undo it, delete the entry in Activity.")
        return redirect(url_for("dashboard"))

    @app.post("/shortcuts/<int:shortcut_id>/delete")
    @login_required
    def delete_shortcut(shortcut_id):
        execute("DELETE FROM shortcuts WHERE id=%s AND user_id=%s", (shortcut_id, g.user["id"]))
        flash("Shortcut removed. Previously recorded expenses are kept.")
        return redirect(url_for("shortcuts"))

    @app.route("/transactions", methods=["GET", "POST"])
    @login_required
    def transactions():
        if request.method == "POST":
            try:
                value = amount(request.form.get("amount"))
                entry_date = date.fromisoformat(request.form.get("date", ""))
                kind, category = request.form.get("type"), request.form.get("category")
                note = request.form.get("description", "").strip()
                if entry_date > today() or kind not in ("expense", "income") or category not in CATEGORIES or len(note) > 160:
                    raise ValueError("Check the date, category and note (160 characters maximum).")
                execute("INSERT INTO transactions(user_id,amount,type,category,description,date,source,counts_budget) VALUES(%s,%s,%s,%s,%s,%s,'manual',1)", (g.user["id"], value, kind, category, note, entry_date))
                flash("Transaction added.")
                return redirect(url_for("transactions", month=entry_date.strftime("%Y-%m")))
            except (ValueError, TypeError):
                flash("Check the amount, date, category and note. Future dates are not allowed.")
        month = selected_month()
        rows = query("SELECT * FROM transactions WHERE user_id=%s AND LEFT(date,7)=%s ORDER BY date DESC,id DESC", (g.user["id"], month))
        expenses = [row for row in rows if row["type"] == "expense"]
        totals = {source: sum(row["amount"] for row in expenses if row["source"] == source and row["counts_budget"]) for source in ("manual", "statement")}
        reference = sum(row["amount"] for row in expenses if not row["counts_budget"])
        return render_template("page.html", page="transactions", month=month, rows=rows, totals=totals, reference=reference, categories=CATEGORIES, today=today().isoformat())

    @app.post("/transactions/<int:entry_id>/delete")
    @login_required
    def delete_transaction(entry_id):
        execute("DELETE FROM transactions WHERE id=%s AND user_id=%s AND source='manual'", (entry_id, g.user["id"]))
        return redirect(url_for("transactions", month=selected_month()))

    @app.route("/budget", methods=["GET", "POST"])
    @login_required
    def budget():
        month = selected_month()
        if request.method == "POST":
            try:
                value = amount(request.form.get("amount"))
                execute("INSERT INTO budgets(user_id,month,amount) VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE amount=VALUES(amount)", (g.user["id"], month, value))
                flash("Budget saved.")
                return redirect(url_for("budget", month=month))
            except ValueError as error:
                flash(str(error))
        row = query("SELECT * FROM budgets WHERE user_id=%s AND month=%s", (g.user["id"], month), one=True)
        return render_template("page.html", page="budget", month=month, budget=row, spent=total_spent(g.user["id"], month))

    @app.route("/imports", methods=["GET", "POST"])
    @login_required
    def imports():
        if request.method == "POST":
            try:
                file = request.files.get("statement")
                if not file or not file.filename:
                    raise ValueError("Choose a CSV or text-based PDF statement.")
                data = file.read()
                rows = parse_statement(data, file.filename, today(), expense_only=request.form.get('expense_only') == 'yes')
                entry_id = execute("INSERT INTO statements(user_id,filename,fingerprint,rows_json,total) VALUES(%s,%s,%s,%s,%s)", (g.user["id"], Path(file.filename).name[:160], hashlib.sha256(data).hexdigest(), json.dumps(rows), sum(row["amount"] for row in rows)))
                return redirect(url_for("statement", entry_id=entry_id))
            except IntegrityError:
                flash("This exact statement has already been uploaded. Open it below.")
            except ValueError as error:
                flash(str(error))
        rows = query("SELECT * FROM statements WHERE user_id=%s ORDER BY id DESC", (g.user["id"],))
        return render_template("page.html", page="imports", statements=rows)

    @app.route("/imports/<int:entry_id>", methods=["GET", "POST"])
    @login_required
    def statement(entry_id):
        row = query("SELECT * FROM statements WHERE id=%s AND user_id=%s", (entry_id, g.user["id"]), one=True)
        if not row:
            abort(404)
        items = json.loads(row["rows_json"])
        if request.method == "POST":
            db = get_db()
            db.begin()
            try:
                row = query("SELECT * FROM statements WHERE id=%s AND user_id=%s FOR UPDATE", (entry_id, g.user["id"]), one=True)
                if not row:
                    abort(404)
                if row["status"] == "draft":
                    counted = int(request.form.get("counts_budget") == "yes")
                    for item in items:
                        execute("INSERT INTO transactions(user_id,amount,type,category,description,date,source,counts_budget,statement_id) VALUES(%s,%s,'expense','Statement',%s,%s,'statement',%s,%s)", (g.user["id"], item["amount"], item["description"], item["date"], counted, entry_id))
                    execute("UPDATE statements SET status='saved',counts_budget=%s WHERE id=%s", (counted, entry_id))
                db.commit()
            except Exception:
                db.rollback()
                raise
            flash("Statement saved. Entries are labelled According to statement.")
            return redirect(url_for("imports"))
        return render_template("page.html", page="statement", statement=row, rows=items)

    @app.post("/imports/<int:entry_id>/delete")
    @login_required
    def delete_statement(entry_id):
        execute("DELETE FROM statements WHERE id=%s AND user_id=%s", (entry_id, g.user["id"]))
        flash("Statement and its imported entries removed.")
        return redirect(url_for("imports"))

    @app.route("/savings", methods=["GET", "POST"])
    @login_required
    def savings():
        if request.method == "POST":
            db = get_db()
            try:
                value = amount(request.form.get("amount"))
                kind, note = request.form.get("kind"), request.form.get("note", "").strip()
                if kind not in ("add", "deduct") or len(note) > 160:
                    raise ValueError("Choose add or deduct and keep the note under 160 characters.")
                db.begin()
                query("SELECT id FROM users WHERE id=%s FOR UPDATE", (g.user["id"],))
                balance = int(query("SELECT COALESCE(SUM(amount),0) AS total FROM savings WHERE user_id=%s", (g.user["id"],), one=True)["total"])
                if kind == "deduct" and value > balance:
                    raise ValueError("You cannot deduct more than your savings balance.")
                execute("INSERT INTO savings(user_id,amount,note,date) VALUES(%s,%s,%s,%s)", (g.user["id"], value if kind == "add" else -value, note, today()))
                db.commit()
                return redirect(url_for("savings"))
            except ValueError as error:
                db.rollback()
                flash(str(error))
        rows = query("SELECT * FROM savings WHERE user_id=%s ORDER BY date DESC,id DESC", (g.user["id"],))
        return render_template("page.html", page="savings", rows=rows, balance=sum(row["amount"] for row in rows))

    with app.app_context():
        init_db()
    return app


if __name__ == "__main__":
    from mysql_database import start_local_mysql
    start_local_mysql()
    create_app().run(host="0.0.0.0", port=5000, debug=False)

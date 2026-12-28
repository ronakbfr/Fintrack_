"""One MySQL connection per request; credentials stay in instance/mysql.json."""
import json
from pathlib import Path
import pymysql
from flask import current_app, g


def settings():
    return json.loads((Path(__file__).parent / "instance/mysql.json").read_text(encoding="utf-8"))


def get_db():
    if "db" not in g:
        c = current_app.config["MYSQL"]
        g.db = pymysql.connect(host=c["host"], port=int(c["port"]), user=c["user"], password=c["password"],
                               database=c["database"], charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    return g.db


def query(sql, values=(), one=False):
    with get_db().cursor() as cursor:
        cursor.execute(sql, values)
        return cursor.fetchone() if one else cursor.fetchall()


def execute(sql, values=()):
    with get_db().cursor() as cursor:
        cursor.execute(sql, values)
        return cursor.lastrowid


def close_db(error=None):
    connection = g.pop("db", None)
    if connection:
        connection.close()


def init_db():
    for statement in Path(__file__).with_name("schema_mysql.sql").read_text(encoding="utf-8").split(";"):
        if statement.strip():
            execute(statement)

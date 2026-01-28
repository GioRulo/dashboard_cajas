import pyodbc
from config import CONN_STR

with pyodbc.connect(CONN_STR) as conn:
    cur = conn.cursor()
    cur.execute("SELECT 1")
    print(cur.fetchone())

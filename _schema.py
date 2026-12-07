import sqlite3

c = sqlite3.connect('data/outreach.db')
for r in c.execute("select sql from sqlite_master where name in ('runs','run_steps')"):
    print(r[0])
    print()

import sqlite3
from datetime import datetime

DB = "database.db"

schema = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    email TEXT UNIQUE,
    password_hash TEXT,
    role TEXT DEFAULT 'student',
    is_verified INTEGER DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS otps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    code TEXT,
    purpose TEXT,
    expires_at TEXT,
    created_at TEXT,
    FOREIGN KEY(user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT UNIQUE,
    title TEXT,
    department TEXT,
    guide TEXT,
    created_by INTEGER,
    team_members TEXT,
    status TEXT DEFAULT 'Not Started',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    milestone TEXT,
    status TEXT DEFAULT 'pending',
    note TEXT,
    updated_on TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    filename TEXT,
    filepath TEXT,
    submitted_on TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    evaluator_id INTEGER,
    marks INTEGER,
    remarks TEXT,
    evaluated_on TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(evaluator_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    type TEXT,
    message TEXT,
    created_on TEXT DEFAULT (datetime('now')),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
"""

def init():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.executescript(schema)
    conn.commit()
    conn.close()
    print("DB initialized:", DB)

if __name__ == "__main__":
    init()
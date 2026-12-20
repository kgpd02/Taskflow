PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, login TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('manager','developer','admin')),
 salt TEXT NOT NULL, password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL, expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS memberships (
 project_id INTEGER NOT NULL REFERENCES projects(id), user_id INTEGER NOT NULL REFERENCES users(id),
 PRIMARY KEY(project_id,user_id)
);
CREATE TABLE IF NOT EXISTS tasks (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id), title TEXT NOT NULL,
 goal TEXT NOT NULL DEFAULT '', requirements TEXT NOT NULL DEFAULT '', acceptance TEXT NOT NULL DEFAULT '',
 edge_cases TEXT NOT NULL DEFAULT '', constraints_text TEXT NOT NULL DEFAULT '',
 manager_id INTEGER NOT NULL REFERENCES users(id), developer_id INTEGER REFERENCES users(id),
 status TEXT NOT NULL DEFAULT 'draft', priority TEXT NOT NULL DEFAULT 'normal', due_date TEXT,
 scope_version INTEGER NOT NULL DEFAULT 1, row_version INTEGER NOT NULL DEFAULT 1,
 created_at REAL NOT NULL, published_at REAL, handed_at REAL, started_at REAL, completed_at REAL,
 handoff_json TEXT, blocked_from TEXT
);
CREATE TABLE IF NOT EXISTS requirements_history (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), version INTEGER NOT NULL,
 snapshot TEXT NOT NULL, actor_id INTEGER NOT NULL REFERENCES users(id), at REAL NOT NULL,
 UNIQUE(task_id,version)
);
CREATE TABLE IF NOT EXISTS messages (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), author_id INTEGER REFERENCES users(id),
 phase TEXT NOT NULL, role TEXT NOT NULL, body TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]',
 scope_version INTEGER NOT NULL, at REAL NOT NULL,
 card_patch TEXT NOT NULL DEFAULT '{}', card_base_version INTEGER,
 card_state TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS plans (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), scope_version INTEGER NOT NULL,
 author_id INTEGER NOT NULL REFERENCES users(id), steps TEXT NOT NULL, assumptions TEXT NOT NULL,
 low REAL NOT NULL CHECK(low>0), likely REAL NOT NULL CHECK(likely>=low), high REAL NOT NULL CHECK(high>=likely),
 snapshot TEXT NOT NULL, accepted_at REAL NOT NULL,
 UNIQUE(task_id,scope_version,author_id)
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), actor_id INTEGER REFERENCES users(id),
 kind TEXT NOT NULL, detail TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS time_entries (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), user_id INTEGER NOT NULL REFERENCES users(id),
 phase TEXT NOT NULL, seconds REAL NOT NULL CHECK(seconds>0 AND seconds<=86400),
 day TEXT NOT NULL, comment TEXT NOT NULL, origin TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS timers (
 user_id INTEGER PRIMARY KEY REFERENCES users(id), task_id INTEGER NOT NULL REFERENCES tasks(id),
 phase TEXT NOT NULL, started_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), category TEXT NOT NULL,
 evidence TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users(id),
 attributed_to INTEGER REFERENCES users(id), at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id), title TEXT NOT NULL,
 body TEXT NOT NULL, source TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
 owner_id INTEGER NOT NULL REFERENCES users(id), updated_at REAL NOT NULL,
 UNIQUE(project_id,title)
);
CREATE TABLE IF NOT EXISTS knowledge_versions (
 id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL REFERENCES knowledge(id), version INTEGER NOT NULL,
 title TEXT NOT NULL, body TEXT NOT NULL, source TEXT NOT NULL, author_id INTEGER NOT NULL REFERENCES users(id),
 at REAL NOT NULL, UNIQUE(page_id,version)
);
CREATE TABLE IF NOT EXISTS proposals (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id), task_id INTEGER REFERENCES tasks(id),
 page_id INTEGER REFERENCES knowledge(id), base_version INTEGER,
 title TEXT NOT NULL, body TEXT NOT NULL, source TEXT NOT NULL,
 author_id INTEGER NOT NULL REFERENCES users(id), state TEXT NOT NULL DEFAULT 'pending',
 reviewer_id INTEGER REFERENCES users(id), created_at REAL NOT NULL, reviewed_at REAL
);
CREATE TABLE IF NOT EXISTS assistant_jobs (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id), author_id INTEGER NOT NULL REFERENCES users(id),
 phase TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued', context TEXT NOT NULL,
 created_at REAL NOT NULL, finished_at REAL, error TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS assistant_one_pending ON assistant_jobs(task_id) WHERE state IN ('queued','running');
CREATE INDEX IF NOT EXISTS tasks_project ON tasks(project_id);
CREATE INDEX IF NOT EXISTS events_task ON events(task_id,at);
CREATE INDEX IF NOT EXISTS messages_task ON messages(task_id,id);
CREATE INDEX IF NOT EXISTS times_task ON time_entries(task_id,user_id);


PRAGMA foreign_keys = ON;
CREATE TABLE users (id TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE, revision INTEGER NOT NULL DEFAULT 0, op TEXT, ledger TEXT);
CREATE TABLE sessions (hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE INDEX sessions_by_user ON sessions(user_id,expires);
CREATE TABLE circles (id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL REFERENCES users(id), created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE members (circle_id TEXT NOT NULL REFERENCES circles(id), user_id TEXT NOT NULL REFERENCES users(id), name TEXT NOT NULL, PRIMARY KEY(circle_id,user_id));
CREATE INDEX circles_by_member ON members(user_id,circle_id);
CREATE TABLE invites (hash TEXT PRIMARY KEY, circle_id TEXT NOT NULL REFERENCES circles(id), recipient TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE INDEX invites_by_recipient ON invites(recipient,expires);
CREATE TABLE activity (id TEXT PRIMARY KEY, circle_id TEXT NOT NULL REFERENCES circles(id), author TEXT NOT NULL REFERENCES users(id),
  recipient TEXT REFERENCES users(id), kind TEXT NOT NULL CHECK(kind IN ('expense','payment')), amount INTEGER NOT NULL CHECK(amount>0),
  note TEXT NOT NULL, shares TEXT, confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)), confirmed_at TEXT,
  created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX activity_by_circle ON activity(circle_id,created,id);

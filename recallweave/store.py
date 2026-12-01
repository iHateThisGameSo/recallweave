"""Local, versioned project decisions and the conversations that used them."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import RLock
import unicodedata

from .boundary import ensure_persistable
from .memory import self_introduction


_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    previous INTEGER UNIQUE REFERENCES versions(id),
    subject TEXT NOT NULL, value TEXT NOT NULL,
    source_title TEXT NOT NULL, source_text TEXT NOT NULL,
    private INTEGER NOT NULL CHECK(private IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS versions_by_project ON versions(project_id, subject);
CREATE VIRTUAL TABLE IF NOT EXISTS current_text
    USING fts5(subject, value, source_title, source_text);
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    title TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS chats_by_project ON chats(project_id, id);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    chat_id INTEGER REFERENCES chats(id), model TEXT, effort TEXT,
    request_id TEXT, question TEXT NOT NULL, route TEXT NOT NULL, mode TEXT NOT NULL,
    context TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK(status IN ('pending', 'completed', 'interrupted')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, request_id)
);
CREATE TABLE IF NOT EXISTS aliases (
    project_id INTEGER NOT NULL REFERENCES projects(id),
    chat_id INTEGER NOT NULL REFERENCES chats(id),
    destination TEXT NOT NULL, kind TEXT NOT NULL, literal TEXT NOT NULL,
    alias TEXT NOT NULL UNIQUE,
    PRIMARY KEY(project_id, chat_id, destination, kind, literal)
);
CREATE TABLE IF NOT EXISTS restricted_literals (
    project_id INTEGER NOT NULL REFERENCES projects(id), literal TEXT NOT NULL,
    PRIMARY KEY(project_id, literal)
);
CREATE TABLE IF NOT EXISTS draft_restrictions (
    turn_id INTEGER NOT NULL REFERENCES turns(id), literal TEXT NOT NULL,
    PRIMARY KEY(turn_id, literal)
);
CREATE TABLE IF NOT EXISTS turn_aliases (
    turn_id INTEGER NOT NULL REFERENCES turns(id),
    alias TEXT NOT NULL REFERENCES aliases(alias),
    PRIMARY KEY(turn_id, alias)
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id), chat_id INTEGER NOT NULL REFERENCES chats(id),
    turn_id INTEGER NOT NULL REFERENCES turns(id), proposal_key TEXT NOT NULL,
    kind TEXT NOT NULL, status TEXT NOT NULL, subject TEXT NOT NULL, value TEXT NOT NULL,
    evidence TEXT NOT NULL, previous INTEGER REFERENCES versions(id), version_id INTEGER REFERENCES versions(id),
    private INTEGER NOT NULL CHECK(private IN (0, 1)),
    UNIQUE(turn_id, proposal_key)
);
CREATE INDEX IF NOT EXISTS proposals_by_project ON proposals(project_id,status,id);
CREATE TABLE IF NOT EXISTS turn_versions (
    turn_id INTEGER NOT NULL REFERENCES turns(id),
    version_id INTEGER NOT NULL REFERENCES versions(id),
    position INTEGER NOT NULL,
    PRIMARY KEY(turn_id, version_id)
);
"""

_NO_SUCCESSOR = "NOT EXISTS (SELECT 1 FROM versions newer WHERE newer.previous = v.id)"
_FIELDS = ("subject", "value", "source_title", "source_text", "private")
_COLUMNS = "v.id, v.subject, v.value, v.source_title, v.source_text, v.private, v.previous, v.created_at"
_STOP = set("a an and are as at be by can did do does for from how i in is it me of on or our should the this to was we what when where which who why will with you".split())


# A complete personal question may have no words in common with its source.
# Other requests retain lexical search, including questions about someone else's name.
_PERSONAL_NAME_QUERY = re.compile(
    r"(?:what(?: is|'s) my (?:full )?name|do you (?:know|remember) my (?:full )?name|"
    r"what am i called|como (?:eu )?me chamo|qual (?:[eé] )?(?:o )?meu nome(?: completo)?|"
    r"(?:voc[eê] )?(?:sabe (?:o )?|lembra (?:d[oe] |o )?)meu nome(?: completo)?)"
    r"[?!.]*(?: (?:(?:please )?cite (?:the |your |its )?source|cite a (?:fonte|origem(?: da informa[çc][ãa]o)?))[.!]?)?"
)
_NAME_SUBJECTS = ("name", "my name", "user name", "full name", "nome", "meu nome", "nome completo",
                  "nome do usuário", "nome do usuario")


def personal_name_query(query):
    if len(query) > 240:
        return False
    text = " ".join(unicodedata.normalize("NFC", query).casefold().replace("’", "'").split())
    return _PERSONAL_NAME_QUERY.fullmatch(text) is not None


def _required(text, name):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{name} is required.")
    ensure_persistable(text)
    return text.strip()


def _chat_title(question):
    line = " ".join(question.split())
    return line if len(line) <= 64 else line[:63].rstrip() + "…"


def _memory(row):
    item = dict(row)
    item["private"] = bool(item["private"])
    return item


class Store:
    """SQLite owns the history. A correction appends one immutable successor."""

    def __init__(self, path):
        if str(path) != ":memory:":
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        self._lock = RLock()
        self._db = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA)
            self._migrate_chats()
            self._db.commit()
        except Exception:
            self._db.close()
            raise

    def _migrate_chats(self):
        db = self._db
        columns = {row["name"] for row in db.execute("PRAGMA table_info(turns)")}
        for name, definition in (("chat_id", "INTEGER REFERENCES chats(id)"),
                                 ("model", "TEXT"), ("effort", "TEXT"), ("public_answer", "TEXT"), ("planner_trace", "TEXT"), ("plan_bound", "INTEGER NOT NULL DEFAULT 0")):
            if name not in columns:
                db.execute(f"ALTER TABLE turns ADD COLUMN {name} {definition}")
        db.execute("CREATE INDEX IF NOT EXISTS turns_by_chat ON turns(chat_id, project_id, id)")
        projects = db.execute("SELECT DISTINCT project_id FROM turns WHERE chat_id IS NULL").fetchall()
        for project in projects:
            project_id = project["project_id"]
            chat = db.execute("SELECT id FROM chats WHERE project_id=? ORDER BY id LIMIT 1",
                              (project_id,)).fetchone()
            if chat is None:
                first = db.execute("""SELECT question,created_at FROM turns WHERE project_id=?
                                      AND chat_id IS NULL ORDER BY id LIMIT 1""", (project_id,)).fetchone()
                chat_id = db.execute("INSERT INTO chats(project_id,title,created_at) VALUES (?,?,?)",
                                     (project_id, _chat_title(first["question"]), first["created_at"])).lastrowid
            else:
                chat_id = chat["id"]
            db.execute("UPDATE turns SET chat_id=? WHERE project_id=? AND chat_id IS NULL", (chat_id, project_id))

    def close(self):
        with self._lock:
            self._db.close()

    @contextmanager
    def _write(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise

    def project(self, name):
        name = _required(name, "Project name")
        with self._write() as db:
            db.execute("INSERT INTO projects(name) VALUES (?) ON CONFLICT(name) DO NOTHING", (name,))
            return db.execute("SELECT id FROM projects WHERE name=?", (name,)).fetchone()[0]

    def projects(self):
        with self._lock:
            return [dict(row) for row in self._db.execute("SELECT id,name FROM projects ORDER BY name,id")]

    def create_chat(self, project_id, title="New chat"):
        title = _required(title, "Chat title")
        with self._write() as db:
            return db.execute("INSERT INTO chats(project_id,title) VALUES (?,?)", (project_id, title)).lastrowid

    def chats(self, project_id):
        """List chats in this project, newest creation first."""
        with self._lock:
            rows = self._db.execute("SELECT id,project_id,title,created_at FROM chats WHERE project_id=? ORDER BY id DESC",
                                    (project_id,))
            return [dict(row) for row in rows]

    def check_chat(self, project_id, chat_id):
        with self._lock:
            if type(chat_id) is not int or not self._db.execute(
                    "SELECT 1 FROM chats WHERE project_id=? AND id=?", (project_id, chat_id)).fetchone():
                raise ValueError("This project has no such chat.")

    def alias_for(self, project_id, chat_id, destination, kind, literal):
        destination = _required(destination, "Destination")
        literal = _required(literal, "Alias literal")
        kind = kind.upper()
        if kind not in {"EMAIL", "DOCUMENT", "NUMBER", "IP", "NAME", "PERSON", "ORGANIZATION",
                        "IDENTIFIER", "OTHER", "DATA", "PHONE", "ADDRESS", "CODE", "TEAM"}:
            kind = "DATA"
        with self._write() as db:
            self.check_chat(project_id, chat_id)
            key = (project_id, chat_id, destination, kind, literal)
            row = db.execute("""SELECT alias FROM aliases WHERE project_id=? AND chat_id=?
                AND destination=? AND literal=? ORDER BY rowid LIMIT 1""", (project_id, chat_id, destination, literal)).fetchone()
            if row:
                return row[0]
            alias = f"[RW_{kind}_{secrets.token_hex(12)}]"
            db.execute("INSERT INTO aliases(project_id,chat_id,destination,kind,literal,alias) VALUES (?,?,?,?,?,?)",
                       (*key, alias))
            return alias

    def restrict(self, project_id, literals=()):
        ensure_persistable(list(literals))
        with self._write() as db:
            db.executemany("INSERT OR IGNORE INTO restricted_literals(project_id,literal) VALUES (?,?)",
                           [(project_id, literal) for literal in literals])
            return {r[0] for r in db.execute("SELECT literal FROM restricted_literals WHERE project_id=?", (project_id,))}

    def draft_restrictions(self, project_id, chat_id, turn_id):
        with self._lock:
            return {r[0] for r in self._db.execute("""
                SELECT d.literal FROM draft_restrictions d JOIN turns t ON t.id=d.turn_id
                WHERE t.project_id=? AND t.chat_id=? AND t.id=?""", (project_id, chat_id, turn_id))}

    def issued_aliases(self, project_id, chat_id, destination, turn_id):
        with self._lock:
            rows = self._db.execute("""SELECT a.alias, a.literal FROM aliases a JOIN turn_aliases ta
                ON ta.alias=a.alias JOIN turns t ON t.id=ta.turn_id
                WHERE t.id=? AND a.project_id=? AND a.chat_id=? AND a.destination=?
                AND t.project_id=a.project_id AND t.chat_id=a.chat_id AND t.route=a.destination""",
                (turn_id, project_id, chat_id, destination))
            return dict(rows)

    def suggestions(self, project_id, chat_id=None):
        with self._lock:
            rows = self._db.execute("""SELECT id,chat_id,turn_id,subject,value,evidence,previous,private
                FROM proposals WHERE project_id=? AND status='suggested' AND (? IS NULL OR chat_id=?)
                ORDER BY id DESC""", (project_id, chat_id, chat_id))
            return [dict(row) for row in rows]

    def memory_provenance(self, project_id, version_id):
        with self._lock:
            row = self._db.execute("""SELECT id,chat_id,turn_id,evidence,kind FROM proposals
                WHERE project_id=? AND version_id=? AND status='saved' ORDER BY id LIMIT 1""",
                (project_id, version_id)).fetchone()
            return dict(row) if row else None

    def memory(self, project_id, version_id):
        with self._lock:
            row = self._db.execute(f"SELECT {_COLUMNS} FROM versions v WHERE project_id=? AND id=?",
                                   (project_id, version_id)).fetchone()
            if row is None:
                raise ValueError("This project has no such memory version.")
            return _memory(row)

    def memories(self, project_id):
        with self._lock:
            rows = self._db.execute(f"""SELECT {_COLUMNS} FROM versions v
                WHERE v.project_id=? AND {_NO_SUCCESSOR} ORDER BY v.id DESC""", (project_id,))
            return [_memory(row) for row in rows]

    def private_memories(self, project_id):
        """Return restricted source material, including superseded versions."""
        with self._lock:
            rows = self._db.execute(f"""SELECT {_COLUMNS} FROM versions v
                WHERE v.project_id=? AND v.private=1 ORDER BY v.id DESC""", (project_id,))
            return [_memory(row) for row in rows]

    def current_version(self, project_id, version_id):
        """Resolve a saved citation to its current successor within one project."""
        with self._lock:
            row = self._db.execute(f"""WITH RECURSIVE chain(id) AS (
                SELECT id FROM versions WHERE id=? AND project_id=?
                UNION ALL SELECT v.id FROM versions v JOIN chain ON v.previous=chain.id
                WHERE v.project_id=?
            ) SELECT {_COLUMNS} FROM versions v JOIN chain ON v.id=chain.id
            WHERE {_NO_SUCCESSOR}""", (version_id, project_id, project_id)).fetchone()
            if row is None:
                raise ValueError("This project has no such memory version.")
            return _memory(row)

    def stale_turn_ids(self, project_id, version_id):
        """Trace turns that used a superseded version of this decision."""
        with self._lock:
            self.memory(project_id, version_id)
            rows = self._db.execute("""WITH RECURSIVE lineage(id, previous) AS (
                    SELECT id,previous FROM versions WHERE id=? AND project_id=?
                    UNION ALL
                    SELECT v.id,v.previous FROM versions v JOIN lineage l ON v.id=l.previous
                    WHERE v.project_id=?
                )
                SELECT DISTINCT t.id FROM lineage l JOIN versions newer ON newer.previous=l.id
                JOIN turn_versions tv ON tv.version_id=l.id JOIN turns t ON t.id=tv.turn_id
                WHERE t.project_id=? AND t.status='completed' ORDER BY t.id""", (version_id, project_id, project_id, project_id))
            return [row[0] for row in rows]

    def remember(self, project_id, subject, value, source_title, source_text, private=False, previous=None):
        with self._write() as db:
            return self._remember(db, project_id, subject, value, source_title, source_text, private, previous)

    def _remember(self, db, project_id, subject, value, source_title, source_text, private, previous):
        ensure_persistable({"subject": subject, "value": value, "source_title": source_title, "source_text": source_text})
        fields = tuple(_required(text, name) for name, text in
                       zip(_FIELDS[:4], (subject, value, source_title, source_text))) + (bool(private),)
        if previous is None:
            duplicate = db.execute("""SELECT id FROM versions WHERE project_id=? AND previous IS NULL
                AND subject=? AND value=? AND source_title=? AND source_text=? AND private=?""",
                                   (project_id, *fields)).fetchone()
            if duplicate:
                return duplicate[0]
        else:
            selected = self.memory(project_id, previous)
            newer = db.execute("SELECT * FROM versions WHERE previous=?", (previous,)).fetchone()
            if newer:
                if tuple(newer[key] for key in _FIELDS) == fields:
                    return newer["id"]
                raise ValueError("This memory was corrected. Reopen its current version.")
            if tuple(selected[key] for key in _FIELDS) == fields:
                return previous
        version = db.execute("""INSERT INTO versions
            (project_id,previous,subject,value,source_title,source_text,private)
            VALUES (?,?,?,?,?,?,?)""", (project_id, previous, *fields)).lastrowid
        if previous is not None:
            db.execute("DELETE FROM current_text WHERE rowid=?", (previous,))
        db.execute("INSERT INTO current_text(rowid,subject,value,source_title,source_text) VALUES (?,?,?,?,?)",
                   (version, *fields[:4]))
        return version

    def recall(self, project_id, query, *, public_only=False):
        if personal_name_query(query):
            # A first-person sentence in an imported letter is not evidence about
            # this user. Require a saved proposal sourced from their own turn.
            placeholders = ", ".join("?" for _ in _NAME_SUBJECTS)
            with self._lock:
                rows = self._db.execute(f"""SELECT {_COLUMNS} FROM versions v
                    WHERE v.project_id=? AND v.subject COLLATE NOCASE IN ({placeholders})
                    AND {_NO_SUCCESSOR}
                    AND EXISTS (SELECT 1 FROM proposals p WHERE p.project_id=v.project_id
                        AND p.version_id=v.id AND p.status='saved' AND p.evidence=v.source_text)
                    ORDER BY v.id DESC""", (project_id, *_NAME_SUBJECTS))
                match = None
                for row in rows:
                    introduction = self_introduction(row["source_text"])
                    if not introduction or introduction["value"].casefold() != row["value"].casefold():
                        continue
                    if match is None:
                        match = row
                    elif match["value"].casefold() != row["value"].casefold():
                        return []
                return [_memory(match)] if match is not None and not (public_only and match["private"]) else []
        terms = dict.fromkeys(re.findall(r"[^\W_]+", query[:2048].casefold()))
        words = [term for term in terms if term not in _STOP][:16]
        if not words:
            return []
        expression = " OR ".join(f'"{word}"' for word in words)
        with self._lock:
            rows = self._db.execute(f"""SELECT {_COLUMNS}
                FROM current_text JOIN versions v ON v.id=current_text.rowid
                WHERE current_text MATCH ? AND v.project_id=? AND (?=0 OR v.private=0)
                ORDER BY bm25(current_text, 8, 5, 2, 1), v.id DESC LIMIT 8""",
                                    (expression, project_id, int(public_only)))
            return [_memory(row) for row in rows]

    def begin(self, project_id, question, route, mode, context, memory_ids, request_id=None, *,
              chat_id=None, model=None, effort=None):
        question, route, mode = (_required(v, name) for name, v in
                                 (("Question", question), ("Route", route), ("Mode", mode)))
        if model is not None:
            model = _required(model, "Model")
        if effort is not None:
            effort = _required(effort, "Effort")
        ensure_persistable(context)
        payload = json.dumps(context, ensure_ascii=False, sort_keys=True, allow_nan=False)
        ids = list(dict.fromkeys(memory_ids))
        with self._write() as db:
            if chat_id is None:
                chat = db.execute("SELECT id FROM chats WHERE project_id=? ORDER BY id LIMIT 1",
                                  (project_id,)).fetchone()
                chat_id = chat["id"] if chat else db.execute(
                    "INSERT INTO chats(project_id,title) VALUES (?, 'New chat')", (project_id,)).lastrowid
            elif type(chat_id) is not int or not db.execute(
                    "SELECT 1 FROM chats WHERE project_id=? AND id=?", (project_id, chat_id)).fetchone():
                raise ValueError("This project has no such chat.")
            if request_id is not None:
                request_id = _required(request_id, "Request ID")
                existing = db.execute("SELECT * FROM turns WHERE project_id=? AND request_id=?",
                                      (project_id, request_id)).fetchone()
                if existing is not None:
                    saved_ids = [row[0] for row in db.execute(
                        "SELECT version_id FROM turn_versions WHERE turn_id=? ORDER BY position",
                        (existing["id"],))]
                    saved = tuple(existing[key] for key in ("question", "route", "mode", "context",
                                                            "chat_id", "model", "effort"))
                    if saved != (question, route, mode, payload, chat_id, model, effort) or ids != saved_ids:
                        raise ValueError("Request ID already used for a different turn.")
                    return existing["id"]
            for version in ids:
                current = db.execute(f"""SELECT 1 FROM versions v
                    WHERE v.id=? AND v.project_id=? AND {_NO_SUCCESSOR}""", (version, project_id)).fetchone()
                if current is None:
                    raise ValueError("Selected evidence changed or belongs to another project. Refresh the briefing.")
            db.execute("""UPDATE chats SET title=? WHERE id=? AND title='New chat'
                AND NOT EXISTS (SELECT 1 FROM turns WHERE chat_id=?)""", (_chat_title(question), chat_id, chat_id))
            turn = db.execute("""INSERT INTO turns(project_id,question,route,mode,context,request_id,chat_id,model,effort)
                VALUES (?,?,?,?,?,?,?,?,?)""", (project_id, question, route, mode, payload, request_id,
                                               chat_id, model, effort)).lastrowid
            db.executemany("INSERT INTO turn_versions(turn_id,version_id,position) VALUES (?,?,?)",
                           [(turn, version, i) for i, version in enumerate(ids)])
            return turn

    def bind_plan(self, turn_id, project_id, chat_id, packet):
        """Bind the prepared packet and exact evidence once, before provider dispatch."""
        route = _required(packet["route"], "Route")
        model, effort = packet.get("model"), packet.get("effort")
        if model is not None:
            model = _required(model, "Model")
        if effort is not None:
            effort = _required(effort, "Effort")
        trace = packet.get("planner_trace")
        private_literals = set(packet.get("draft_restrictions", ()))
        ensure_persistable(packet["context"], trace, list(private_literals))
        context = json.dumps(packet["context"], ensure_ascii=False, sort_keys=True, allow_nan=False)
        versions = list(dict.fromkeys(packet["memory_ids"]))
        with self._write() as db:
            turn = db.execute("SELECT * FROM turns WHERE id=? AND project_id=? AND chat_id=?",
                              (turn_id, project_id, chat_id)).fetchone()
            if turn is None or turn["status"] != "pending":
                raise ValueError("This turn is no longer pending in this chat.")
            for version in versions:
                if type(version) is not int or not db.execute(f"""SELECT 1 FROM versions v
                    WHERE v.id=? AND v.project_id=? AND {_NO_SUCCESSOR}""", (version, project_id)).fetchone():
                    raise ValueError("Selected evidence changed or belongs to another project.")
            if turn["plan_bound"]:
                previous = [r[0] for r in db.execute(
                    "SELECT version_id FROM turn_versions WHERE turn_id=? ORDER BY position", (turn_id,))]
                bound_literals = {r[0] for r in db.execute("SELECT literal FROM draft_restrictions WHERE turn_id=?", (turn_id,))}
                if (bound_literals != private_literals or previous != versions or (turn["route"], turn["model"], turn["effort"], turn["context"], turn["planner_trace"])
                        != (route, model, effort, context, trace)):
                    raise ValueError("This turn already has a different dispatch plan.")
                return
            db.execute("UPDATE turns SET route=?,model=?,effort=?,context=?,planner_trace=?,plan_bound=1 WHERE id=?",
                       (route, model, effort, context, trace, turn_id))
            db.executemany("INSERT INTO draft_restrictions(turn_id,literal) VALUES (?,?)",
                           [(turn_id, literal) for literal in private_literals])
            for alias in packet.get("aliases", ()):
                scope = db.execute("SELECT 1 FROM aliases WHERE alias=? AND project_id=? AND chat_id=? AND destination=?",
                                   (alias, project_id, chat_id, route)).fetchone()
                if not scope or alias not in packet["context"]:
                    raise ValueError("Alias does not belong to this dispatch.")
                db.execute("INSERT INTO turn_aliases(turn_id,alias) VALUES (?,?)", (turn_id,alias))
            db.execute("DELETE FROM turn_versions WHERE turn_id=?", (turn_id,))
            db.executemany("INSERT INTO turn_versions(turn_id,version_id,position) VALUES (?,?,?)",
                           [(turn_id, version, i) for i, version in enumerate(versions)])

    def finish(self, turn_id, answer, public_answer=None):
        self._settle(turn_id, "completed", answer, "", public_answer)

    def interrupt(self, turn_id, reason):
        self._settle(turn_id, "interrupted", "", reason)

    def _settle(self, turn_id, status, answer, reason, public_answer=None):
        ensure_persistable(answer, reason, public_answer)
        with self._write() as db:
            written = db.execute("""UPDATE turns SET status=?, answer=?, reason=?, public_answer=?
                WHERE id=? AND status='pending'""", (status, answer, reason, public_answer, turn_id)).rowcount
            if not written:
                row = db.execute("SELECT status,answer,reason FROM turns WHERE id=?", (turn_id,)).fetchone()
                if row is None or tuple(row) != (status, answer, reason):
                    raise ValueError("Turn does not exist or already has a different terminal result.")

    def turns(self, project_id, chat_id=None):
        with self._lock:
            search = "t.project_id=?" if chat_id is None else "t.project_id=? AND t.chat_id=?"
            parameters = (project_id,) if chat_id is None else (project_id, chat_id)
            rows = self._db.execute(f"""SELECT t.*, tv.version_id, newer.id AS successor
                FROM turns t LEFT JOIN turn_versions tv ON tv.turn_id=t.id
                LEFT JOIN versions newer ON newer.previous=tv.version_id
                WHERE {search} ORDER BY t.id, tv.position""", parameters)
            result = {}
            for row in rows:
                turn_id = row["id"]
                if turn_id not in result:
                    turn = {key: row[key] for key in ("id", "question", "route", "mode", "context",
                                                      "answer", "public_answer", "reason", "status", "created_at",
                                                      "chat_id", "model", "effort", "planner_trace")}
                    turn.update(context=json.loads(turn["context"]), memory_ids=[], stale=False)
                    result[turn_id] = turn
                turn = result[turn_id]
                if row["version_id"] is not None:
                    turn["memory_ids"].append(row["version_id"])
                    turn["stale"] |= row["successor"] is not None
            return list(result.values())

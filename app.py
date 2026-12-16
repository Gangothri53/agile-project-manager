"""SprintBoard: agile project management API (Project -> User Story -> Task)."""
import json, os, secrets, sqlite3, threading
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

DB_PATH = os.getenv("DB_PATH", "sprintboard.db")
API_KEY = os.getenv("API_KEY")  # optional shared secret
MAX_ATTEMPTS = 3
STATUS = Literal["todo", "in_progress", "done"]
PRIORITY = Literal["low", "medium", "high"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS stories(id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK(status IN ('todo','in_progress','done')),
  priority TEXT NOT NULL CHECK(priority IN ('low','medium','high')), points INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,
  story_id INTEGER NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
  title TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('todo','in_progress','done')),
  priority TEXT NOT NULL CHECK(priority IN ('low','medium','high')),
  assignee_id INTEGER REFERENCES users(id) ON DELETE SET NULL, due_date TEXT);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
  fail_times INTEGER NOT NULL DEFAULT 0, run_after TEXT NOT NULL, result TEXT, error TEXT);
CREATE INDEX IF NOT EXISTS ix_stories_project ON stories(project_id);
CREATE INDEX IF NOT EXISTS ix_tasks_story ON tasks(story_id);
"""

def db(sql, args=()):
    """Run one statement in its own transaction; return (rows, lastrowid, rowcount)."""
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            cur = con.execute(sql, args)
            return [dict(r) for r in cur.fetchall()], cur.lastrowid, cur.rowcount
    finally:
        con.close()

def rows(sql, args=()):
    return db(sql, args)[0]

def now(delay=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()

class User(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field("", max_length=80)

class Project(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=2000)

class Story(BaseModel):
    project_id: int
    title: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=2000)
    status: STATUS = "todo"
    priority: PRIORITY = "medium"
    points: int = Field(1, ge=0, le=100)

class Task(BaseModel):
    story_id: int
    title: str = Field(min_length=1, max_length=200)
    status: STATUS = "todo"
    priority: PRIORITY = "medium"
    assignee_id: Optional[int] = None
    due_date: Optional[date] = None

def values(item):
    return item.model_dump(mode="json")

def insert(table, data):
    # table and column names come from our own models, never from user input
    sql = f"INSERT INTO {table}({','.join(data)}) VALUES({','.join('?' * len(data))})"
    return db(sql, list(data.values()))[1]

def get_one(table, id):
    found = rows(f"SELECT * FROM {table} WHERE id=?", (id,))
    if not found:
        raise HTTPException(404, f"{table} {id} not found")
    return found[0]

def build_report(project_id):
    tasks = rows("""SELECT t.*, u.name assignee FROM tasks t JOIN stories s ON s.id=t.story_id
        LEFT JOIN users u ON u.id=t.assignee_id WHERE s.project_id=?""", (project_id,))
    done = sum(t["status"] == "done" for t in tasks)
    today = date.today().isoformat()
    workload = {}
    for t in tasks:
        if t["status"] != "done":
            name = t["assignee"] or "Unassigned"
            workload[name] = workload.get(name, 0) + 1
    return {"generated_at": now(), "total_tasks": len(tasks), "done_tasks": done,
            "completion_percent": round(100 * done / len(tasks)) if tasks else 0,
            "overdue": [{"title": t["title"], "due_date": t["due_date"], "assignee": t["assignee"]}
                        for t in tasks if t["due_date"] and t["due_date"] < today and t["status"] != "done"],
            "open_by_assignee": workload}

def process_next_job():
    """Claim and run one due job. Failures retry with exponential backoff."""
    due = rows("SELECT * FROM jobs WHERE status='queued' AND run_after<=? ORDER BY id LIMIT 1", (now(),))
    if not due:
        return False
    job = due[0]
    if not db("UPDATE jobs SET status='running', attempts=attempts+1 WHERE id=? AND status='queued'", (job["id"],))[2]:
        return False
    attempt = job["attempts"] + 1
    try:
        if attempt <= job["fail_times"]:
            raise RuntimeError("Simulated failure (retry demo)")
        db("UPDATE jobs SET status='succeeded', result=?, error=NULL WHERE id=?",
           (json.dumps(build_report(job["project_id"])), job["id"]))
    except Exception as exc:
        status = "failed" if attempt >= MAX_ATTEMPTS else "queued"
        db("UPDATE jobs SET status=?, error=?, run_after=? WHERE id=?",
           (status, str(exc), now(2 ** attempt), job["id"]))
    return True

def worker(stop):
    while not stop.is_set():
        try:
            busy = process_next_job()
        except Exception as exc:  # keep the worker alive
            print("worker error:", exc)
            busy = False
        if not busy:
            stop.wait(1)

def seed():
    if rows("SELECT 1 FROM projects LIMIT 1"):
        return
    people = [insert("users", {"name": n, "role": r}) for n, r in
              [("Asha", "Developer"), ("Ravi", "Developer"), ("Meera", "Tester"), ("Kiran", "Lead")]]
    pid = insert("projects", {"name": "Customer Portal", "description": "Self-service portal for customers"})
    plan = [("User sign-in", "done", "high", 5, ["Design login screen", "Build auth API", "Test sign-in"]),
            ("Order tracking", "in_progress", "high", 8, ["Order status API", "Tracking page", "Email templates"]),
            ("Support tickets", "todo", "medium", 5, ["Ticket form", "Ticket list", "Assign agents"])]
    n = 0
    for title, status, priority, points, names in plan:
        sid = insert("stories", values(Story(project_id=pid, title=title, status=status, priority=priority, points=points)))
        for i, name in enumerate(names):
            state = status if status != "in_progress" else ["done", "in_progress", "todo"][i]
            insert("tasks", values(Task(story_id=sid, title=name, status=state, priority=priority,
                   assignee_id=people[n % 4], due_date=date.today() + timedelta(days=n - 4))))
            n += 1

@asynccontextmanager
async def lifespan(app):
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    con.close()
    seed()
    db("UPDATE jobs SET status='queued' WHERE status='running'")  # recover after a crash
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(timeout=5)

ABOUT = """Manage work as **Project -> User Story -> Task**.

* `status`: todo, in_progress, done. `priority`: low, medium, high.
* Create in order: project, then story (needs `project_id`), then task (needs `story_id`).
* Errors: 400 bad reference, 401 bad API key, 404 not found, 422 invalid input.
* If `API_KEY` is set, send it in the `X-API-Key` header.
* Reports run in the background: POST returns 202, then GET until `succeeded` or `failed`.
"""
app = FastAPI(title="SprintBoard API", description=ABOUT, version="1.0.0", lifespan=lifespan,
              docs_url=None, redoc_url=None)

@app.get("/docs", include_in_schema=False)
def docs():
    """API reference rendered on the server: no scripts, no CDN, works offline."""
    spec, cards = app.openapi(), ""
    models = spec["components"]["schemas"]
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            body = ""
            if "requestBody" in op:
                ref = op["requestBody"]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
                model, items = models[ref], ""
                for name, f in model["properties"].items():
                    kind = " | ".join(f.get("enum", [])) or f.get("type") or "/".join(
                        x.get("format", x.get("type", "")) for x in f.get("anyOf", []))
                    need = " (required)" if name in model.get("required", []) else ""
                    items += f"<li><code>{escape(name)}</code>: {escape(kind)}{need}</li>"
                body = f"<b>Request body (JSON)</b><ul>{items}</ul>"
            query = ", ".join(p["name"] for p in op.get("parameters", []) if p["in"] == "query")
            if query:
                body += f"<p>Query options: <code>{escape(query)}</code></p>"
            codes = ", ".join(op["responses"])
            cards += (f"<section><b class={method}>{method.upper()}</b> <code>{escape(path)}</code>"
                      f"<p>{escape(op.get('summary', ''))}. Responses: {codes}</p>{body}</section>")
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>SprintBoard API</title><style>body{{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:auto;padding:24px;background:#f3f5fa;color:#172033}}
section{{background:#fff;border:1px solid #e2e6ef;border-radius:12px;padding:16px;margin:12px 0}}
b.get{{color:#4457e0}}b.post{{color:#14936b}}b.put{{color:#a86b00}}b.delete{{color:#cf3f55}}pre{{white-space:pre-wrap}}</style>
<h1>SprintBoard API</h1><pre>{escape(ABOUT)}</pre><p><a href="/openapi.json">Raw OpenAPI file</a></p>{cards}""")

@app.middleware("http")
async def security(request: Request, call_next):
    if API_KEY and request.url.path.startswith("/api/"):
        if not secrets.compare_digest(request.headers.get("x-api-key", "").encode(), API_KEY.encode()):
            return JSONResponse({"detail": "Invalid API key"}, 401)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response

@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(request, exc):
    return JSONResponse({"detail": "Referenced record does not exist"}, 400)

def crud(table, Model):
    def list_all():
        return rows(f"SELECT * FROM {table} ORDER BY id")
    def create(item: Model):
        return get_one(table, insert(table, values(item)))
    def read(id: int):
        return get_one(table, id)
    def update(id: int, item: Model):
        get_one(table, id)
        data = values(item)
        db(f"UPDATE {table} SET {','.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), id])
        return get_one(table, id)
    def delete(id: int):
        get_one(table, id)
        db(f"DELETE FROM {table} WHERE id=?", (id,))
    base = f"/api/{table}"
    for path, fn, method, code in [(base, list_all, "GET", 200), (base, create, "POST", 201),
            (base + "/{id}", read, "GET", 200), (base + "/{id}", update, "PUT", 200),
            (base + "/{id}", delete, "DELETE", 204)]:
        app.add_api_route(path, fn, methods=[method], status_code=code, tags=[table], name=f"{fn.__name__} {table}",
            summary=f"{fn.__name__.replace('_', ' ').capitalize()} {table}",
            description={"list_all": f"Return all {table}.", "create": f"Add a record to {table}. Returns it with its new id.",
                         "read": f"Return one record from {table} by id.", "update": f"Replace a record in {table}. Send all fields.",
                         "delete": f"Delete a record from {table}."}[fn.__name__])

for table, model in [("users", User), ("projects", Project), ("stories", Story), ("tasks", Task)]:
    crud(table, model)

@app.get("/api/projects/{id}/tree", tags=["hierarchy"], summary="Get a project with its stories and tasks")
def tree(id: int):
    project = get_one("projects", id)
    project["stories"] = rows("SELECT * FROM stories WHERE project_id=? ORDER BY id", (id,))
    for story in project["stories"]:
        story["tasks"] = rows("SELECT * FROM tasks WHERE story_id=? ORDER BY id", (story["id"],))
    return project

@app.post("/api/projects/{id}/reports", status_code=202, tags=["reports"], summary="Queue a background report")
def request_report(id: int, simulate_failures: int = 0):
    get_one("projects", id)
    fails = max(0, min(simulate_failures, MAX_ATTEMPTS))
    return get_one("jobs", insert("jobs", {"project_id": id, "fail_times": fails, "run_after": now()}))

@app.get("/api/projects/{id}/reports", tags=["reports"], summary="List the latest 10 reports")
def list_reports(id: int):
    found = rows("SELECT * FROM jobs WHERE project_id=? ORDER BY id DESC LIMIT 10", (id,))
    for job in found:
        job["result"] = json.loads(job["result"]) if job["result"] else None
    return found

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))
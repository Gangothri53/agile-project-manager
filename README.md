# SprintBoard
Agile project management for a small team (3-10 people): **Project → User Story → Task**.

## Features
Dashboard with 4 charts, drag-and-drop Kanban board, story hierarchy with progress bars, team management, background reports with retries.

## Setup (Python 3.10+)
    python -m venv .venv
    .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    uvicorn app:app --reload
Open http://127.0.0.1:8000. Sample data loads on first run. Tests: `python -m pytest`.
Optional: set `API_KEY` to require it on every API call. `DB_PATH` changes the database file.
Charts and the font load from a CDN, so they need internet access.

## Architecture
    Browser (HTML/CSS/JS + Chart.js) --REST/JSON--> FastAPI --> SQLite
                                                    worker thread <--> jobs table

## API documentation
Interactive docs: `/docs` (Swagger) and `/openapi.json`.

| Method | Path | Purpose |
|---|---|---|
| GET, POST | /api/{users,projects,stories,tasks} | list, create |
| GET, PUT, DELETE | /api/{resource}/{id} | read, replace, delete |
| GET | /api/projects/{id}/tree | full hierarchy |
| POST | /api/projects/{id}/reports | queue a report (202); `simulate_failures=0..3` |
| GET | /api/projects/{id}/reports | latest 10 jobs and results |

Errors: 400 bad reference, 401 bad key, 404 not found, 422 validation.

## Database schema
| Table | Columns |
|---|---|
| users | id, name, role |
| projects | id, name, description |
| stories | id, project_id (FK, cascade), title, description, status, priority, points |
| tasks | id, story_id (FK, cascade), title, status, priority, assignee_id (FK, set null), due_date |
| jobs | id, project_id (FK, cascade), status, attempts, fail_times, run_after, result (JSON), error |

## Async workflow
A report request stores a `queued` job and returns at once. A worker thread claims it (`running`), builds progress, workload and overdue data, then marks it `succeeded`. On error it re-queues with backoff (2s, then 4s) and marks it `failed` after 3 attempts. Jobs live in SQLite, so they survive restarts; interrupted `running` jobs are re-queued at startup. The UI polls until the job finishes. "Demo retry" forces two failures.

## Design decisions and tradeoffs
- **SQLite with plain SQL:** no setup and a transparent schema; limited concurrent writes and no migrations.
- **In-process worker instead of Celery/Redis:** enough for one server; run a single app process.
- **Vanilla JS:** no build step; a larger UI would benefit from React components.
- **PUT full replacement:** simple, but the last write wins if two people edit together.
- **Story status is set manually,** so the team decides when a story is accepted.

## Security considerations
Input validation (Pydantic), parameterised queries, database constraints, HTML escaping of user text, `nosniff` and frame-deny headers, optional API key compared in constant time.
Limits: no per-user login or roles, no rate limiting. Do not expose publicly without authentication and HTTPS.

## AI usage
I used Claude AI as a development assistant to help with the initial code structure and documentation. I independently worked on setting up and running the application, understanding its functionality, reviewing the implementation, testing the features, and verifying the results. I take responsibility for the final project and its submission.

## With more time
User login and roles, sprints and burndown chart, comments and activity log, pagination, migrations, scheduled email reminders, optimistic locking, Docker and CI
## Screenshots
<img width="1882" height="897" alt="Screenshot 2026-12-16 174436" src="https://github.com/user-attachments/assets/aae46dd0-5c39-4a1f-8ba7-3df5cb99ec52" />
<img width="1907" height="985" alt="Screenshot 2026-12-16 174446" src="https://github.com/user-attachments/assets/64d8ff2c-c685-4009-8f1f-ce05eac30a0f" />
<img width="1897" height="928" alt="Screenshot 2026-12-16 174508" src="https://github.com/user-attachments/assets/26321faa-c696-4a22-a333-9f0e43c3f061" />
<img width="1902" height="927" alt="Screenshot 2026-12-16 174521" src="https://github.com/user-attachments/assets/ba4b50b6-80ca-45f8-8fdf-b24536810803" />
<img width="1912" height="911" alt="Screenshot 2026-12-16 174532" src="https://github.com/user-attachments/assets/7db4bcd4-dbb7-412c-9c7b-dc8613072f60" />

## Demo video
[Watch or download the demo]
(sprintboard_demo.mp4)

# SprintBoard API reference
Base URL: `http://127.0.0.1:8000`. Bodies are JSON. Interactive version: `/docs`.
If `API_KEY` is set, send header `X-API-Key`.

## Endpoints
`{resource}` is `users`, `projects`, `stories` or `tasks`.

| Method | Path | Success | Purpose |
|---|---|---|---|
| GET | /api/{resource} | 200 | list all |
| POST | /api/{resource} | 201 | create |
| GET | /api/{resource}/{id} | 200 | read one |
| PUT | /api/{resource}/{id} | 200 | replace (send all fields) |
| DELETE | /api/{resource}/{id} | 204 | delete (children are removed too) |
| GET | /api/projects/{id}/tree | 200 | project with stories and tasks |
| POST | /api/projects/{id}/reports?simulate_failures=0 | 202 | queue a report (0-3 forced failures) |
| GET | /api/projects/{id}/reports | 200 | latest 10 reports |

## Request bodies (* = required)
| Resource | Fields |
|---|---|
| users | name*, role |
| projects | name*, description |
| stories | project_id*, title*, description, status, priority, points (0-100) |
| tasks | story_id*, title*, status, priority, assignee_id, due_date (YYYY-MM-DD) |

`status`: todo, in_progress, done (default todo). `priority`: low, medium, high (default medium).

## Examples
Create a task: `POST /api/tasks`

    {"story_id": 1, "title": "Write tests", "priority": "high", "assignee_id": 2, "due_date": "2026-12-20"}

Response `201`:

    {"id": 10, "story_id": 1, "title": "Write tests", "status": "todo", "priority": "high", "assignee_id": 2, "due_date": "2026-12-20"}

Queue a report: `POST /api/projects/1/reports` returns `202`:

    {"id": 1, "project_id": 1, "status": "queued", "attempts": 0, ...}

When finished, `GET /api/projects/1/reports` gives each job a `result` with
`total_tasks`, `done_tasks`, `completion_percent`, `overdue` and `open_by_assignee`.

## Errors
| Code | Meaning |
|---|---|
| 400 | referenced record does not exist |
| 401 | missing or wrong API key |
| 404 | record not found |
| 422 | invalid or missing field |

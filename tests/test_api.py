import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
from fastapi.testclient import TestClient
import app as sb

def test_hierarchy_validation_and_cascade():
    with TestClient(sb.app) as c:
        p = c.post("/api/projects", json={"name": "P"}).json()
        s = c.post("/api/stories", json={"project_id": p["id"], "title": "S"}).json()
        t = c.post("/api/tasks", json={"story_id": s["id"], "title": "T"}).json()
        assert c.get(f"/api/projects/{p['id']}/tree").json()["stories"][0]["tasks"][0]["id"] == t["id"]
        assert c.post("/api/tasks", json={"story_id": 9999, "title": "x"}).status_code == 400
        assert c.post("/api/projects", json={"name": ""}).status_code == 422
        assert c.delete(f"/api/projects/{p['id']}").status_code == 204
        assert c.get(f"/api/tasks/{t['id']}").status_code == 404

def test_job_is_accepted():
    with TestClient(sb.app) as c:
        r = c.post("/api/projects/1/reports")
        assert r.status_code == 202

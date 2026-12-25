"""Learn AI hides drafts and keeps a customized employee after the path."""

from __future__ import annotations


def _account(client, label: str) -> tuple[dict[str, str], int]:
    response = client.post("/v1/auth/signup", json={"email": f"{label}@example.com", "password": "password12"})
    assert response.status_code == 200, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['apiKey']}"}, int(body["orgId"])


def test_draft_lesson_is_hidden_from_learners(client):
    owner, _org = _account(client, "learn-draft-owner")
    listed = client.get("/v1/learn/lessons", headers=owner)
    assert listed.status_code == 200, listed.text
    ids = [row["id"] for row in listed.json()["lessons"]]
    assert len(ids) == 7
    assert "draft-voice-update" not in ids
    hidden = client.post("/v1/learn/lessons/draft-voice-update/check", headers=owner)
    assert hidden.status_code == 404
    drafts = client.get("/v1/learn/lessons?includeDrafts=true", headers=owner)
    assert drafts.status_code == 200, drafts.text
    assert any(row["id"] == "draft-voice-update" and row["status"] == "draft" for row in drafts.json()["lessons"])


def test_finishing_the_path_keeps_a_customized_employee_that_can_run(client):
    owner, _org = _account(client, "learn-path-owner")
    employees = client.get("/v1/employees", headers=owner)
    assert employees.status_code == 200, employees.text
    employee = employees.json()["employees"][0]
    employee_id = employee["employeeId"]
    detail = client.get(f"/v1/employees/{employee_id}", headers=owner).json()
    instructions = str((detail.get("employee") or {}).get("profile", {}).get("instructions") or "Trả lời ngắn bằng tiếng Việt.")
    patched = client.patch(
        f"/v1/employees/{employee_id}/draft",
        json={
            "baseVersion": detail["baseVersion"],
            "profile": {"tone": "ngắn, rõ", "instructions": instructions + " Không bịa giá."},
            "work": {"schedule": "mỗi ngày lúc 9 giờ"},
        },
        headers=owner,
    )
    assert patched.status_code == 200, patched.text
    published = client.post(f"/v1/employees/{employee_id}/publish", headers=owner)
    assert published.status_code == 200, published.text
    skill = client.post(
        "/v1/agent/skills",
        json={"name": "Học trả lời khách", "body": "Hỏi size trước khi báo giá.", "tags": ["learn"]},
        headers=owner,
    )
    assert skill.status_code == 200, skill.text
    skill_id = published.json()["employee"].get("skillId") or employee.get("skillId")
    asked = client.post(
        "/v1/agent/ask",
        json={"message": "Tóm tắt vai trò của bạn", "mode": "cheap", "skillId": skill_id},
        headers=owner,
    )
    assert asked.status_code == 200, asked.text
    assert asked.json().get("answer") or asked.json().get("reply")

    lessons = client.get("/v1/learn/lessons", headers=owner).json()["lessons"]
    for lesson in lessons:
        checked = client.post(f"/v1/learn/lessons/{lesson['id']}/check", headers=owner)
        assert checked.status_code == 200, checked.text
        assert checked.json().get("passed") is True, checked.text
        done = client.post(f"/v1/learn/lessons/{lesson['id']}/complete", headers=owner)
        assert done.status_code == 200, done.text

    progress = client.get("/v1/learn/progress", headers=owner)
    assert progress.status_code == 200, progress.text
    kept = progress.json()["progress"]["kept"]["keep-result"]
    assert kept.get("employeeId") == employee_id
    again = client.post(
        "/v1/agent/ask",
        json={"message": "Chạy lại một việc", "mode": "cheap", "skillId": skill_id},
        headers=owner,
    )
    assert again.status_code == 200, again.text

    other, _other_org = _account(client, "learn-path-other")
    foreign = client.get("/v1/learn/progress", headers=other)
    assert foreign.status_code == 200, foreign.text
    assert foreign.json()["progress"]["lessons"] == {}
    assert kept.get("employeeId") not in str(foreign.json())
    owner_progress = client.get("/v1/learn/progress", headers=owner).json()["progress"]
    assert owner_progress["lessons"]["keep-result"]["completed"] is True

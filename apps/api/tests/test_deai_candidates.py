import json

from tests.conftest import login


def _create_version(client, headers, body="首先，我们将提升效率。数据为 20% ，用户说「这是重要信息内容」。"):
    created = client.post("/api/v1/content", json={"title": "去 AI 化测试"}, headers=headers)
    assert created.status_code == 201, created.text
    content_id = created.json()["id"]
    version = client.post(
        f"/api/v1/content/{content_id}/versions",
        json={"title": "原稿", "body": body},
        headers=headers,
    )
    assert version.status_code == 201, version.text
    return content_id, version.json()


def test_candidate_is_non_mutating_and_returns_deterministic_audit(client, monkeypatch):
    from app.services import author_skills

    headers = login(client, "deai-candidate")
    content_id, original = _create_version(client, headers)
    before = client.get(f"/api/v1/content/{content_id}", headers=headers).json()
    calls = []

    def build_prompt(db, user_id, skill_ids):
        calls.append((user_id, skill_ids))
        return "保持原意，避免套话"

    async def generate(db, user_id, prompt, system_prompt):
        assert "保持原意，避免套话" in system_prompt
        return json.dumps({"candidateBody": "总而言之，用户说「这是重要信息内容」。数据为 18%。", "suggestions": ["核对数字"]}, ensure_ascii=False)

    monkeypatch.setattr(author_skills, "build_system_prompt", build_prompt)
    monkeypatch.setattr(author_skills, "generate_text", generate)

    response = client.post(
        f"/api/v1/content/{content_id}/deai-candidates",
        json={"contentVersionId": original["id"], "skillIds": ["skill-a"]},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["originalVersionId"] == original["id"]
    assert data["candidateBody"] == "总而言之，用户说「这是重要信息内容」。数据为 18%。"
    assert data["audit"]["hits"] == [{"ruleId": "sentence-opener", "excerpt": "总而言之", "offset": 0}]
    assert data["audit"]["numericChanges"] == {"removed": ["20%"], "added": ["18%"]}
    assert data["audit"]["quoteChanges"] == {"removed": [], "added": []}
    assert "not" in data["audit"]["disclaimer"].lower() or "不" in data["audit"]["disclaimer"]
    assert len(calls) == 1 and calls[0][1] == ["skill-a"]
    after = client.get(f"/api/v1/content/{content_id}", headers=headers).json()
    assert after["item"]["currentVersionId"] == before["item"]["currentVersionId"]
    assert [v["id"] for v in after["versions"]] == [v["id"] for v in before["versions"]]


def test_accept_creates_deai_version_with_server_recomputed_audit(client, monkeypatch):
    from app.services import article_workflow

    headers = login(client, "deai-accept")
    content_id, original = _create_version(client, headers)
    monkeypatch.setattr(article_workflow, "load_lexicon", lambda db: {})

    response = client.post(
        f"/api/v1/content/{content_id}/deai-candidates/accept",
        json={
            "originalVersionId": original["id"],
            "candidateBody": "版本中保留 18% 数据。",
            "audit": {"forged": True},
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    version = response.json()
    assert version["sourceType"] == "deai"
    assert version["versionNo"] == original["versionNo"] + 1
    assert version["body"] == "版本中保留 18% 数据。"
    summary = json.loads(version["summary"])
    assert summary["deaiAudit"]["numericChanges"] == {
        "removed": ["20%"], "added": ["18%"]
    }
    assert summary["deaiAudit"]["quoteChanges"]["removed"] == ["这是重要信息内容"]
    detail = client.get(f"/api/v1/content/{content_id}", headers=headers).json()
    assert detail["item"]["currentVersionId"] == version["id"]


def test_candidate_and_accept_are_owner_and_version_scoped(client):
    own_headers = login(client, "deai-owner-a")
    foreign_headers = login(client, "deai-owner-b")
    content_id, version = _create_version(client, own_headers)

    response = client.post(
        f"/api/v1/content/{content_id}/deai-candidates",
        json={"contentVersionId": version["id"], "skillIds": ["private-skill"]},
        headers=foreign_headers,
    )
    assert response.status_code == 404

    foreign_content, foreign_version = _create_version(client, foreign_headers)
    response = client.post(
        f"/api/v1/content/{content_id}/deai-candidates",
        json={"contentVersionId": foreign_version["id"], "skillIds": ["private-skill"]},
        headers=own_headers,
    )
    assert response.status_code == 404

    response = client.post(
        f"/api/v1/content/{content_id}/deai-candidates/accept",
        json={"originalVersionId": version["id"], "candidateBody": "候选正文"},
        headers=foreign_headers,
    )
    assert response.status_code == 404


def test_candidate_rejects_empty_or_overlong_skill_list(client):
    headers = login(client, "deai-invalid-skills")
    content_id, version = _create_version(client, headers)
    for skill_ids in ([], [f"skill-{i}" for i in range(6)]):
        response = client.post(
            f"/api/v1/content/{content_id}/deai-candidates",
            json={"contentVersionId": version["id"], "skillIds": skill_ids},
            headers=headers,
        )
        assert response.status_code == 422, response.text

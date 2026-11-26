from __future__ import annotations


def _login(client, subject: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"subject": subject, "displayName": subject},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_topic_ideas_create_list_filter_and_update(client):
    headers = _login(client, "topic-ideas-owner")
    created = client.post(
        "/api/v1/topic-ideas",
        json={
            "title": "  可持续城市  ",
            "summary": "观察公共空间的变化",
            "track": "城市观察",
            "tags": ["交通", "城市更新"],
            "favorite": True,
        },
        headers=headers,
    )

    assert created.status_code == 201, created.text
    idea = created.json()
    assert idea["title"] == "可持续城市"
    assert idea["status"] == "new"
    assert idea["favorite"] is True
    assert idea["tags"] == ["交通", "城市更新"]

    listed = client.get(
        "/api/v1/topic-ideas?q=城市&track=城市观察&favorite=true",
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["items"]] == [idea["id"]]

    updated = client.patch(
        f"/api/v1/topic-ideas/{idea['id']}",
        json={"status": "developing", "summary": "补充采访方向"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "developing"
    assert updated.json()["summary"] == "补充采访方向"
    assert updated.json()["title"] == "可持续城市"


def test_topic_ideas_are_isolated_and_foreign_items_look_missing(client):
    owner = _login(client, "topic-ideas-isolation-owner")
    other = _login(client, "topic-ideas-isolation-other")
    created = client.post(
        "/api/v1/topic-ideas", json={"title": "私人选题"}, headers=owner
    )
    assert created.status_code == 201, created.text
    idea_id = created.json()["id"]

    assert client.get(f"/api/v1/topic-ideas/{idea_id}", headers=other).status_code == 404
    assert client.patch(
        f"/api/v1/topic-ideas/{idea_id}", json={"favorite": True}, headers=other
    ).status_code == 404
    assert client.delete(f"/api/v1/topic-ideas/{idea_id}", headers=other).status_code == 404
    assert client.get("/api/v1/topic-ideas", headers=other).json()["items"] == []

    deleted = client.delete(f"/api/v1/topic-ideas/{idea_id}", headers=owner)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/topic-ideas/{idea_id}", headers=owner).status_code == 404


def test_topic_ideas_cursor_pagination_preserves_filters_without_duplicates(client):
    headers = _login(client, "topic-ideas-pagination")
    for index in range(5):
        created = client.post(
            "/api/v1/topic-ideas",
            json={"title": f"分页选题 {index}", "track": "长期观察", "favorite": index % 2 == 0},
            headers=headers,
        )
        assert created.status_code == 201, created.text

    first = client.get(
        "/api/v1/topic-ideas?track=长期观察&favorite=true&limit=2", headers=headers
    )
    assert first.status_code == 200, first.text
    first_ids = [row["id"] for row in first.json()["items"]]
    cursor = first.headers.get("X-Next-Cursor")
    assert len(first_ids) == 2
    assert cursor

    second = client.get(
        f"/api/v1/topic-ideas?track=长期观察&favorite=true&limit=2&cursor={cursor}",
        headers=headers,
    )
    assert second.status_code == 200, second.text
    second_ids = [row["id"] for row in second.json()["items"]]
    assert len(second_ids) == 1
    assert not set(first_ids) & set(second_ids)
    assert second.headers.get("X-Next-Cursor") is None


def test_topic_ideas_search_matches_tag_contents(client):
    headers = _login(client, "topic-ideas-tag-search")
    created = client.post(
        "/api/v1/topic-ideas",
        json={
            "title": "长期观察一个方向",
            "summary": "尚未展开具体想法",
            "tags": ["跨页专属标签词"],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text

    searched = client.get("/api/v1/topic-ideas?q=专属标签", headers=headers)
    assert searched.status_code == 200, searched.text
    assert [row["id"] for row in searched.json()["items"]] == [created.json()["id"]]


def test_topic_ideas_tag_search_pages_without_matching_json_punctuation(client):
    headers = _login(client, "topic-ideas-tag-pages")
    for index in range(3):
        created = client.post(
            "/api/v1/topic-ideas",
            json={"title": f"无关选题 {index}", "summary": "没有目标词", "tags": ["交通"]},
            headers=headers,
        )
        assert created.status_code == 201, created.text
    tagged = []
    for index in range(3):
        created = client.post(
            "/api/v1/topic-ideas",
            json={"title": f"档案 {index}", "summary": "正文不含检索词", "tags": [f"跨页标签{index}"]},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        tagged.append(created.json()["id"])

    first = client.get("/api/v1/topic-ideas?q=跨页标签&limit=2", headers=headers)
    assert first.status_code == 200, first.text
    first_ids = [row["id"] for row in first.json()["items"]]
    cursor = first.headers.get("X-Next-Cursor")
    assert len(first_ids) == 2
    assert cursor
    assert set(first_ids) <= set(tagged)

    second = client.get(f"/api/v1/topic-ideas?q=跨页标签&limit=2&cursor={cursor}", headers=headers)
    assert second.status_code == 200, second.text
    second_ids = [row["id"] for row in second.json()["items"]]
    assert second_ids and set(second_ids) <= set(tagged)
    assert len(second_ids) == 1
    assert not set(first_ids) & set(second_ids)
    assert set(first_ids + second_ids) == set(tagged)

    punctuation = client.get("/api/v1/topic-ideas?q=%22", headers=headers)
    assert punctuation.status_code == 200, punctuation.text
    assert punctuation.json()["items"] == []


def test_topic_ideas_validate_payload_and_pagination(client):
    headers = _login(client, "topic-ideas-validation")
    assert client.post("/api/v1/topic-ideas", json={"title": "  "}, headers=headers).status_code == 422
    assert client.post(
        "/api/v1/topic-ideas", json={"title": "标题", "status": "viral"}, headers=headers
    ).status_code == 422
    assert client.get("/api/v1/topic-ideas?limit=201", headers=headers).status_code == 422
    assert client.post("/api/v1/topic-ideas", json={"title": "未登录"}).status_code == 401

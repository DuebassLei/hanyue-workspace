from app.services import image_studio_reference_catalog as catalog


def test_catalog_pagination_search_and_builtin_identity():
    first = catalog.catalog_page("pose", "", 0, 20)
    second = catalog.catalog_page("pose", "", 20, 20)
    assert first["total"] > 1000
    assert len(first["items"]) == len(second["items"]) == 20
    assert first["items"][0]["id"] == "builtin:pose:sitting"
    assert set(x["id"] for x in first["items"]).isdisjoint(x["id"] for x in second["items"])
    item = second["items"][0]
    assert item["id"] in [x["id"] for x in catalog.catalog_page("pose", item["name"], 0, 100)["items"]]


def test_reference_search_includes_category_and_tags():
    spring = catalog.catalog_page('clothes', '春季穿搭', 0, 100)
    assert any(row['id'] == 'reference:clothes:costume-zh:SPR-0001' for row in spring['items'])
    tagged = catalog.catalog_page('clothes', '荷叶边', 0, 100)
    assert any(row['id'] == 'reference:clothes:costume-zh:SPR-0001' for row in tagged['items'])
    assert all('_search' not in row for row in spring['items'])


def test_pose_and_portrait_prompts_preserve_reference_metadata():
    poses = catalog.all_catalog('pose')
    front = next(row for row in poses if row['id'] == 'reference:pose:pose-zh:full_sexy_P001_front')
    high = next(row for row in poses if row['id'] == 'reference:pose:pose-zh:full_sexy_P001_high')
    assert '正面' in front['prompt']
    assert '俯视' in high['prompt']
    assert front['prompt'] != high['prompt']
    portrait = next(row for row in catalog.all_catalog('portrait') if row['id'] == 'reference:portrait:portrait-zh:f71f980dde3')
    assert '正脸参考' in portrait['prompt']
    assert '短发' in portrait['prompt']


def test_local_thumbnail_and_opaque_invalid_tokens():
    item = next(x for x in catalog.catalog_page("pose", "", 10, 50)["items"] if x["thumbnailUrl"])
    token = item["thumbnailUrl"].rsplit("/", 1)[-1]
    assert catalog.thumbnail_path(token).is_file()
    assert catalog.thumbnail_path("../../NOTICE.md") is None
    assert catalog.thumbnail_path("0" * 64) is None


def test_remote_anime_thumbnails_not_proxied():
    item = next(x for x in catalog.all_catalog("clothes") if "costume-anime-zh" in x["id"])
    assert item["thumbnailUrl"] is None
    assert not item["referenceAvailable"]


def test_catalog_http_auth_and_thumbnail(client):
    base = '/api/v1/ai/image-studio/catalog'
    assert client.get(base, params={'kind': 'pose'}).status_code == 401
    token = client.post('/api/v1/auth/login', json={'subject': 'catalog-http', 'displayName': 'catalog-http'}).json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    response = client.get(base, headers=headers, params={'kind': 'pose', 'offset': 10, 'limit': 20})
    assert response.status_code == 200, response.text
    assert response.json()['total'] > 1000
    item = next(x for x in response.json()['items'] if x['thumbnailUrl'])
    url = '/api/v1' + item['thumbnailUrl']
    assert client.get(url).status_code == 401
    image = client.get(url, headers=headers)
    assert image.status_code == 200
    assert image.headers['content-type'] == 'image/webp'
    # 缩略图按 token 内容寻址，需带长效私有缓存并支持协商缓存。
    assert image.headers['cache-control'] == 'private, max-age=2678400, immutable'
    assert image.headers['etag'] == '"' + item['thumbnailUrl'].rsplit('/', 1)[-1] + '"'
    cached = client.get(url, headers={**headers, 'If-None-Match': image.headers['etag']})
    assert cached.status_code == 304
    assert not cached.content
    assert client.get(base + '/thumbnail/' + '0' * 64, headers=headers).status_code == 404
    assert client.get(base, headers=headers, params={'kind': 'pose', 'limit': 101}).status_code == 422


def test_planning_candidates_are_bounded_and_include_prompt():
    target = next(x for x in catalog.all_catalog("pose") if x["source"] == "reference")
    rows = catalog.planning_candidates("pose", [target["name"]], 32)
    assert 0 < len(rows) <= 32
    assert target["id"] in {x["id"] for x in rows}
    assert all(x["prompt"] for x in rows)
    assert len(catalog.planning_candidates("pose", [], 7)) == 7

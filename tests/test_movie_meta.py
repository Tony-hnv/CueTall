from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from cinebridge.app import create_app
from cinebridge.movie_meta import (
    MovieMetadataService,
    _imdb_suggestions,
    normalize_title,
    parse_douban_detail,
    pick_douban_candidate,
    pick_imdb_candidate,
)


DOUBAN_DETAIL = {
    "id": "35575567",
    "title": "沙丘2",
    "original_title": "Dune: Part Two",
    "aka": ["沙丘：第二部(台)", "Dune 2"],
    "year": "2024",
    "intro": "保罗·厄崔迪加入弗雷曼人后展开传奇旅程。",
    "genres": ["剧情", "动作", "科幻"],
    "rating": {"value": 8.1, "count": 578582, "max": 10},
}


DOUBAN_SEARCH = {
    "subjects": {
        "items": [
            {
                "target_type": "book",
                "target": {"id": "4254757", "title": "沙丘2", "year": "2024"},
            },
            {
                "target_type": "movie",
                "target": {
                    "id": "35575567",
                    "title": "沙丘2",
                    "year": "2024",
                    "card_subtitle": "美国 加拿大 / 剧情 动作 科幻 冒险 / 导演 / 演员",
                    "rating": {"value": 8.1, "count": 578582},
                },
            },
        ]
    }
}


IMDB_SUGGEST = {
    "d": [
        {"id": "tt99999999", "l": "Dune", "y": 2021, "qid": "movie"},
        {"id": "tt15239678", "l": "Dune: Part Two", "y": 2024, "qid": "movie"},
    ]
}


def test_normalize_and_douban_detail_parse_do_not_invent_scores():
    assert normalize_title("沙丘 2") == normalize_title("沙丘2") == "沙丘2"
    assert normalize_title("Dune: Part Two") == normalize_title("dune part two")

    parsed = parse_douban_detail(DOUBAN_DETAIL)
    assert parsed["overview"].startswith("保罗·厄崔迪")
    assert parsed["genres"] == ["剧情", "动作", "科幻"]
    assert parsed["douban_rating"] == 8.1
    assert parsed["douban_votes"] == 578582

    unrated = parse_douban_detail(
        {"id": "35575567", "title": "沙丘2", "intro": "暂无简介", "rating": {"value": 0, "count": 0}}
    )
    assert unrated["overview"] == ""
    assert unrated["douban_rating"] is None
    assert unrated["douban_votes"] is None
    assert parse_douban_detail(None) is None


def test_douban_and_imdb_candidate_matching_requires_title_and_year_consistency():
    candidates = DOUBAN_SEARCH["subjects"]["items"]
    targets = [item["target"] | {"target_type": item["target_type"]} for item in candidates]
    picked = pick_douban_candidate(targets, "沙丘 2", 2024)
    assert picked["id"] == "35575567"
    assert pick_douban_candidate(targets, "沙丘 2", 1999) is None

    imdb_items = _imdb_suggestions(IMDB_SUGGEST)
    picked_imdb = pick_imdb_candidate(imdb_items, "Dune: Part Two", 2024)
    assert picked_imdb["imdb_id"] == "tt15239678"
    assert pick_imdb_candidate(imdb_items, "Dune: Part Two", 1999) is None
    assert pick_imdb_candidate(imdb_items, "Unrelated Film", 2024) is None


def test_metadata_service_enriches_and_caches(tmp_path, monkeypatch):
    svc = MovieMetadataService(cache_dir=tmp_path)
    calls = []

    def fake_fetch(url, params=None, headers=None):
        calls.append(url)
        if "rexxar/api/v2/search" in url:
            assert params["q"] == "沙丘 2"
            return DOUBAN_SEARCH
        if "/rexxar/api/v2/movie/35575567" in url:
            return DOUBAN_DETAIL
        if "suggestion/x/" in url:
            return IMDB_SUGGEST
        return None

    monkeypatch.setattr(svc, "_fetch_json", fake_fetch)
    monkeypatch.setattr(svc, "_lookup_imdb_rating", lambda imdb_id: (8.4, 843284))

    meta = svc.lookup("沙丘 2", year=2024)
    assert meta["overview"].startswith("保罗·厄崔迪")
    assert meta["genres"] == ["剧情", "动作", "科幻"]
    assert meta["douban_rating"] == 8.1
    assert meta["imdb_rating"] == 8.4
    assert meta["imdb_id"] == "tt15239678"
    assert meta["imdb_url"] == "https://www.imdb.com/title/tt15239678/"
    assert "book" not in str(meta)

    calls_before = len(calls)
    again = svc.lookup("沙丘 2", year=2024)
    assert again == meta
    assert len(calls) == calls_before


def test_metadata_service_degrades_without_faking_when_sources_missing(tmp_path, monkeypatch):
    svc = MovieMetadataService(cache_dir=tmp_path)

    def fallback_fetch(url, params=None, headers=None):
        if "rexxar/api/v2/search" in url:
            return {
                "subjects": {
                    "items": [
                        {
                            "target_type": "movie",
                            "target": {
                                "id": "35593344",
                                "title": "奥本海默",
                                "year": "2023",
                                "card_subtitle": "美国 英国 / 剧情 传记 历史 / 诺兰 / 演员",
                                "rating": {"value": 8.8, "count": 857848},
                            },
                        }
                    ]
                }
            }
        return None

    monkeypatch.setattr(svc, "_fetch_json", fallback_fetch)
    meta = svc.lookup("奥本海默", year=2023)
    assert meta["douban_rating"] == 8.8
    assert meta["genres"] == ["剧情", "传记", "历史"]
    assert meta["overview"] == ""
    assert meta["imdb_id"] == ""
    assert meta["imdb_rating"] is None

    offline = MovieMetadataService(cache_dir=tmp_path / "offline")
    monkeypatch.setattr(offline, "_fetch_json", lambda *a, **k: None)
    empty = offline.lookup("完全未知的影片", year=2024)
    assert empty["overview"] == ""
    assert empty["genres"] == []
    assert empty["douban_rating"] is None
    assert empty["imdb_rating"] is None


def test_movie_meta_api_returns_fields_and_validates_parameters(tmp_path):
    app = create_app(tmp_path, worker=False)
    seen = {}

    def fake_lookup(title="", year=None, douban_id=""):
        seen.update(title=title, year=year, douban_id=douban_id)
        return {
            "title": title,
            "year": year,
            "overview": "剧情简介",
            "genres": ["剧情", "科幻"],
            "douban_rating": 8.1,
            "douban_votes": 578582,
            "imdb_rating": 8.4,
            "imdb_votes": 843284,
            "douban_id": douban_id,
            "imdb_id": "tt15239678",
            "douban_url": "https://movie.douban.com/subject/35575567/",
            "imdb_url": "https://www.imdb.com/title/tt15239678/",
        }

    app.state.movie_meta.lookup = fake_lookup
    client = TestClient(app)
    resp = client.get("/api/movie-meta", params={"title": "沙丘 2", "year": 2024, "douban_id": "35575567"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["overview"] == "剧情简介"
    assert body["genres"] == ["剧情", "科幻"]
    assert body["douban_rating"] == 8.1
    assert body["imdb_rating"] == 8.4
    assert seen == {"title": "沙丘 2", "year": 2024, "douban_id": "35575567"}

    assert client.get("/api/movie-meta").status_code == 400
    assert client.get("/api/movie-meta", params={"title": "x" * 101}).status_code == 400
    assert client.get("/api/movie-meta", params={"title": "x", "year": 1800}).status_code == 400
    assert client.get("/api/movie-meta", params={"title": "x", "douban_id": "../bad"}).status_code == 400


def test_frontend_renders_metadata_panel_without_hardcoded_scores():
    root = Path(__file__).resolve().parents[1] / "cinebridge" / "static"
    js = (root / "app.js").read_text(encoding="utf-8")
    css = (root / "style.css").read_text(encoding="utf-8")

    for token in (
        'id="stage-meta"',
        "/api/movie-meta",
        "stage-meta-score douban",
        "stage-meta-score imdb",
        "stage-meta-plot",
        "stage-meta-genre",
        "movieMetaKey",
        "syncStageMeta",
        "douban_rating",
        "imdb_rating",
        "暂无剧情、类型与评分信息",
        "影片资料暂时不可用",
    ):
        assert token in js, token
    for selector in (
        ".stage-meta {",
        ".stage-meta-top {",
        ".stage-meta-score.douban {",
        ".stage-meta-score.imdb {",
        ".stage-meta-plot {",
        ".stage-meta-genre {",
    ):
        assert selector in css, selector

    # 前端仅展示接口返回的评分，不内置任何伪造的豆瓣/IMDb 分数。
    assert "douban_rating: 8" not in js
    assert "imdb_rating: 8" not in js


def test_frontend_brand_uses_cuetall_name():
    root = Path(__file__).resolve().parents[1] / "cinebridge" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    assert '<title>CueTall · ' in html
    assert '<meta name="application-name" content="CueTall" />' in html
    assert 'aria-label="CueTall 首页"' in html
    assert '<span class="brand-name">CueTall</span>' in html


def test_healthz_and_mac_packaging_identify_cuetall(tmp_path):
    app = create_app(tmp_path, worker=False, use_default_source=False)
    health = TestClient(app).get("/healthz").json()
    assert health["app"] == "Cue"
    assert health["product"] == "CueTall"

    root = Path(__file__).resolve().parents[1]
    script = (root / "packaging" / "macos" / "build_mac.sh").read_text(encoding="utf-8")
    swift = (root / "packaging" / "macos" / "CueTallApp.swift").read_text(encoding="utf-8")
    assert 'APP_NAME="CueTall"' in script
    assert "<string>${APP_NAME}</string>" in script
    assert "<string>com.cuetall.app</string>" in script
    assert 'btn.toolTip = "CueTall"' in swift
    assert '"\\\"CueTall\\\""' in swift

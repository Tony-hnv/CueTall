"""Experimental Baidu Netdisk drive: cookie validation, adapter protocol, API, mode fallback, UI guards."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from cinebridge import app as app_mod
from cinebridge.app import create_app
from cinebridge.baidu import BaiduAuthError, BaiduBusyError, BaiduPan, BaiduVcodeError
from cinebridge.core import Store, normalize_baidu_cookie
from cinebridge.engine import Engine

SAMPLE_MAGNET = "magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567&dn=Dune.2024.2160p"
VALID_COOKIE = "BDUSS=fake-bduss-value; STOKEN=fake-stoken-value; PANWEB=1"


def test_normalize_baidu_cookie_requires_bduss_and_stoken():
    with pytest.raises(ValueError):
        normalize_baidu_cookie("")
    with pytest.raises(ValueError):
        normalize_baidu_cookie("PANWEB=1; STOKEN=only-stoken")
    with pytest.raises(ValueError):
        normalize_baidu_cookie("BDUSS=only-bduss")
    with pytest.raises(ValueError):
        normalize_baidu_cookie("BDUSS=abc\x00; STOKEN=xyz")
    with pytest.raises(ValueError):
        normalize_baidu_cookie("BDUSS=abc;\n STOKEN=xyz")
    with pytest.raises(ValueError):
        normalize_baidu_cookie("BDUSS=; STOKEN=xyz")

    assert normalize_baidu_cookie(" BDUSS = abc ; STOKEN=xyz ; foo=bar ") == "BDUSS=abc; STOKEN=xyz; foo=bar"


def test_normalize_baidu_cookie_error_names_missing_field_without_vague_wording():
    with pytest.raises(ValueError) as missing_bduss:
        normalize_baidu_cookie("STOKEN=only-stoken")
    assert "BDUSS" in str(missing_bduss.value)
    assert "至少包含" not in str(missing_bduss.value)

    with pytest.raises(ValueError) as missing_stoken:
        normalize_baidu_cookie("BDUSS=only-bduss")
    assert "STOKEN" in str(missing_stoken.value)
    assert "至少包含" not in str(missing_stoken.value)

    with pytest.raises(ValueError) as empty:
        normalize_baidu_cookie("")
    assert "BDUSS" in str(empty.value) and "STOKEN" in str(empty.value)
    assert "至少包含" not in str(empty.value)


def test_baidu_adapter_cookie_protocol_with_mock_transport():
    state = {"added": False, "add_data": None}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params
        if path == "/api/gettemplatevariable":
            return httpx.Response(200, json={"errno": 0, "result": {"bdstoken": "a" * 32}})
        if path == "/rest/2.0/pcs/quota":
            return httpx.Response(200, json={"quota": 10_000, "used": 4_000})
        if path == "/api/list":
            if params.get("dir") == "/":
                return httpx.Response(
                    200,
                    json={"errno": 0, "list": [{"fs_id": 1, "server_filename": "Cue影音", "path": "/Cue影音", "isdir": 1, "size": 0}]},
                )
            return httpx.Response(
                200,
                json={
                    "errno": 0,
                    "list": [
                        {"fs_id": 2, "server_filename": "Dune.mkv", "path": "/Cue影音/Dune.mkv", "isdir": 0, "size": 100},
                        {"fs_id": 3, "server_filename": "readme.txt", "path": "/Cue影音/readme.txt", "isdir": 0, "size": 20},
                    ],
                },
            )
        if path == "/rest/2.0/pcs/file" and params.get("method") == "mkdir":
            return httpx.Response(200, json={"errno": 0})
        if path == "/rest/2.0/services/cloud_dl":
            method = params.get("method")
            if not method and request.method == "POST":
                form = httpx.QueryParams(request.content.decode("utf-8"))
                method = form.get("method")
                if method == "add_task":
                    state["add_data"] = dict(form)
                    state["added"] = True
                    return httpx.Response(200, json={"errno": 0, "task_id": 99})
            if method == "query_magnetinfo":
                return httpx.Response(
                    200,
                    json={"errno": 0, "magnet_info": [{"isdir": 0, "path": "Dune.mkv"}, {"isdir": 0, "path": "readme.txt"}]},
                )
            if method == "add_task":
                state["add_data"] = params.get("method")
                return httpx.Response(200, json={"errno": 0, "task_id": 99})
            if method == "list_task":
                if state["added"]:
                    return httpx.Response(
                        200,
                        json={"errno": 0, "task_info": [{"task_id": 99, "status": 0, "source_url": SAMPLE_MAGNET, "size": 100, "finished_size": 100}]},
                    )
                return httpx.Response(
                    200,
                    json={"errno": 0, "task_info": [{"task_id": 1, "status": 7, "source_url": SAMPLE_MAGNET, "size": 100, "finished_size": 0}]},
                )
        return httpx.Response(404, json={"errno": 404})

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, headers={"Cookie": VALID_COOKIE})
    adapter = BaiduPan({"cookie": VALID_COOKIE, "account": "小号"}, http=client)
    try:
        info = adapter.user_info()
        assert info["ok"] is True
        assert info["account"] == "小号"
        assert info["space_remain"] == "5.9 KB"
        assert adapter.prepare("/Cue影音") == "/Cue影音"
        assert [x["name"] for x in adapter.ls_dirs("/")] == ["Cue影音"]
        adapter.submit(SAMPLE_MAGNET, "/Cue影音")
        assert state["added"] is True
        assert state["add_data"]["selected_idx"] == "1"
        assert state["add_data"]["save_path"] == "/Cue影音"
        assert adapter.status(SAMPLE_MAGNET, "/Cue影音")["status"] == "finished"
        assert adapter.media_files("/Cue影音") == ["/Cue影音/Dune.mkv"]
    finally:
        client.close()


def test_baidu_adapter_detects_auth_failure():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"errno": -6, "show_msg": "not logged in"})
    )
    client = httpx.Client(transport=transport, headers={"Cookie": VALID_COOKIE})
    adapter = BaiduPan({"cookie": VALID_COOKIE}, http=client)
    try:
        with pytest.raises(BaiduAuthError):
            adapter.quota()
    finally:
        client.close()


def test_baidu_add_task_limit_is_reported_as_busy_when_session_is_still_valid():
    calls = {"add": 0, "list": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params
        if path == "/api/gettemplatevariable":
            return httpx.Response(200, json={"errno": 0, "result": {"bdstoken": "a" * 32}})
        if path == "/api/list":
            return httpx.Response(200, json={"errno": 0, "list": []})
        if path == "/rest/2.0/pcs/file":
            return httpx.Response(200, json={"errno": 0})
        if path == "/rest/2.0/services/cloud_dl":
            form = httpx.QueryParams(request.content.decode()) if request.method == "POST" else params
            method = params.get("method") or form.get("method")
            if method == "list_task":
                calls["list"] += 1
                return httpx.Response(
                    200,
                    json={
                        "errno": 0,
                        "task_info": [
                            {
                                "task_id": 7,
                                "status": 1,
                                "source_url": "magnet:?xt=urn:btih:" + "b" * 40,
                                "size": 100,
                                "finished_size": 10,
                            }
                        ],
                    },
                )
            if method == "query_magnetinfo":
                return httpx.Response(
                    200, json={"errno": 0, "magnet_info": [{"isdir": 0, "path": "Dune.mkv"}]}
                )
            if method == "add_task":
                calls["add"] += 1
                return httpx.Response(200, json={"errno": -6, "show_msg": "not logged in"})
        return httpx.Response(404, json={"errno": 404})

    client = httpx.Client(
        transport=httpx.MockTransport(handler), headers={"Cookie": VALID_COOKIE}
    )
    adapter = BaiduPan({"cookie": VALID_COOKIE}, http=client)
    try:
        with pytest.raises(BaiduBusyError) as excinfo:
            adapter.submit(SAMPLE_MAGNET, "/Cue影音")
        assert "并发任务已满" in str(excinfo.value)
        assert "无需重新填写 BDUSS / STOKEN" in str(excinfo.value)
        assert calls["add"] == 1
        assert calls["list"] >= 2
    finally:
        client.close()


def test_baidu_add_task_vcode_challenge_can_be_resumed_with_input():
    posted = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params
        if path == "/api/gettemplatevariable":
            return httpx.Response(200, json={"errno": 0, "result": {"bdstoken": "a" * 32}})
        if path == "/api/list":
            return httpx.Response(200, json={"errno": 0, "list": []})
        if path == "/rest/2.0/pcs/file":
            return httpx.Response(200, json={"errno": 0})
        if path == "/rest/2.0/services/cloud_dl":
            form = httpx.QueryParams(request.content.decode()) if request.method == "POST" else params
            method = params.get("method") or form.get("method")
            if method == "list_task":
                return httpx.Response(200, json={"errno": 0, "task_info": []})
            if method == "query_magnetinfo":
                return httpx.Response(
                    200, json={"errno": 0, "magnet_info": [{"isdir": 0, "path": "Dune.mkv"}]}
                )
            if method == "add_task":
                posted.append(dict(form))
                if form.get("input") == "1234" and form.get("vcode") == "FIRST_VCODE_TOKEN":
                    return httpx.Response(200, json={"errno": 0})
                token = "SECOND_VCODE_TOKEN" if form.get("input") else "FIRST_VCODE_TOKEN"
                return httpx.Response(
                    403,
                    json={
                        "error_code": -19,
                        "error_msg": "vcode is needed",
                        "show_msg": "需要验证码",
                        "vcode": token,
                        "img": f"https://pan.baidu.com/genimage?{token}",
                    },
                )
        if path == "/genimage":
            return httpx.Response(200, content=b"PNGDATA", headers={"content-type": "image/png"})
        return httpx.Response(404, json={"errno": 404})

    client = httpx.Client(transport=httpx.MockTransport(handler), headers={"Cookie": VALID_COOKIE})
    adapter = BaiduPan({"cookie": VALID_COOKIE}, http=client)
    try:
        with pytest.raises(BaiduVcodeError) as excinfo:
            adapter.submit(SAMPLE_MAGNET, "/Cue影音")
        challenge = excinfo.value
        assert challenge.vcode == "FIRST_VCODE_TOKEN"
        assert challenge.img_url.endswith("FIRST_VCODE_TOKEN")
        assert challenge.save_path == "/Cue影音"
        assert challenge.selected == "1"

        # Wrong input returns a fresh challenge carried by the same exception type.
        with pytest.raises(BaiduVcodeError) as wrong:
            adapter.submit_with_vcode(
                SAMPLE_MAGNET,
                "/Cue影音",
                {"vcode": challenge.vcode, "save_path": challenge.save_path, "selected": challenge.selected},
                "9999",
            )
        assert wrong.value.vcode == "SECOND_VCODE_TOKEN"

        adapter.submit_with_vcode(
            SAMPLE_MAGNET,
            "/Cue影音",
            {"vcode": challenge.vcode, "save_path": challenge.save_path, "selected": challenge.selected},
            "1234",
        )
        assert posted[-1]["vcode"] == "FIRST_VCODE_TOKEN"
        assert posted[-1]["input"] == "1234"

        assert adapter.fetch_vcode_image("https://pan.baidu.com/genimage?FIRST_VCODE_TOKEN") == (
            b"PNGDATA",
            "image/png",
        )
        with pytest.raises(ValueError):
            adapter.fetch_vcode_image("https://evil.example/genimage?x=1")
    finally:
        client.close()


class DummyBaidu:
    def __init__(self, cfg):
        self.cfg = cfg

    def user_info(self):
        return {"ok": True, "account": "测试小号", "space_remain": "9.9 GB"}

    def ls_dirs(self, path="/"):
        return [{"name": "Cue影音", "path": "/Cue影音", "is_dir": True, "size": 0}]

    def prepare(self, root):
        return root

    def close(self):
        pass


def test_engine_requeues_baidu_task_when_concurrent_limit_is_reached(tmp_path):
    app = create_app(tmp_path, worker=False)
    store = app.state.store
    store.save_connection(
        {
            "id": "baidu-direct",
            "name": "百度网盘（实验性）",
            "kind": "baidu",
            "config": {"cookie": VALID_COOKIE, "root": "/Cue影音"},
            "enabled": True,
        }
    )
    store.enqueue("沙丘2", SAMPLE_MAGNET, "baidu-direct", "/Cue影音")

    class BusyBaidu(DummyBaidu):
        def submit(self, magnet, folder):
            raise BaiduBusyError("百度网盘离线下载并发任务已满（当前 1 个任务正在下载）；空闲后会自动提交")

    app.state.engine.downloader_factory = lambda connection: BusyBaidu(connection["config"])
    app.state.engine.tick()

    task = store.tasks()[0]
    assert task["status"] == "queued"
    assert "并发任务已满" in task["message"]
    assert "登录态已失效" not in task["message"]


def test_engine_vcode_challenge_flow_updates_task_and_accepts_code(tmp_path):
    state = {"image_calls": [], "submitted": False, "last_challenge": None}

    class VcodeBaidu(DummyBaidu):
        def submit(self, magnet, folder):
            raise BaiduVcodeError(
                "TOKEN1", "https://pan.baidu.com/genimage?TOKEN1", save_path="/Cue影音", selected="1"
            )

        def fetch_vcode_image(self, url):
            state["image_calls"].append(url)
            return b"PNGDATA", "image/png"

        def submit_with_vcode(self, magnet, folder, challenge, code):
            state["last_challenge"] = dict(challenge)
            if code == "1234":
                state["submitted"] = True
                return
            raise BaiduVcodeError(
                "TOKEN2", "https://pan.baidu.com/genimage?TOKEN2", save_path="/Cue影音", selected="1"
            )

    app = create_app(tmp_path, worker=False)
    store = app.state.store
    client = TestClient(app)
    store.save_connection(
        {
            "id": "baidu-direct",
            "name": "百度网盘（实验性）",
            "kind": "baidu",
            "config": {"cookie": VALID_COOKIE, "root": "/Cue影音"},
            "enabled": True,
        }
    )
    task = store.enqueue("沙丘2", SAMPLE_MAGNET, "baidu-direct", "/Cue影音")
    app.state.engine.downloader_factory = lambda connection: VcodeBaidu(connection["config"])

    app.state.engine.tick()
    needs = store.task(task["id"])
    assert needs["status"] == "needs_vcode"
    assert "输入验证码" in needs["message"]

    img = client.get(f"/api/tasks/{task['id']}/vcode-image")
    assert img.status_code == 200
    assert img.content == b"PNGDATA"
    assert img.headers["content-type"] == "image/png"
    assert state["image_calls"] == ["https://pan.baidu.com/genimage?TOKEN1"]

    wrong = client.post(f"/api/tasks/{task['id']}/vcode", json={"code": "0000"})
    assert wrong.status_code == 200
    assert wrong.json()["ok"] is False
    assert wrong.json()["task"]["status"] == "needs_vcode"
    assert "验证码不正确" in wrong.json()["task"]["message"]

    ok = client.post(f"/api/tasks/{task['id']}/vcode", json={"code": "1234"})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True
    final = store.task(task["id"])
    assert final["status"] == "submitted"
    assert "验证码已通过" in final["message"]
    assert state["submitted"] is True
    assert state["last_challenge"]["vcode"] == "TOKEN2"


def test_search_waiting_is_bounded_so_large_watchlist_cannot_starve_queue(tmp_path):
    store = Store(tmp_path)
    store.save_connection(
        {
            "name": "百度网盘（实验性）",
            "kind": "baidu",
            "config": {"cookie": VALID_COOKIE, "root": "/Cue影音"},
            "enabled": True,
        }
    )
    sub = store.save_subscription(
        {
            "name": "想看",
            "initialized": True,
            "enabled": True,
            "auto_download": True,
        }
    )
    engine = Engine(store)
    engine.ingest(
        sub["id"],
        [{"subject_id": str(i), "title": f"测试影片 {i}", "year": 2026} for i in range(10)],
    )
    calls = []
    engine.search = lambda query: (calls.append(query), {"items": [], "errors": []})[1]

    engine.search_waiting()

    assert len(calls) == engine.SEARCH_WAITING_MAX_PER_PASS
    remaining_due = [
        item for item in store.watchlist() if item["status"] == "waiting" and item["last_search"] == 0
    ]
    assert len(remaining_due) == 10 - engine.SEARCH_WAITING_MAX_PER_PASS


def test_baidu_api_redacts_cookie_and_keeps_legacy_115_folder_compatibility(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "BaiduPan", DummyBaidu)
    client = TestClient(create_app(tmp_path, worker=False))

    r = client.post(
        "/api/baidu/connection",
        json={"cookie": VALID_COOKIE, "account": "测试小号", "root": "/Cue影音", "create": True},
    )
    assert r.status_code == 200
    conn = r.json()["connection"]
    assert conn["kind"] == "baidu"
    assert conn["has_cookie"] is True
    assert "cookie" not in conn["config"]
    assert "fake-bduss-value" not in json.dumps(r.json())

    state_res = client.get("/api/cue/state")
    st = state_res.json()
    assert st["has_baidu"] is True
    assert st["mode"] == "baidu"
    assert st["setup_done"] is True
    assert "fake-bduss-value" not in state_res.text
    assert "fake-stoken-value" not in state_res.text

    assert "fake-bduss-value" not in client.get("/api/diagnostics").text

    test_res = client.post("/api/baidu/test", json={"cookie": "", "root": "", "account": ""})
    assert test_res.status_code == 200
    assert "测试小号" in test_res.json()["message"]
    assert "实验性" in test_res.json()["message"]

    folders = client.get("/api/baidu/folders?path=/").json()
    assert folders["folders"][0]["path"] == "/Cue影音"

    saved = client.post("/api/baidu/folder", json={"root": "/电影", "create": True})
    assert saved.status_code == 200
    assert saved.json()["config"]["root"] == "/电影"

    # Old 115 routes remain generic when only Baidu is bound.
    legacy = client.get("/api/115/folders?path=/").json()
    assert legacy["folders"][0]["path"] == "/Cue影音"
    legacy_save = client.post("/api/115/folder", json={"root": "/Cue影音", "create": True})
    assert legacy_save.status_code == 200
    assert legacy_save.json()["kind"] == "baidu"


def test_baidu_api_accepts_separate_bduss_and_stoken_fields_and_preserves_unspecified_field(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "BaiduPan", DummyBaidu)
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)

    res = client.post(
        "/api/baidu/connection",
        json={
            "bduss": "fake-bduss-value",
            "stoken": "fake-stoken-value",
            "account": "分字段小号",
            "root": "/Cue影音",
            "create": True,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["connection"]["has_cookie"] is True
    assert "cookie" not in body["connection"]["config"]
    assert "fake-bduss-value" not in json.dumps(body)
    assert "fake-stoken-value" not in json.dumps(body)

    saved = app.state.store.connection("baidu-direct", private=True)
    assert saved["config"]["cookie"] == "BDUSS=fake-bduss-value; STOKEN=fake-stoken-value"

    state_res = client.get("/api/cue/state")
    assert state_res.status_code == 200
    assert "fake-bduss-value" not in state_res.text
    assert "fake-stoken-value" not in state_res.text
    assert "fake-bduss-value" not in client.get("/api/diagnostics").text

    # Leaving one field empty updates the other while keeping the saved value.
    updated = client.post(
        "/api/baidu/connection",
        json={"bduss": "new-bduss-value", "stoken": "", "account": "分字段小号", "root": "/Cue影音"},
    )
    assert updated.status_code == 200
    saved = app.state.store.connection("baidu-direct", private=True)
    assert saved["config"]["cookie"] == "BDUSS=new-bduss-value; STOKEN=fake-stoken-value"
    assert "new-bduss-value" not in updated.text

    # Individual fields reject pasted cookie fragments instead of silently accepting malformed input.
    bad = client.post(
        "/api/baidu/connection",
        json={"bduss": "BDUSS=x; STOKEN=y", "stoken": "z", "root": "/Cue影音"},
    )
    assert bad.status_code == 400
    assert "BDUSS" in bad.text
    assert "至少包含" not in bad.text


def test_baidu_mode_switch_and_unbind_fallbacks(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "BaiduPan", DummyBaidu)
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)

    # Bind 115 first (store-level fixture; no network calls).
    app.state.store.save_connection(
        {"id": "p115-test", "name": "115", "kind": "p115", "config": {"cookie": "UID=1_A1_1; CID=x", "account": "115用户", "uid": "1"}, "enabled": True}
    )
    assert client.post("/api/cue/mode", json={"mode": "115", "setup_done": True}).json()["mode"] == "115"

    # Adding Baidu does not hijack the active 115 route.
    client.post("/api/baidu/connection", json={"cookie": VALID_COOKIE, "account": "百度小号", "root": "/Cue影音"})
    st = client.get("/api/cue/state").json()
    assert st["mode"] == "115"
    assert st["has_115"] is True and st["has_baidu"] is True

    assert client.post("/api/cue/mode", json={"mode": "baidu", "setup_done": True}).json()["mode"] == "baidu"
    assert client.post("/api/cue/mode", json={"mode": "magnet", "setup_done": True}).json()["mode"] == "magnet"
    assert client.post("/api/cue/mode", json={"mode": "baidu", "setup_done": True}).json()["mode"] == "baidu"

    # Unbinding Baidu falls back to 115 rather than magnet when 115 is still bound.
    after_baidu = client.delete("/api/baidu/connection").json()
    assert after_baidu["has_baidu"] is False
    assert after_baidu["mode"] == "115"

    # Unbinding 115 with only Baidu left falls back to Baidu.
    client.post("/api/baidu/connection", json={"cookie": VALID_COOKIE, "account": "百度小号", "root": "/Cue影音"})
    client.post("/api/cue/mode", json={"mode": "115", "setup_done": True})
    after_115 = client.delete("/api/cue/115").json()
    assert after_115["has_115"] is False
    assert after_115["mode"] == "baidu"

    # Final unbind returns to magnet.
    final = client.delete("/api/baidu/connection").json()
    assert final["mode"] == "magnet"
    assert final["has_baidu"] is False


def test_shortcut_queues_baidu_and_keeps_115_action_compatible(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "BaiduPan", DummyBaidu)
    app = create_app(tmp_path, worker=False)
    client = TestClient(app)
    imported = client.post("/api/import", json={"title": "沙丘2", "magnet": SAMPLE_MAGNET})
    assert imported.status_code == 200
    resource_id = imported.json()["id"]

    client.post("/api/baidu/connection", json={"cookie": VALID_COOKIE, "account": "百度小号", "root": "/Cue影音"})
    res = client.post("/api/cue/shortcut", json={"query": "沙丘2", "text": "", "auto_enqueue": True})
    assert res.status_code == 200
    payload = res.json()
    assert payload["action"] == "queued_baidu"
    assert "实验性" in payload["message"]
    assert payload["magnet"].startswith("magnet:?xt=urn:btih:")

    # Updating the imported source title to another candidate and switching to 115 mode preserves queued_115.
    imported2 = client.post("/api/import", json={"title": "沙丘", "magnet": SAMPLE_MAGNET})
    assert imported2.status_code == 200
    app.state.store.save_connection(
        {"id": "p115-test", "name": "115", "kind": "p115", "config": {"cookie": "UID=1_A1_1; CID=x", "account": "115用户", "uid": "1"}, "enabled": True}
    )
    client.post("/api/cue/mode", json={"mode": "115", "setup_done": True})
    res2 = client.post("/api/cue/shortcut", json={"query": "沙丘", "text": "", "auto_enqueue": True})
    assert res2.status_code == 200
    assert res2.json()["action"] == "queued_115"


def test_frontend_exposes_experimental_baidu_warning_and_password_input():
    root = Path(__file__).resolve().parents[1] / "cinebridge" / "static"
    js = (root / "app.js").read_text(encoding="utf-8")
    css = (root / "style.css").read_text(encoding="utf-8")
    assert "百度网盘（实验性）" in js
    assert "非官方网页接口" in js
    assert "账号风控" in js
    assert "可能随时失效" in js or "可能失效" in js
    assert 'id="baidu-bduss-input"' in js and 'id="baidu-stoken-input"' in js
    assert js.count('type="password"') >= 2
    assert "至少包含" not in js
    assert "分别填写 BDUSS、STOKEN" in js
    assert "BDUSS、STOKEN 仅在本地加密保存" in js
    assert 'body: { bduss, stoken, root, account, create: true }' in js
    assert 't.message || t.folder || "等待提交"' in js
    assert 't.status === "needs_vcode"' in js
    assert "task-vcode-submit" in js and "task-vcode-refresh" in js
    assert "/vcode-image?t=" in js and "/vcode`" in js
    assert ".vcode-box" in css and ".vcode-image" in css
    assert "/api/baidu/connection" in js
    assert "/api/baidu/test" in js
    assert "/api/baidu/folders" in js
    assert "/api/baidu/folder" in js
    assert "has_baidu: Boolean(d.has_baidu)" in js
    # Cookie must never be written into diagnostics or persisted drafts.
    drafts = js.split("function snapshotSettingsFormDrafts()")[1].split("function restoreSettingsFormDrafts")[0]
    assert "snapshotSettingsFormDrafts" in js and "baidu-bduss-input" not in drafts and "baidu-stoken-input" not in drafts
    assert ".experimental-warning" in css

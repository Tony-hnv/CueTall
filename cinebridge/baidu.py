"""Experimental Baidu Netdisk adapter using browser cookies and unofficial web endpoints.

The official Baidu Open Platform does not expose magnet/offline download APIs. This module
uses the same public web endpoints as community clients (pan.baidu.com cloud_dl and PCS).
The endpoints are unofficial and may change or trigger account risk controls at any time.
"""

from __future__ import annotations

import posixpath
import re
import time
from urllib.parse import urlsplit

import httpx

from .connectors import _TLS_CTX, _classify_resolved_ip, _discover_system_http_proxy
from .core import normalize_baidu_cookie, normalize_cloud_path, normalize_magnet


class BaiduAuthError(ValueError):
    """Raised when the Baidu cookie is missing, expired, or redirected to login."""

    def __init__(self, message: str = "", *, code: int | None = None, detail: str = ""):
        super().__init__(message)
        self.code = code
        self.detail = detail


class BaiduBusyError(ValueError):
    """Raised when the account has reached its concurrent offline-task limit."""


class BaiduVcodeError(ValueError):
    """Raised when Baidu requires an interactive vcode challenge for add_task."""

    def __init__(self, vcode: str, img_url: str, *, save_path: str = "", selected: str = ""):
        super().__init__("百度网盘要求输入验证码")
        self.vcode = vcode
        self.img_url = img_url
        self.save_path = save_path
        self.selected = selected


MEDIA_EXTS = {
    ".mkv",
    ".mp4",
    ".avi",
    ".mov",
    ".m4v",
    ".ts",
    ".m2ts",
    ".iso",
    ".wmv",
    ".flv",
    ".webm",
    ".rmvb",
}

PAN_BASE = "https://pan.baidu.com"
PCS_BASE = "https://pcs.baidu.com"
CLOUD_DL_URL = PAN_BASE + "/rest/2.0/services/cloud_dl"
FILE_LIST_URL = PAN_BASE + "/api/list"
BDSTOKEN_URL = PAN_BASE + "/api/gettemplatevariable"
PCS_FILE_URL = PCS_BASE + "/rest/2.0/pcs/file"
PCS_QUOTA_URL = PCS_BASE + "/rest/2.0/pcs/quota"

_AUTH_ERRNOS = {-6, 101, 110, 111, 31045}
_NOT_FOUND_ERRNOS = {-9, 31066}
_EXISTS_ERRNOS = {-30, 12}

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _http_client(cookie: str) -> httpx.Client:
    headers = {
        "User-Agent": BROWSER_UA,
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://pan.baidu.com/disk/home",
        "Cookie": cookie,
    }
    proxy_url = ""
    if _classify_resolved_ip("pan.baidu.com") == "fake_ip":
        proxy_url = _discover_system_http_proxy(allow_port_probe=True)
    return httpx.Client(
        verify=_TLS_CTX,
        timeout=httpx.Timeout(15.0, connect=6.0),
        follow_redirects=True,
        trust_env=False,
        proxy=proxy_url or None,
        headers=headers,
    )


def _fmt_size(num: int) -> str:
    value = float(max(0, num))
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if value < 1024 or unit == "PB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PB"


class BaiduPan:
    """Cookie-based Baidu Netdisk adapter matching the downloader protocol."""

    def __init__(self, config: dict, http: httpx.Client | None = None):
        self.config = dict(config or {})
        self.cookie = normalize_baidu_cookie(self.config.get("cookie") or "")
        self.account = str(self.config.get("account") or "").strip()
        self.http = http or _http_client(self.cookie)
        self._own_http = http is None
        self._bdstoken = ""
        self._bdstoken_ts = 0.0

    def close(self):
        if self._own_http:
            self.http.close()

    @staticmethod
    def _code(obj: dict) -> int:
        for key in ("errno", "error_code", "errNo"):
            value = obj.get(key)
            if value is not None and str(value).lstrip("-").isdigit():
                return int(value)
        return 0

    @staticmethod
    def _message(obj: dict) -> str:
        for key in ("show_msg", "errmsg", "error_msg", "msg", "error"):
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        info = obj.get("info")
        if isinstance(info, list) and info and isinstance(info[0], dict):
            return str(info[0].get("msg") or info[0].get("error") or "").strip()
        return ""

    def _json_or_auth(self, response: httpx.Response, action: str) -> dict:
        url = str(response.url).lower()
        if response.status_code in (401, 403) or "passport.baidu.com" in url or "wappass.baidu.com" in url:
            code = None
            detail = f"HTTP {response.status_code}"
            try:
                obj = response.json()
            except ValueError:
                obj = None
            if isinstance(obj, dict):
                code = self._code(obj) or None
                message = self._message(obj)
                if message:
                    detail += f"，{message}"
            low_detail = detail.lower()
            if code == -19 or "vcode" in low_detail or "验证码" in detail:
                raise BaiduAuthError(
                    "百度网盘本次操作要求验证码校验",
                    code=code,
                    detail=detail,
                )
            raise BaiduAuthError(
                "百度网盘登录态已失效，请重新填写 BDUSS 和 STOKEN",
                code=code,
                detail=detail,
            )
        try:
            obj = response.json()
        except ValueError:
            body = response.text[:2000].lower()
            if "<html" in body or "login" in body or "passport" in body:
                raise BaiduAuthError(
                    "百度网盘登录态已失效，请重新填写 BDUSS 和 STOKEN",
                    detail="返回了登录页面",
                ) from None
            raise ValueError(f"百度网盘{action}返回格式异常") from None
        if not isinstance(obj, dict):
            raise ValueError(f"百度网盘{action}返回格式异常")
        code = self._code(obj)
        message = self._message(obj)
        low_msg = message.lower()
        if code in _AUTH_ERRNOS or any(
            hint in low_msg for hint in ("not logged", "login", "cookie", "token expired", "登录")
        ):
            raise BaiduAuthError(
                "百度网盘登录态已失效，请重新填写 BDUSS 和 STOKEN",
                code=code or None,
                detail=message,
            )
        if code in _NOT_FOUND_ERRNOS:
            raise ValueError(f"百度网盘中找不到目录或文件：{message or '资源不存在'}")
        if code in _EXISTS_ERRNOS:
            raise ValueError(f"百度网盘{action}失败：{message or '目标已存在'}")
        if code:
            raise ValueError(f"百度网盘{action}失败：{message or f'错误码 {code}'}")
        return obj

    def bdstoken(self) -> str:
        now = time.time()
        if self._bdstoken and now - self._bdstoken_ts < 600:
            return self._bdstoken
        r = self.http.get(
            BDSTOKEN_URL,
            params={"clienttype": "0", "app_id": "250528", "fields": '["bdstoken"]'},
        )
        obj = self._json_or_auth(r, "获取 bdstoken")
        result = obj.get("result") or obj.get("data") or {}
        token = str(result.get("bdstoken") or obj.get("bdstoken") or "")
        if not token:
            # Some sessions only expose bdstoken in the desktop page HTML.
            home = self.http.get(PAN_BASE + "/disk/home")
            if home.status_code in (401, 403) or "passport.baidu.com" in str(home.url):
                raise BaiduAuthError("百度网盘登录态已失效，请重新填写 BDUSS 和 STOKEN")
            match = re.search(r"bdstoken['\":\s]+([0-9a-fA-F]{32})", home.text)
            if match:
                token = match.group(1)
        if not token:
            raise BaiduAuthError("无法读取百度网盘 bdstoken，请在设置中重新填写 BDUSS 和 STOKEN")
        self._bdstoken = token
        self._bdstoken_ts = now
        return token

    def quota(self) -> dict:
        r = self.http.get(PCS_QUOTA_URL, params={"app_id": "778750", "method": "info"})
        obj = self._json_or_auth(r, "读取账号配额")
        if "quota" not in obj or "used" not in obj:
            raise ValueError("百度网盘账号配额返回格式异常")
        quota = int(obj.get("quota") or 0)
        used = int(obj.get("used") or 0)
        return {"quota": quota, "used": used, "remain": max(0, quota - used)}

    def user_info(self) -> dict:
        quota = self.quota()
        self.bdstoken()
        return {
            "ok": True,
            "account": self.account or "百度网盘账号",
            "space_remain": _fmt_size(quota["remain"]),
            "quota": quota["quota"],
            "used": quota["used"],
        }

    def ls(self, path: str = "/") -> list[dict]:
        norm = normalize_cloud_path(path or "/", default="/")
        out: list[dict] = []
        seen: set[str] = set()
        for page in range(1, 21):
            r = self.http.get(
                FILE_LIST_URL,
                params={
                    "dir": norm,
                    "order": "name",
                    "desc": "0",
                    "clienttype": "0",
                    "num": "1000",
                    "page": str(page),
                },
            )
            obj = self._json_or_auth(r, "读取目录")
            batch = obj.get("list")
            if not isinstance(batch, list):
                batch = []
            if not batch:
                break
            fresh = 0
            for e in batch:
                if not isinstance(e, dict):
                    continue
                fs_id = str(e.get("fs_id") or "")
                if fs_id and fs_id in seen:
                    continue
                if fs_id:
                    seen.add(fs_id)
                fresh += 1
                name = str(e.get("server_filename") or e.get("filename") or e.get("name") or "")
                if not name:
                    continue
                full = str(e.get("path") or "")
                if not full:
                    full = (norm.rstrip("/") + "/" + name) if norm != "/" else "/" + name
                is_dir = e.get("isdir") in (1, True, "1")
                item = {
                    "name": name,
                    "path": full,
                    "is_dir": is_dir,
                    "size": int(e.get("size") or 0),
                }
                if fs_id:
                    item["fs_id"] = fs_id
                out.append(item)
                if len(out) > 20000:
                    raise ValueError("百度网盘目录条目过多，请使用独立入库目录")
            if fresh == 0 or len(batch) < 1000:
                break
        return out

    def ls_dirs(self, path: str = "/") -> list[dict]:
        return [x for x in self.ls(path) if x.get("is_dir")]

    def prepare(self, folder: str) -> str:
        norm = normalize_cloud_path(folder, default="/Cue影音")
        if norm == "/":
            return "/"
        cur = ""
        for part in [p for p in norm.split("/") if p]:
            parent = cur or "/"
            cur = f"{cur}/{part}"
            if any(e["name"] == part and e["is_dir"] for e in self.ls(parent)):
                continue
            r = self.http.post(
                PCS_FILE_URL,
                params={"app_id": "778750", "method": "mkdir", "path": cur},
            )
            try:
                self._json_or_auth(r, f"创建目录 {cur}")
            except ValueError:
                # Creation can race with another request or report "already exists"; re-list before failing.
                if not any(e["name"] == part and e["is_dir"] for e in self.ls(parent)):
                    raise
        return norm

    def _list_tasks(self) -> list[dict]:
        token = self.bdstoken()
        r = self.http.get(
            CLOUD_DL_URL,
            params={
                "channel": "chunlei",
                "web": "1",
                "app_id": "250528",
                "bdstoken": token,
                "clienttype": "0",
                "method": "list_task",
                "need_task_info": "1",
                "status": "255",
                "start": "0",
                "limit": "1000",
            },
        )
        obj = self._json_or_auth(r, "查询离线任务")
        raw = obj.get("task_info")
        rows: list[dict] = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    rows.append(dict(item))
        elif isinstance(raw, dict):
            for task_id, item in raw.items():
                if isinstance(item, dict):
                    row = dict(item)
                    row.setdefault("task_id", task_id)
                    rows.append(row)
        return rows

    @staticmethod
    def _task_matches(task: dict, info_hash: str) -> bool:
        target = info_hash.lower()
        text = " ".join(
            str(task.get(k) or "") for k in ("source_url", "task_name", "name", "url")
        ).lower()
        return bool(target and target in text)

    def _find_task(self, info_hash: str) -> dict | None:
        matches = [t for t in self._list_tasks() if self._task_matches(t, info_hash)]
        if not matches:
            return None
        active = {"0", "1", "8", "10"}
        matches.sort(
            key=lambda t: (
                0 if str(t.get("status", "")) in active else 1,
                -int(t.get("ctime") or 0),
                -int(t.get("task_id") or 0) if str(t.get("task_id") or "").isdigit() else 0,
            )
        )
        return matches[0]

    def _magnet_info(self, magnet: str) -> list[dict]:
        r = self.http.get(
            CLOUD_DL_URL,
            params={
                "app_id": "250528",
                "method": "query_magnetinfo",
                "source_url": magnet,
                "type": "4",
            },
        )
        obj = self._json_or_auth(r, "解析磁力")
        info = obj.get("magnet_info")
        if not isinstance(info, list):
            result = obj.get("result")
            if isinstance(result, dict):
                info = result.get("magnet_info")
        if not isinstance(info, list):
            return []
        return [x for x in info if isinstance(x, dict)]

    @staticmethod
    def _selected_indices(entries: list[dict]) -> list[int]:
        files: list[tuple[int, str]] = []
        for idx, item in enumerate(entries, 1):
            if item.get("isdir") in (1, True, "1"):
                continue
            file_path = str(item.get("path") or item.get("file_name") or item.get("name") or "")
            files.append((idx, file_path))
        media = [idx for idx, path in files if posixpath.splitext(path)[1].lower() in MEDIA_EXTS]
        chosen = media or [idx for idx, _ in files]
        return chosen[:500] or [1]

    def submit(self, magnet: str, folder: str) -> None:
        canonical_magnet, info_hash = normalize_magnet(magnet)
        save_path = self.prepare(folder)
        existing = self._find_task(info_hash)
        if existing and str(existing.get("status", "")) not in ("7", "9"):
            return
        entries = self._magnet_info(canonical_magnet)
        selected = ",".join(str(i) for i in self._selected_indices(entries))
        self._add_task_request(save_path, canonical_magnet, selected)

    def submit_with_vcode(self, magnet: str, folder: str, challenge: dict, code: str) -> None:
        canonical_magnet, _ = normalize_magnet(magnet)
        token = str(challenge.get("vcode") or "").strip()
        if not token:
            raise ValueError("验证码已失效，请重新申请验证码")
        code = (code or "").strip()
        if not code:
            raise ValueError("请输入验证码")
        save_path = str(challenge.get("save_path") or "").strip() or self.prepare(folder)
        selected = str(challenge.get("selected") or "1")
        self._add_task_request(save_path, canonical_magnet, selected, vcode=token, vcode_input=code)

    def fetch_vcode_image(self, url: str) -> tuple[bytes, str]:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or (parsed.hostname or "").lower() != "pan.baidu.com"
            or parsed.path != "/genimage"
        ):
            raise ValueError("验证码图片地址无效")
        r = self.http.get(url)
        if r.status_code != 200:
            raise ValueError("验证码图片获取失败，请刷新验证码")
        ctype = (r.headers.get("content-type") or "image/jpeg").split(";", 1)[0].strip().lower()
        if not ctype.startswith("image/") or not r.content or len(r.content) > 2 * 1024 * 1024:
            raise ValueError("验证码图片格式异常，请刷新验证码")
        return r.content, ctype

    def _add_task_request(
        self,
        save_path: str,
        canonical_magnet: str,
        selected: str,
        *,
        vcode: str = "",
        vcode_input: str = "",
    ) -> None:
        token = self.bdstoken()
        data = {
            "method": "add_task",
            "app_id": "250528",
            "save_path": save_path,
            "source_url": canonical_magnet,
            "timeout": "2147483647",
            "type": "4",
            "t": str(int(time.time() * 1000)),
            "file_sha1": "",
            "selected_idx": selected,
            "task_from": "1",
        }
        if vcode and vcode_input:
            data["vcode"] = vcode
            data["input"] = vcode_input
        r = self.http.post(
            CLOUD_DL_URL,
            params={
                "channel": "chunlei",
                "web": "1",
                "app_id": "250528",
                "bdstoken": token,
                "clienttype": "0",
            },
            data=data,
        )
        try:
            obj = r.json()
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            obj_code = obj.get("error_code") if obj.get("error_code") is not None else obj.get("errno")
            if str(obj_code) == "-19" and obj.get("vcode") and obj.get("img"):
                raise BaiduVcodeError(
                    str(obj["vcode"]),
                    str(obj["img"]),
                    save_path=save_path,
                    selected=selected,
                )
        try:
            self._json_or_auth(r, "添加离线任务")
        except BaiduAuthError as exc:
            # Baidu can return the generic auth error (-6) when the account already has
            # the maximum number of concurrent offline tasks. Verify the session through
            # list_task before telling the user to replace valid credentials.
            try:
                active = sum(1 for task in self._list_tasks() if str(task.get("status", "")) == "1")
            except Exception:
                raise exc from None
            detail_text = (exc.detail or "").lower()
            if exc.code == -19 or "vcode" in detail_text or "验证码" in (exc.detail or ""):
                raise ValueError(
                    "百度网盘要求完成验证码校验（风控，error_code -19，HTTP 403）；"
                    "登录态仍有效，不是登录失效。请打开百度网盘网页版或 App 完成安全验证后重试；"
                    "Cue 不会自动绕过验证码"
                ) from None
            if active:
                raise BaiduBusyError(
                    f"百度网盘离线下载并发任务已满（当前 {active} 个任务正在下载）；"
                    "空闲后会自动提交，无需重新填写 BDUSS / STOKEN"
                ) from exc
            extra = []
            if exc.code is not None:
                extra.append(f"错误码 {exc.code}")
            if exc.detail:
                extra.append(exc.detail)
            suffix = f"（{'，'.join(extra)}）" if extra else ""
            raise ValueError(
                f"百度网盘拒绝添加离线任务{suffix}；登录态仍有效，请到网盘核对离线任务、配额或风控提示"
            ) from None

    def status(self, info_hash: str, folder: str = "") -> dict:
        task = self._find_task(info_hash)
        if not task:
            return {"status": "unknown", "progress": 0}
        try:
            code = int(task.get("status", 3))
        except (TypeError, ValueError):
            code = 3
        size = int(task.get("size") or task.get("file_size") or 0)
        finished = int(task.get("finished_size") or 0)
        progress = max(0.0, min(100.0, (finished * 100.0 / size) if size > 0 else 0.0))
        if code == 0:
            return {"status": "finished", "progress": 100.0}
        if code == 1:
            return {"status": "downloading", "progress": progress}
        if code in (8, 10):
            return {"status": "finished", "progress": 100.0}
        if code in (2, 3, 4, 5, 6, 7, 9):
            return {"status": "error", "progress": progress}
        return {"status": "pending", "progress": progress}

    def media_files(self, folder: str) -> list[str]:
        norm = normalize_cloud_path(folder, default="/Cue影音")
        found: list[str] = []
        todo: list[tuple[str, int]] = [(norm, 0)]
        scanned: set[str] = set()
        while todo:
            path, depth = todo.pop()
            if path in scanned:
                continue
            scanned.add(path)
            if len(scanned) > 200:
                raise ValueError("媒体目录超过验证上限")
            for entry in self.ls(path):
                if entry["is_dir"]:
                    if depth < 5:
                        todo.append((entry["path"], depth + 1))
                elif entry["size"] > 0 and posixpath.splitext(entry["name"])[1].lower() in MEDIA_EXTS:
                    found.append(entry["path"])
                    if len(found) > 5000:
                        raise ValueError("媒体文件数量超过验证上限")
        return found

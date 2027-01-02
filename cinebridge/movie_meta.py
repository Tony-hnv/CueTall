"""Movie metadata enrichment for CueTall.

Plot, genres and Douban ratings come from Douban's public mobile endpoints.
IMDb IDs come from IMDb's public suggestion endpoint and IMDb ratings from the
official IMDb title.ratings dataset. Missing/blocked sources degrade to empty
fields; this module never fabricates plot text or rating numbers.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote

import httpx

from .connectors import _TLS_CTX, _discover_system_http_proxy

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
DOUBAN_SEARCH_URL = "https://m.douban.com/rexxar/api/v2/search"
DOUBAN_SUBJECT_URL = "https://m.douban.com/rexxar/api/v2/movie/{subject_id}"
DOUBAN_SUBJECT_PAGE = "https://movie.douban.com/subject/{subject_id}/"
IMDB_SUGGEST_URL = "https://v3.sg.media-imdb.com/suggestion/x/{query}.json"
IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_TITLE_URL = "https://www.imdb.com/title/{imdb_id}/"

_TITLE_STRIP_RE = re.compile(r"[\s\-_:：·•,，.。!?！？'\"“”‘’()（）\[\]【】/\\]+")
_IMDB_ID_RE = re.compile(r"^tt\d{5,12}$")
_DOUBAN_ID_RE = re.compile(r"^\d{5,12}$")
_IMDB_MOVIE_QIDS = {"movie", "tvMovie", "tvSeries", "tvMiniSeries", "video", "tvSpecial"}


def normalize_title(text) -> str:
    """Normalize punctuation/whitespace so '沙丘 2' and '沙丘2' match."""
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return _TITLE_STRIP_RE.sub("", s)


def _clean_text(value, limit=600) -> str:
    if not isinstance(value, str):
        return ""
    text = re.sub(r"\s+", " ", value).strip()
    if text in {"暂无简介", "暂无剧情简介", "暂无介绍", "暂无"}:
        return ""
    return text[:limit]


def _safe_rating(value):
    try:
        rating = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 < rating <= 10:
        return None
    return round(rating, 1)


def _safe_votes(value):
    try:
        votes = int(value)
    except (TypeError, ValueError):
        return None
    return votes if votes > 0 else None


def _safe_year(value):
    try:
        year = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return year if 1888 <= year <= 2100 else None


def _parse_genres(raw, limit=6) -> list[str]:
    if isinstance(raw, str):
        raw = re.split(r"[\s/,、]+", raw)
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if not isinstance(item, str):
            continue
        g = item.strip()
        if not g or len(g) > 20 or g in out:
            continue
        out.append(g)
        if len(out) >= limit:
            break
    return out


def parse_douban_detail(data) -> dict | None:
    if not isinstance(data, dict):
        return None
    rating = data.get("rating") if isinstance(data.get("rating"), dict) else {}
    subject_id = str(data.get("id") or "").strip()
    aka = []
    if isinstance(data.get("aka"), list):
        aka = [str(x).strip() for x in data["aka"] if isinstance(x, str) and x.strip()][:12]
    return {
        "douban_id": subject_id if _DOUBAN_ID_RE.fullmatch(subject_id) else "",
        "title": _clean_text(data.get("title"), 100),
        "original_title": _clean_text(data.get("original_title"), 200),
        "aka": aka,
        "year": _safe_year(data.get("year")),
        "overview": _clean_text(data.get("intro"), 600),
        "genres": _parse_genres(data.get("genres")),
        "douban_rating": _safe_rating(rating.get("value")),
        "douban_votes": _safe_votes(rating.get("count")),
    }


def _douban_search_targets(payload) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    subjects = payload.get("subjects")
    if isinstance(subjects, dict):
        items = subjects.get("items") or []
    elif isinstance(subjects, list):
        items = subjects
    else:
        items = []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        target = item.get("target") if isinstance(item.get("target"), dict) else item
        target_type = str(item.get("target_type") or target.get("type") or "").strip()
        if target_type not in ("movie", "tv"):
            continue
        subject_id = str(target.get("id") or "").strip()
        if not _DOUBAN_ID_RE.fullmatch(subject_id):
            continue
        rating = target.get("rating") if isinstance(target.get("rating"), dict) else {}
        out.append(
            {
                "id": subject_id,
                "title": _clean_text(target.get("title"), 100),
                "year": _safe_year(target.get("year")),
                "rating": rating,
                "card_subtitle": _clean_text(target.get("card_subtitle"), 300),
                "target_type": target_type,
            }
        )
    return out


def pick_douban_candidate(candidates, title, year=None) -> dict | None:
    q = normalize_title(title)
    if not q or not isinstance(candidates, list):
        return None
    best = None
    best_score = -999
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        ttype = cand.get("target_type")
        if ttype and ttype not in ("movie", "tv"):
            continue
        c = normalize_title(cand.get("title"))
        if not c:
            continue
        if c == q:
            score = 100
        elif c.startswith(q) or q.startswith(c):
            score = 60
        elif q in c or c in q:
            score = 40
        else:
            continue
        cy = _safe_year(cand.get("year"))
        if year:
            if cy == year:
                score += 30
            elif cy and abs(cy - year) == 1:
                score += 10
            elif cy:
                score -= 50
        if ttype == "movie":
            score += 5
        if score > best_score:
            best, best_score = cand, score
    return best if best_score >= 65 else None


def _imdb_suggestions(payload) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    items = payload.get("d")
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        imdb_id = str(item.get("id") or "").strip()
        label = item.get("l")
        if not _IMDB_ID_RE.fullmatch(imdb_id) or not isinstance(label, str):
            continue
        out.append(
            {
                "imdb_id": imdb_id,
                "title": _clean_text(label, 200),
                "year": _safe_year(item.get("y")),
                "qid": str(item.get("qid") or "").strip(),
            }
        )
    return out


def pick_imdb_candidate(candidates, query, year=None) -> dict | None:
    q = normalize_title(query)
    if not q or not isinstance(candidates, list):
        return None
    best = None
    best_score = -999
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        c = normalize_title(cand.get("title"))
        if not c:
            continue
        if c == q:
            score = 100
        elif c.startswith(q) or q.startswith(c):
            score = 55
        elif q in c or c in q:
            score = 35
        else:
            continue
        cy = _safe_year(cand.get("year"))
        if year:
            if cy == year:
                score += 30
            elif cy and abs(cy - year) == 1:
                score += 8
            elif cy:
                score -= 45
        qid = str(cand.get("qid") or "")
        if qid in _IMDB_MOVIE_QIDS:
            score += 5
        elif qid not in ("short",):
            score -= 20
        if score > best_score:
            best, best_score = cand, score
    return best if best_score >= 85 else None


class MovieMetadataService:
    FULL_TTL = 7 * 86400
    PARTIAL_TTL = 6 * 3600
    EMPTY_TTL = 300
    RATINGS_TTL = 24 * 3600
    MAX_JSON_BYTES = 2 * 1024 * 1024
    MAX_DATASET_BYTES = 32 * 1024 * 1024

    def __init__(self, cache_dir=None, store=None):
        if cache_dir is None and store is not None:
            cache_dir = Path(store.directory) / "cache"
        if cache_dir is None:
            cache_dir = Path.home() / ".cache" / "cuetall"
        self.cache_dir = Path(cache_dir)
        self.meta_dir = self.cache_dir / "movie-meta"
        self._mem_cache: dict[str, tuple[float, float, dict]] = {}
        self._lock = threading.Lock()
        self._imdb_lock = threading.Lock()
        self._ratings_memo: dict[str, tuple[float | None, int | None]] = {}
        self._ratings_retry_after = 0.0

    def _cache_path(self, key: str) -> Path:
        return self.meta_dir / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")

    @staticmethod
    def _cache_key(title, year, douban_id) -> str:
        norm = normalize_title(title)
        if norm:
            return f"{norm}|{year or ''}"
        return f"douban:{douban_id}" if douban_id else ""

    def _read_cache(self, key: str) -> dict | None:
        if not key:
            return None
        now = time.time()
        with self._lock:
            mem = self._mem_cache.get(key)
        if mem and now - mem[0] < mem[1]:
            return dict(mem[2])
        try:
            raw = json.loads(self._cache_path(key).read_text(encoding="utf-8"))
            ts = float(raw.get("ts", 0))
            ttl = float(raw.get("ttl", 0))
            data = raw.get("data")
            if isinstance(data, dict) and now - ts < ttl:
                with self._lock:
                    self._mem_cache[key] = (ts, ttl, data)
                return dict(data)
        except (OSError, ValueError, TypeError):
            pass
        return None

    def _write_cache(self, key: str, data: dict, ttl: int) -> None:
        if not key:
            return
        now = time.time()
        payload = {"ts": now, "ttl": ttl, "data": data}
        with self._lock:
            self._mem_cache[key] = (now, ttl, data)
        tmp = None
        try:
            self.meta_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = self._cache_path(key)
            tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            with contextlib.suppress(OSError):
                os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except OSError:
            if tmp is not None:
                with contextlib.suppress(OSError):
                    tmp.unlink()

    @staticmethod
    def _empty_result(title, year, douban_id=""):
        return {
            "title": title or "",
            "year": year,
            "overview": "",
            "genres": [],
            "douban_rating": None,
            "douban_votes": None,
            "imdb_rating": None,
            "imdb_votes": None,
            "douban_id": douban_id or "",
            "imdb_id": "",
            "douban_url": DOUBAN_SUBJECT_PAGE.format(subject_id=douban_id) if douban_id else "",
            "imdb_url": "",
        }

    def _default_fetch_json(self, url, params=None, headers=None):
        final_headers = {
            "User-Agent": BROWSER_UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        final_headers.update(headers or {})
        timeout = httpx.Timeout(8.0, connect=4.0)

        def _do(proxy=None):
            with httpx.Client(
                verify=_TLS_CTX,
                timeout=timeout,
                follow_redirects=True,
                trust_env=False,
                proxy=proxy,
            ) as client:
                resp = client.get(url, params=params, headers=final_headers)
                resp.raise_for_status()
                if len(resp.content) > self.MAX_JSON_BYTES:
                    raise ValueError("metadata response too large")
                return resp.json()

        try:
            return _do()
        except (httpx.HTTPError, ValueError):
            proxy = _discover_system_http_proxy(allow_port_probe=True)
            if proxy:
                try:
                    return _do(proxy)
                except (httpx.HTTPError, ValueError):
                    pass
            return None

    def _fetch_json(self, url, params=None, headers=None):
        return self._default_fetch_json(url, params=params, headers=headers)

    def _download_to(self, url: str, dest: Path) -> None:
        headers = {"User-Agent": BROWSER_UA, "Accept": "application/octet-stream,*/*"}

        def _do(proxy=None):
            with httpx.Client(
                verify=_TLS_CTX,
                timeout=httpx.Timeout(60.0, connect=8.0),
                follow_redirects=True,
                trust_env=False,
                proxy=proxy,
            ) as client:
                with client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    total = 0
                    with open(dest, "wb") as fh:
                        for chunk in resp.iter_bytes():
                            total += len(chunk)
                            if total > self.MAX_DATASET_BYTES:
                                raise ValueError("IMDb dataset too large")
                            fh.write(chunk)
                    if total < 1024:
                        raise ValueError("IMDb dataset too small")

        try:
            _do()
        except (httpx.HTTPError, ValueError, OSError):
            with contextlib.suppress(OSError):
                dest.unlink()
            proxy = _discover_system_http_proxy(allow_port_probe=True)
            if not proxy:
                raise
            _do(proxy)

    def _ensure_ratings_dataset(self) -> Path | None:
        path = self.cache_dir / "imdb-title-ratings.tsv.gz"
        now = time.time()
        if path.exists() and (
            now - path.stat().st_mtime < self.RATINGS_TTL or now < self._ratings_retry_after
        ):
            return path
        if now < self._ratings_retry_after:
            return None
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._download_to(IMDB_RATINGS_URL, tmp)
            with gzip.open(tmp, "rb") as gz:
                header = gz.readline()
            if b"tconst" not in header or b"averageRating" not in header:
                raise ValueError("unexpected IMDb dataset header")
            os.replace(tmp, path)
            with contextlib.suppress(OSError):
                os.chmod(path, 0o600)
            self._ratings_retry_after = 0.0
            return path
        except (httpx.HTTPError, OSError, EOFError, ValueError, gzip.BadGzipFile):
            with contextlib.suppress(OSError):
                tmp.unlink()
            self._ratings_retry_after = time.time() + 120
            return path if path.exists() else None

    def _lookup_imdb_rating(self, imdb_id: str):
        if not _IMDB_ID_RE.fullmatch(imdb_id or ""):
            return None, None
        with self._imdb_lock:
            memo = self._ratings_memo.get(imdb_id)
            if memo is not None:
                return memo
            path = self._ensure_ratings_dataset()
            if path is None:
                return None, None
            target = (imdb_id + "\t").encode("ascii")
            rating = votes = None
            try:
                with gzip.open(path, "rb") as fh:
                    fh.readline()
                    for line in fh:
                        if line.startswith(target):
                            parts = line.rstrip(b"\r\n").split(b"\t")
                            if len(parts) >= 3:
                                rating = _safe_rating(parts[1].decode("ascii", "ignore"))
                                votes = _safe_votes(parts[2].decode("ascii", "ignore"))
                            break
            except (OSError, EOFError, gzip.BadGzipFile):
                rating = votes = None
            self._ratings_memo[imdb_id] = (rating, votes)
            return rating, votes

    def _fetch_douban_detail(self, subject_id: str) -> dict | None:
        if not _DOUBAN_ID_RE.fullmatch(subject_id or ""):
            return None
        data = self._fetch_json(
            DOUBAN_SUBJECT_URL.format(subject_id=subject_id),
            params={"for_mobile": "1"},
            headers={
                "User-Agent": MOBILE_UA,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": f"https://m.douban.com/movie/subject/{subject_id}/",
            },
        )
        detail = parse_douban_detail(data)
        if detail and not detail["douban_id"]:
            detail["douban_id"] = subject_id
        return detail

    def _search_douban(self, title: str, year=None) -> dict | None:
        data = self._fetch_json(
            DOUBAN_SEARCH_URL,
            params={"q": title, "type": "movie", "for_mobile": "1"},
            headers={
                "User-Agent": MOBILE_UA,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": "https://m.douban.com/",
            },
        )
        return pick_douban_candidate(_douban_search_targets(data), title, year)

    @staticmethod
    def _fallback_douban(cand: dict) -> dict:
        genres = []
        parts = [p.strip() for p in str(cand.get("card_subtitle") or "").split("/")]
        if len(parts) >= 2:
            genres = _parse_genres(parts[1])
        rating = cand.get("rating") if isinstance(cand.get("rating"), dict) else {}
        return {
            "douban_id": cand.get("id", ""),
            "title": cand.get("title", ""),
            "original_title": "",
            "aka": [],
            "year": cand.get("year"),
            "overview": "",
            "genres": genres,
            "douban_rating": _safe_rating(rating.get("value")),
            "douban_votes": _safe_votes(rating.get("count")),
        }

    @staticmethod
    def _imdb_queries(result: dict, douban: dict | None) -> list[str]:
        queries = []

        def add(value):
            if not isinstance(value, str):
                return
            q = value.strip()
            if q and len(q) <= 120 and q not in queries:
                queries.append(q)

        if douban:
            add(douban.get("original_title"))
            for alias in douban.get("aka") or []:
                if isinstance(alias, str) and re.search(r"[A-Za-z]", alias):
                    add(alias)
            add(douban.get("title"))
        add(result.get("title"))
        return queries[:4]

    def _find_imdb(self, queries: list[str], year=None) -> dict | None:
        for query in queries:
            data = self._fetch_json(
                IMDB_SUGGEST_URL.format(query=quote(query, safe="")),
                headers={"Accept": "application/json", "Referer": "https://www.imdb.com/"},
            )
            cand = pick_imdb_candidate(_imdb_suggestions(data), query, year)
            if cand:
                return cand
        return None

    def lookup(self, title="", year=None, douban_id="") -> dict:
        title = re.sub(r"\s+", " ", str(title or "")).strip()[:100]
        year = _safe_year(year)
        douban_id = str(douban_id or "").strip()
        if not _DOUBAN_ID_RE.fullmatch(douban_id):
            douban_id = ""
        if not title and not douban_id:
            return self._empty_result("", None)

        key = self._cache_key(title, year, douban_id)
        cached = self._read_cache(key)
        if cached is not None:
            return cached

        result = self._empty_result(title, year, douban_id)
        douban = self._fetch_douban_detail(douban_id) if douban_id else None
        if douban is None and title:
            cand = self._search_douban(title, year)
            if cand:
                result["douban_id"] = cand["id"]
                result["douban_url"] = DOUBAN_SUBJECT_PAGE.format(subject_id=cand["id"])
                douban = self._fetch_douban_detail(cand["id"]) or self._fallback_douban(cand)

        if douban:
            if not result["douban_id"] and douban.get("douban_id"):
                result["douban_id"] = douban["douban_id"]
                result["douban_url"] = DOUBAN_SUBJECT_PAGE.format(subject_id=douban["douban_id"])
            if not result["title"] and douban.get("title"):
                result["title"] = douban["title"]
            result["year"] = year or douban.get("year") or result["year"]
            result["overview"] = douban.get("overview") or ""
            result["genres"] = douban.get("genres") or []
            result["douban_rating"] = douban.get("douban_rating")
            result["douban_votes"] = douban.get("douban_votes")

        match_year = year or result.get("year")
        imdb = self._find_imdb(self._imdb_queries(result, douban), match_year)
        if imdb:
            result["imdb_id"] = imdb["imdb_id"]
            result["imdb_url"] = IMDB_TITLE_URL.format(imdb_id=imdb["imdb_id"])
            rating, votes = self._lookup_imdb_rating(imdb["imdb_id"])
            result["imdb_rating"] = rating
            result["imdb_votes"] = votes

        has_any = bool(
            result["overview"]
            or result["genres"]
            or result["douban_rating"] is not None
            or result["imdb_rating"] is not None
        )
        complete = bool(
            result["overview"]
            and result["genres"]
            and result["douban_rating"] is not None
            and result["imdb_rating"] is not None
        )
        ttl = self.FULL_TTL if complete else (self.PARTIAL_TTL if has_any else self.EMPTY_TTL)
        self._write_cache(key, result, ttl)
        return result

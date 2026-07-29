#!/usr/bin/env python3
"""Generate deterministic light/dark GitHub profile dashboards from public data."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import random
import re
import sys
import tempfile
import time
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


API_ROOT = "https://api.github.com"
DEFAULT_USERNAME = "mahdyarshk"
PROFILE_REPOSITORY = "mahdyarshk"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / ".cache" / "public-stats.json"
DEFAULT_ASSETS = ROOT / "assets"
USER_AGENT = "mahdyarshk-profile-generator/1.0"


class GitHubApiError(RuntimeError):
    """Safe API failure without credentials or response bodies."""


@dataclass(frozen=True)
class PublicStats:
    username: str
    account_since: int
    account_age_years: int
    followers: int
    public_repositories: int
    public_source_repositories: int
    public_forks: int
    stars_received: int
    forks_received: int
    primary_languages: tuple[tuple[str, int], ...]
    recent_projects: tuple[tuple[str, str, str], ...]
    api_scope: str = "Public owned repositories visible through GitHub REST API"

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "PublicStats":
        data = dict(value)
        data["primary_languages"] = tuple(tuple(item) for item in data.get("primary_languages", ()))
        data["recent_projects"] = tuple(tuple(item) for item in data.get("recent_projects", ()))
        return cls(**data)


class GitHubClient:
    def __init__(self, token: str | None = None, timeout: float = 15.0, retries: int = 3) -> None:
        self._token = token
        self._timeout = timeout
        self._retries = retries

    def get_json(self, path: str, params: dict[str, str | int] | None = None) -> Any:
        query = f"?{urlencode(params)}" if params else ""
        request = Request(f"{API_ROOT}{path}{query}", headers=self._headers())
        for attempt in range(self._retries):
            try:
                with urlopen(request, timeout=self._timeout) as response:
                    if int(response.headers.get("Content-Length", "0") or 0) > 8_000_000:
                        raise GitHubApiError("GitHub API response exceeded safe size")
                    return json.loads(response.read(8_000_001))
            except HTTPError as error:
                if error.code not in (429, 500, 502, 503, 504) or attempt + 1 == self._retries:
                    raise GitHubApiError(f"GitHub API request failed with HTTP {error.code}") from None
            except (URLError, TimeoutError, json.JSONDecodeError) as error:
                if attempt + 1 == self._retries:
                    raise GitHubApiError("GitHub API request failed") from error
            time.sleep((2**attempt) + random.uniform(0.0, 0.25))
        raise GitHubApiError("GitHub API request failed")

    def paginated(self, path: str, *, max_pages: int = 10) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            value = self.get_json(path, {"per_page": 100, "page": page, "type": "owner", "sort": "updated"})
            if not isinstance(value, list):
                raise GitHubApiError("GitHub API returned unexpected repository data")
            rows.extend(item for item in value if isinstance(item, dict))
            if len(value) < 100:
                return rows
        raise GitHubApiError("GitHub repository pagination exceeded configured bound")

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT,
                   "X-GitHub-Api-Version": "2022-11-28"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers


def full_years(created: datetime, today: date) -> int:
    years = today.year - created.year
    if (today.month, today.day) < (created.month, created.day):
        years -= 1
    return max(0, years)


def compute_stats(user: dict[str, Any], repositories: Iterable[dict[str, Any]], today: date) -> PublicStats:
    login = str(user.get("login") or "")
    created = datetime.fromisoformat(str(user["created_at"]).replace("Z", "+00:00"))
    owned = [repo for repo in repositories if not repo.get("private") and
             str((repo.get("owner") or {}).get("login", "")).casefold() == login.casefold()]
    sources = [repo for repo in owned if not repo.get("fork")]
    forks = [repo for repo in owned if repo.get("fork")]
    languages: dict[str, int] = {}
    for repo in sources:
        language = repo.get("language")
        if isinstance(language, str) and language:
            languages[language] = languages.get(language, 0) + 1
    recent = sorted((repo for repo in sources if repo.get("name") != PROFILE_REPOSITORY),
                    key=lambda repo: str(repo.get("pushed_at") or ""), reverse=True)[:3]
    return PublicStats(
        username=login,
        account_since=created.year,
        account_age_years=full_years(created, today),
        followers=int(user.get("followers") or 0),
        public_repositories=len(owned),
        public_source_repositories=len(sources),
        public_forks=len(forks),
        stars_received=sum(int(repo.get("stargazers_count") or 0) for repo in owned),
        forks_received=sum(int(repo.get("forks_count") or 0) for repo in owned),
        primary_languages=tuple(sorted(languages.items(), key=lambda item: (-item[1], item[0].casefold()))[:5]),
        recent_projects=tuple((str(repo.get("name") or ""), str(repo.get("html_url") or ""),
                               str(repo.get("description") or "")) for repo in recent),
    )


def fetch_stats(client: GitHubClient, username: str, today: date | None = None) -> PublicStats:
    user = client.get_json(f"/users/{username}")
    if not isinstance(user, dict) or str(user.get("login", "")).casefold() != username.casefold():
        raise GitHubApiError("GitHub API returned unexpected user data")
    repositories = client.paginated(f"/users/{username}/repos")
    return compute_stats(user, repositories, today or datetime.now(timezone.utc).date())


THEMES = {
    "light": {
        "bg": "#f6f8fa",
        "text": "#24292f",
        "muted": "#6e7781",
        "keyword": "#8250df",
        "literal": "#0550ae",
        "section": "#953800",
    },
    "dark": {
        "bg": "#0d1117",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "keyword": "#d2a8ff",
        "literal": "#79c0ff",
        "section": "#ffa657",
    },
}

PANEL_X = 415
PANEL_COLUMNS = 56

ASCII_PORTRAIT = (
    "                                          ",
    "                                          ",
    "                :.     .,:                ",
    "              :            :              ",
    "               0MxxooxOMM.                ",
    "              H           :               ",
    "                &    && %  0:             ",
    "             O #o.S  Hx.S  #G:            ",
    "            .                S:            ",
    "             M              @o             ",
    "             :M            O:              ",
    "               &         % ,              ",
    "                o      %%                 ",
    "                  .#GG#@  x               ",
    "                  ,@   #;                 ",
    "                     %#                   ",
    "               .::::::::::.               ",
    "            .::::::::::::::::.            ",
    "          .:::::::.    .:::::::.          ",
    "         .:::::::.      .::::::::.         ",
    "        .::::::::.      .::::::::::.        ",
    "       .:::::::::.      .:::::::::::.       ",
    "      .::::::::::.      .::::::::::::.      ",
    "     .:::::::::::.      .:::::::::::::.     ",
    "    .::::::::::::.      .::::::::::::::.    ",
)


def xml(value: object) -> str:
    return escape(str(value), quote=True)


def section_svg(y: int, title: str) -> str:
    prefix = f"- {title} "
    rule = "─" * (PANEL_COLUMNS - len(prefix))
    return (
        f'    <tspan x="{PANEL_X}" y="{y}" class="section">{xml(prefix)}</tspan>'
        f'<tspan class="dots">{rule}</tspan>'
    )


def row_svg(y: int, label: str, value: object) -> str:
    rendered_value = str(value)
    maximum_value = PANEL_COLUMNS - len(label) - 6
    if len(rendered_value) > maximum_value:
        rendered_value = rendered_value[: maximum_value - 1] + "…"
    dot_count = PANEL_COLUMNS - len(label) - len(rendered_value) - 5
    dots = "." * max(1, dot_count)
    return (
        f'    <tspan x="{PANEL_X}" y="{y}" class="dots">. </tspan>'
        f'<tspan class="key">{xml(label)}</tspan>'
        f'<tspan class="dots">: {dots} </tspan>'
        f'<tspan class="value">{xml(rendered_value)}</tspan>'
    )


def render_svg(stats: PublicStats, theme_name: str) -> str:
    theme = THEMES[theme_name]
    public_languages = ", ".join(name for name, _ in stats.primary_languages) or "Python"
    values = {key: xml(value) for key, value in theme.items()}
    portrait = "\n".join(
        f'    <tspan x="15" y="{30 + index * 20}">{xml(line)}</tspan>'
        for index, line in enumerate(ASCII_PORTRAIT)
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="985" height="530" viewBox="0 0 985 530" role="img" aria-labelledby="title desc" xml:space="preserve" font-family="Consolas,ui-monospace,SFMono-Regular,monospace" font-size="16">
  <title id="title">Mahdyar Shekari — Software Engineer</title>
  <desc id="desc">Terminal-style profile with ASCII portrait, engineering details, contacts, and verified public GitHub statistics.</desc>
  <style>.key{{fill:{values['keyword']}}}.value{{fill:{values['literal']}}}.section{{fill:{values['section']}}}.dots{{fill:{values['muted']}}}text,tspan{{white-space:pre}}</style>
  <rect width="985" height="530" fill="{values['bg']}" rx="15"/>
  <text x="15" y="30" fill="{values['text']}">
{portrait}
  </text>
  <text x="{PANEL_X}" y="30" fill="{values['text']}">
{section_svg(30, 'User')}
{row_svg(55, 'Name', 'Mahdyar Shekari')}
{row_svg(80, 'Role', 'Software Engineer')}
{row_svg(105, 'OS', 'Android, Linux')}
{row_svg(130, 'Focus', 'Android, Backend, Infrastructure')}
{row_svg(155, 'Network', 'VPN, SIP/VoIP, Systems')}
{row_svg(180, 'Programming', 'Kotlin, Java, Python')}
{row_svg(205, 'Public languages', public_languages)}
{row_svg(230, 'Backend', 'FastAPI, PostgreSQL, Redis')}
{row_svg(255, 'Operations', 'Linux, Containers, CI/CD')}
{section_svg(295, 'Contact')}
{row_svg(320, 'GitHub', f'github.com/{stats.username}')}
{row_svg(345, 'LinkedIn', 'linkedin.com/in/mahdyarshk')}
{row_svg(370, 'Telegram', '@mahdyarshk')}
{section_svg(410, 'GitHub Stats')}
{row_svg(435, 'Repos', f'{stats.public_repositories} ({stats.public_source_repositories} source, {stats.public_forks} forks)')}
{row_svg(460, 'Stars / forks', f'{stats.stars_received} / {stats.forks_received} received')}
{row_svg(485, 'Followers', stats.followers)}
{row_svg(510, 'Account uptime', f'{stats.account_age_years} years')}
  </text>
</svg>
'''


def atomic_write(path: Path, content: str) -> bool:
    encoded = content.encode("utf-8")
    if path.exists() and path.read_bytes() == encoded:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as temporary:
        temporary.write(encoded)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)
    return True


def save_cache(path: Path, stats: PublicStats) -> bool:
    content = json.dumps(asdict(stats), ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    return atomic_write(path, content)


def load_cache(path: Path) -> PublicStats:
    return PublicStats.from_dict(json.loads(path.read_text(encoding="utf-8")))


def validate_svg(content: str) -> None:
    root = ET.fromstring(content)
    if not root.tag.endswith("svg") or root.attrib.get("role") != "img":
        raise ValueError("invalid generated SVG root")
    if re.search(r"<(script|foreignObject)\b|javascript:", content, re.IGNORECASE):
        raise ValueError("unsafe generated SVG content")


def write_assets(stats: PublicStats, output_dir: Path) -> bool:
    changed = False
    for theme in ("light", "dark"):
        content = render_svg(stats, theme)
        validate_svg(content)
        changed = atomic_write(output_dir / f"profile-{theme}.svg", content) or changed
    return changed


def check_assets(stats: PublicStats, output_dir: Path) -> None:
    for theme in ("light", "dark"):
        path = output_dir / f"profile-{theme}.svg"
        expected = render_svg(stats, theme)
        validate_svg(path.read_text(encoding="utf-8"))
        if path.read_text(encoding="utf-8") != expected:
            raise SystemExit(f"generated asset is stale: {path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", default=DEFAULT_USERNAME)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_ASSETS)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--check", action="store_true", help="validate cached data and committed SVGs without network")
    parser.add_argument("--dry-run", action="store_true", help="fetch and validate, but write nothing")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.check:
        stats = load_cache(args.cache)
        check_assets(stats, args.output_dir)
        print("Profile assets valid and current with cache.")
        return 0
    try:
        stats = fetch_stats(GitHubClient(os.getenv("GITHUB_TOKEN")), args.username)
    except GitHubApiError as error:
        if not args.cache.exists():
            print(str(error), file=sys.stderr)
            return 1
        stats = load_cache(args.cache)
        print("GitHub API unavailable; preserving last successful public statistics.", file=sys.stderr)
    if args.dry_run:
        print(json.dumps(asdict(stats), ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    cache_changed = save_cache(args.cache, stats)
    asset_changed = write_assets(stats, args.output_dir)
    print(f"Profile generation complete. changed={str(cache_changed or asset_changed).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

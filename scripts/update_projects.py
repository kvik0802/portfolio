#!/usr/bin/env python3
"""Sync GitHub repositories into the portfolio's Projects section.

Fetches every repository of the configured GitHub user (public ones
always, private ones too when a token with access is provided), renders
them as project cards, and rewrites the block between the PROJECTS
markers in index.html.

Repositories already curated by hand are skipped: if a repo is linked in
the part of the page before the markers, or its name matches an existing
project title, it is left alone. New repos are appended automatically.

Usage:
    python scripts/update_projects.py

Optional environment:
    GH_TOKEN / GITHUB_TOKEN   GitHub token. Needed to list private repos.
                              Without it only public repos are shown.

Configuration: projects.config.json (see DEFAULT_CONFIG below for keys).
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
CONFIG_PATH = ROOT / "projects.config.json"

START_MARKER = "<!-- PROJECTS:START -->"
END_MARKER = "<!-- PROJECTS:END -->"

API = "https://api.github.com"

DEFAULT_CONFIG = {
    "username": "kvik0802",
    "exclude": ["portfolio", "kvik0802"],
    "include_forks": False,
    "include_private": True,
    "max_repos": 40,
    "featured_newest": 3,
    "overrides": {},
}

WEB_LANGUAGES = {"JavaScript", "TypeScript", "HTML", "CSS", "Vue", "Svelte"}


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def api_get(path: str, token: str | None) -> list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "portfolio-project-sync",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(API + path, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_all(path_base: str, token: str | None) -> list:
    """Fetch every page of a paginated GitHub list endpoint."""
    results: list = []
    separator = "&" if "?" in path_base else "?"
    page = 1
    while True:
        batch = api_get(f"{path_base}{separator}per_page=100&page={page}", token)
        results.extend(batch)
        if len(batch) < 100:
            return results
        page += 1


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        config.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return config


def collect_repos(config: dict, token: str | None) -> dict:
    username = config["username"]
    repos: dict = {}

    # Public repositories (works with or without a token).
    for repo in fetch_all(f"/users/{username}/repos?type=owner&sort=pushed", token):
        repos[repo["full_name"]] = repo

    # Private repositories, only visible with a token that has access.
    if token:
        try:
            for repo in fetch_all("/user/repos?affiliation=owner", token):
                repos.setdefault(repo["full_name"], repo)
        except urllib.error.HTTPError as error:
            print(f"warning: could not list private repos ({error.code}); showing public repos only")
    else:
        print("note: no token set, so only public repos are included")

    return repos


def guess_categories(repo: dict) -> list:
    text = " ".join(
        [
            repo.get("name") or "",
            repo.get("description") or "",
            " ".join(repo.get("topics") or []),
            repo.get("language") or "",
        ]
    ).lower()
    cats = []
    if any(k in text for k in ("llm", "agent", "rag", "gpt", "langchain", "langgraph", "ollama", "transformer", "nlp", "prompt", "neural")):
        cats.append("llm")
    if any(k in text for k in ("eval", "benchmark", "reinforcement", "rl-", "-rl", " rl ", "verification")):
        cats.append("eval")
    if any(k in text for k in ("machine learning", "ml-", "-ml", "pytorch", "tensorflow", "keras", "sklearn", "scikit", "computer vision", "detection", "deep learning", "data science", "notebook")):
        cats.append("ml")
    if repo.get("language") in WEB_LANGUAGES or any(k in text for k in ("streamlit", "dashboard", "web app", "website", "flask", "fastapi", "next.js")):
        cats.append("app")
    if not cats:
        cats.append("app")
    return list(dict.fromkeys(cats))


def render_repo(repo: dict, override: dict, featured: bool = False) -> str:
    ind = "      "
    private = repo["private"]
    title = esc(override.get("title") or repo["name"])
    language = repo.get("language")
    description = override.get("description") or repo.get("description")
    pushed = (repo.get("pushed_at") or "")[:10]

    badge = (
        '<span class="tag status-private">PRIVATE</span>'
        if private
        else '<span class="tag status-public">PUBLIC</span>'
    )
    meta = [badge]
    if language:
        meta.append(f"<span>{esc(language)}</span>")
    if pushed:
        meta.append(f"<span>updated {pushed}</span>")

    if not description:
        description = f"{language or 'Code'} · {'Private' if private else 'Public'} repo"

    cats = guess_categories(repo)
    if featured:
        cats = ["featured"] + cats
    cats = " ".join(dict.fromkeys(cats))

    lines = [f'{ind}<div class="entry" data-cats="{cats}">']
    lines.append(f'{ind}  <div class="entry-meta">{"".join(meta)}</div>')
    lines.append(f"{ind}  <h3>{title}</h3>")
    lines.append(f'{ind}  <div class="sub">{esc(description)}</div>')

    bullets = override.get("bullets") or []
    if bullets:
        lines.append(f"{ind}  <ul>")
        lines.extend(f"{ind}    <li>{esc(item)}</li>" for item in bullets)
        lines.append(f"{ind}  </ul>")

    chips = []
    seen = set()
    for chip in [language] + (repo.get("topics") or [])[:6] + (override.get("stack") or []):
        if chip and chip.lower() not in seen:
            seen.add(chip.lower())
            chips.append(f'<span class="stack-chip">{esc(chip)}</span>')
    if chips:
        lines.append(f'{ind}  <div class="stack-row">')
        lines.append(f'{ind}    {"".join(chips)}')
        lines.append(f"{ind}  </div>")

    if private:
        lines.append(f'{ind}  <div class="private-note">[PRIVATE REPO]</div>')
    else:
        url = esc(repo["html_url"])
        lines.append(
            f'{ind}  <a class="repo" href="{url}" target="_blank" rel="noopener">OPEN REPO →</a>'
        )
        if repo.get("homepage"):
            demo = esc(repo["homepage"])
            lines.append(
                f'{ind}  <a class="repo" href="{demo}" target="_blank" rel="noopener">LIVE DEMO →</a>'
            )

    lines.append(f"{ind}</div>")
    return "\n".join(lines)


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def curated_names(text: str, username: str) -> set:
    """Repo names and titles already present in the hand-written part."""
    names = set()
    for match in re.finditer(rf"github\.com/{re.escape(username)}/([A-Za-z0-9_.-]+)", text, re.IGNORECASE):
        names.add(normalize(match.group(1)))
    for match in re.finditer(r"<h3[^>]*>(.*?)</h3>", text, re.DOTALL | re.IGNORECASE):
        names.add(normalize(re.sub(r"<[^>]+>", "", match.group(1))))
    return names


def build_section(config: dict, token: str | None, curated: set) -> str:
    repos = collect_repos(config, token)
    excluded = {normalize(name) for name in config["exclude"]}
    overrides = config.get("overrides") or {}

    selected = [
        repo
        for repo in repos.values()
        if normalize(repo["name"]) not in excluded
        and normalize(repo["name"]) not in curated
        and (config["include_forks"] or not repo["fork"])
        and (config["include_private"] or not repo["private"])
    ]
    selected.sort(key=lambda repo: repo.get("pushed_at") or "", reverse=True)
    max_repos = config.get("max_repos") or 0
    if max_repos > 0:
        selected = selected[:max_repos]

    if not selected:
        print("no new repositories to add")
        return ""

    featured_newest = config.get("featured_newest") or 0
    entries = [
        render_repo(repo, overrides.get(repo["name"]) or {}, featured=i < featured_newest)
        for i, repo in enumerate(selected)
    ]
    return "\n\n".join(entries)


def inject(section: str) -> None:
    raw = INDEX.read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8").replace("\r\n", "\n")

    pattern = re.compile(
        r"[ \t]*" + re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    if not pattern.search(text):
        sys.exit(f"error: {START_MARKER} / {END_MARKER} markers not found in index.html")

    if not section:
        # Nothing new: keep the marker block empty.
        section = ""
    replacement = "\n".join(
        ["      " + START_MARKER] + ([section] if section else []) + ["      " + END_MARKER]
    )
    updated = pattern.sub(replacement, text, count=1)
    INDEX.write_bytes(updated.replace("\n", newline).encode("utf-8"))


def main() -> None:
    config = load_config()
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

    raw = INDEX.read_text(encoding="utf-8", errors="replace")
    before = raw.split(START_MARKER, 1)[0]
    curated = curated_names(before, config["username"])

    section = build_section(config, token, curated)
    inject(section)
    print(f"synced {INDEX} from GitHub")


if __name__ == "__main__":
    main()

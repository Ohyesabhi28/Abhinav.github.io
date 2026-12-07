"""Refresh the pull request badges in the Open Source section of index.html.

To list a new pull request, add an <li> like the others (link, a space, then the
oss-status span). The page is only rewritten when a status has changed.
"""

import datetime
import json
import os
import pathlib
import re
import sys
import urllib.request

PAGE = pathlib.Path(__file__).resolve().parent.parent / "index.html"

ENTRY = re.compile(
    r'(?P<link><a href="https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/pull/(?P<number>\d+)"[^>]*>'
    r"[^<]*</a> )"
    r'<span class="oss-status[^"]*">[^<]*</span>'
)
BADGE = re.compile(r'<span class="oss-status[^"]*">')
UPDATED = re.compile(r'(<span class="oss-updated">)[^<]*(</span>)')


def label_for(pull):
    if pull.get("merged_at"):
        return "Merged"
    if pull["state"] == "closed":
        return "Closed"
    return "Draft" if pull.get("draft") else "Open"


def fetch_label(repo, number):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/pulls/{number}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "pr-status-updater"},
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return label_for(json.load(response))


def update_page(html, get_label, today):
    found = len(ENTRY.findall(html))
    if not found or found != len(BADGE.findall(html)):
        sys.exit("The Open Source entries in index.html don't match the expected markup.")

    def badge(match):
        number = int(match["number"])
        label = get_label(match["repo"], number)
        extra = f" {label.lower()}" if label in ("Merged", "Closed") else ""
        return f'{match["link"]}<span class="oss-status{extra}">{label} · #{number}</span>'

    new = ENTRY.sub(badge, html)
    if new == html:
        return html
    date = f"{today.day} {today:%b %Y}"
    return UPDATED.sub(lambda m: f"{m[1]}{date}{m[2]}", new)


def main():
    # Bytes in and out so the file's line endings stay as they are.
    html = PAGE.read_bytes().decode("utf-8")
    new = update_page(html, fetch_label, datetime.date.today())
    if new == html:
        print("No status changes.")
        return
    PAGE.write_bytes(new.encode("utf-8"))
    print("Updated index.html.")


if __name__ == "__main__":
    main()

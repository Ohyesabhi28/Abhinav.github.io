#!/usr/bin/env python3
"""Check that the portfolio is not broken. Reads files and links only; changes nothing.

Run from the repository root:  python scripts/check_site.py  (add --offline to skip the web checks)
"""
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024  # largest file the page may load
ASSET = r"(?:png|jpe?g|webp|gif|svg|ico|mp4|webm|pdf)"
# Not checked: font preconnect hosts, an XML namespace, a POST-only API, and sites that refuse robots.
SKIP_LINKS = ("fonts.googleapis.com", "fonts.gstatic.com", "www.w3.org", "text.pollinations.ai",
              "linkedin.com", "api.github.com")

problems = []


def fail(message):
    problems.append(message)
    print(f"::error::{message}")


def referenced_files(page):
    """Every local file the page asks for."""
    text = re.sub(r"""\bdownload\s*=\s*(["']).*?\1""", "", page)  # a download name is not a file
    found = set()
    for _, path in re.findall(rf"""(["'`])((?!https?:|//|data:)[\w./-]+\.{ASSET})\1""", text):
        found.add(path.removeprefix("./"))
    # Scripts and stylesheets only count in src/href: "Node.js" in the skills list is not a file.
    for _, path in re.findall(r"""\b(?:src|href)=(["'])((?!https?:|//|data:)[\w./-]+\.(?:js|css))\1""", text):
        found.add(path.removeprefix("./"))

    # Names the page builds in JavaScript, such as walk/f0012.webp
    for template in re.findall(rf"`([\w./-]*\$\{{[^`]*\.{ASSET})`", text):
        if template.startswith("walk/"):
            count = re.search(r"const COUNT = (\d+);", page)
            if count:
                found.update(f"walk/f{i:04d}.webp" for i in range(int(count[1])))
                continue
        if template.startswith("skyline/"):
            heights = re.search(r"const SKY_HEIGHTS = \[([^\]]+)\];", page)
            if heights:
                found.update(f"skyline/level{i}.webp" for i in range(len(heights[1].split(","))))
                continue
        fail(f"Can't work out the file names behind `{template}`. Update scripts/check_site.py.")
    return found


def check_files(page):
    # Compare with what git tracks: that is what gets published, and GitHub Pages is case-sensitive.
    tracked = set(subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n"))
    files = referenced_files(page)
    for path in sorted(files):
        if path not in tracked:
            fail(f"The page uses {path}, but it is not in the repository (missing `git add`, or a typo).")
        elif not Path(path).is_file():
            fail(f"The page uses {path}, but the file has been deleted.")
        elif Path(path).stat().st_size > MAX_BYTES:
            fail(f"{path} is {Path(path).stat().st_size / 1048576:.1f} MB; keep files under 2 MB.")
    print(f"Checked {len(files)} files the page uses.")


def check_javascript(page):
    scripts = [body for attrs, body in re.findall(r"<script\b([^>]*)>(.*?)</script>", page, re.S)
               if "src=" not in attrs and "json" not in attrs]
    with tempfile.TemporaryDirectory() as folder:
        for number, body in enumerate(scripts, 1):
            path = Path(folder, f"script{number}.js")
            path.write_text(body, encoding="utf-8")
            result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
            if result.returncode:
                error = next((line for line in result.stderr.splitlines() if "Error" in line), "syntax error")
                fail(f"JavaScript in <script> number {number} is broken: {error}")
    print(f"Checked {len(scripts)} scripts.")


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; site-check)"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def check_links(page):
    links = set()
    for url in re.findall(r"""https?://[^"'`\s)<>\\]+""", page):
        host = url.split("/")[2]
        if "${" in url or url == "https://github.com/" or any(host.endswith(s) for s in SKIP_LINKS):
            continue
        if host != "github-contributions-api.jogruber.de":
            links.add(url)
    for url in sorted(links):
        try:
            fetch(url)
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                fail(f"Dead link ({error.code}): {url}")
            else:
                print(f"::warning::Could not verify {url} (HTTP {error.code})")
        except OSError as error:
            print(f"::warning::Could not verify {url} ({error})")
    print(f"Checked {len(links)} links.")


def check_contributions(page):
    """The 3D chart disappears without a word if this service stops answering."""
    user = re.search(r"""const GITHUB_USER = ["']([\w-]+)["']""", page)
    if not user:
        fail("Could not find GITHUB_USER in index.html.")
        return
    url = f"https://github-contributions-api.jogruber.de/v4/{user[1]}?y=last"
    for attempt in range(3):
        try:
            if json.loads(fetch(url))["contributions"]:
                print("Contributions service answers.")
                return
        except (OSError, ValueError, KeyError) as error:
            print(f"Contributions service attempt {attempt + 1} failed: {error}")
        time.sleep(10)
    fail("The contributions service is not answering, so the GitHub chart is hidden.")


def main():
    page = Path("index.html").read_text(encoding="utf-8")
    check_files(page)
    check_javascript(page)
    if "--offline" not in sys.argv:
        check_links(page)
        check_contributions(page)
    print(f"\n{len(problems)} problem(s) found." if problems else "\nSite looks fine.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

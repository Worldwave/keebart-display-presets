"""Build the contest feed from reviewed GitHub merges alongside their simulators."""
import json
from pathlib import Path
import re
import subprocess
import sys

REPO = "Keebart/display-presets"
DISPLAYS = {"sharp_mip_68x160": "sharp_mip", "oled_64x128": "oled"}


def pages(endpoint):
    data = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/{endpoint}"]
    )
    for page in json.loads(data):
        yield from page


def entry(pull, files, site):
    # A follow-up fix must never take ownership of an existing design.
    additions = [
        f["filename"] for f in files
        if f["status"] == "added" and re.fullmatch(
            r"presets/community/[a-z][a-z0-9_]{0,31}/preset\.json", f["filename"]
        )
    ]
    if len(additions) != 1:
        return None
    path = Path(additions[0])
    name = path.parent.name
    if not (site / f"{name}.html").is_file() or not path.is_file():
        return None
    if not any((path.parent / f).is_file() for f in ("LICENSE", "LICENSE.md", "LICENSE.txt")):
        return None
    # Use the original metadata for category and title, even after later edits.
    revision = pull["merge_commit_sha"]
    meta = json.loads(subprocess.check_output(["git", "show", f"{revision}:{path}"]))
    current = json.loads(path.read_text())
    kinds = [v for k, v in DISPLAYS.items() if k in meta["displays"] and k in current["displays"]]
    if not kinds or meta["id"] != name or not pull["user"]:
        return None
    return dict(id=name, name=meta["name"], displays=kinds, githubId=str(pull["user"]["id"]),
                login=pull["user"]["login"], openedAt=pull["created_at"], mergedAt=pull["merged_at"])


def publish(site):
    entries = []
    for pull in pages("pulls?state=closed&base=main&per_page=100"):
        if not pull["merged_at"] or "winter contest" not in pull["title"].lower():
            continue
        if subprocess.run(["git", "merge-base", "--is-ancestor", pull["merge_commit_sha"], "HEAD"]).returncode:
            continue  # Another merge after this deployment started.
        row = entry(pull, pages(f"pulls/{pull['number']}/files?per_page=100"), site)
        if row:
            entries.append(row)
        else:
            print(f"::warning::Review contest metadata and license on PR #{pull['number']}")
    entries.sort(key=lambda row: (row["mergedAt"], row["id"]))
    (site / "contest-entries.json").write_text(json.dumps(entries, indent=2) + "\n")
    print(f"Published {len(entries)} merged contest candidates")


if __name__ == "__main__":
    publish(Path(sys.argv[1]))

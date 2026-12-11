#!/usr/bin/env python3
"""Met a jour la section Root-Me du README via l'API officielle Root-Me."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List

import requests

ROOTME_START = "<!-- ROOTME:START -->"
ROOTME_END = "<!-- ROOTME:END -->"
DEFAULT_AUTHOR_ID = "1162112"


def fetch_author(author_id: str, api_key: str) -> Dict[str, Any]:
    """Recupere le profil Root-Me d'un auteur via l'API."""
    url = f"https://api.www.root-me.org/auteurs/{author_id}"
    resp = requests.get(url, cookies={"api_key": api_key}, timeout=15)
    if resp.status_code != 200:
        raise RuntimeError(
            f"Root-Me API error {resp.status_code}: {resp.text[:200]}"
        )
    data = resp.json()
    if not isinstance(data, dict):
        raise RuntimeError(f"Unexpected API response format: {type(data)}")
    return data


def format_rootme_section(data: Dict[str, Any], author_id: str) -> str:
    """Genere le bloc Markdown Root-Me."""
    nom = str(data.get("nom", "ma_tcha"))
    score = str(data.get("score", "0"))
    position = str(data.get("position", "—"))
    validations = data.get("validations", [])
    nb_solved = len(validations) if isinstance(validations, list) else 0

    lines: List[str] = [
        ROOTME_START,
        "---",
        "",
        "## 🛡️ Root-Me — Progression",
        "",
        (
            f"[![Root-Me](https://img.shields.io/badge/Handle-{nom}-16A085?style=flat-square&logo=rootme&logoColor=white)]"
            f"(https://www.root-me.org/{nom}-{author_id}) "
            f"![Score](https://img.shields.io/badge/Score-{score}%20pts-blue?style=flat-square) "
            f"![Rank](https://img.shields.io/badge/Rank-%23{position}-orange?style=flat-square) "
            f"![Solved](https://img.shields.io/badge/Challenges-{nb_solved}%20solved-success?style=flat-square)"
        ),
        "",
    ]

    valid_items = (
        [item for item in validations if isinstance(item, dict)]
        if isinstance(validations, list)
        else []
    )
    if valid_items:
        recent = sorted(
            valid_items,
            key=lambda item: str(item.get("date") or ""),
            reverse=True,
        )[:3]
        lines.append("| Challenge | Rubrique | Date |")
        lines.append("| :--- | :--- | :---: |")
        for item in recent:
            titre = str(item.get("titre", "—"))
            rubrique = str(item.get("rubrique", "—"))
            date_str = str(item.get("date", "—"))[:10]
            lines.append(f"| **{titre}** | {rubrique} | {date_str} |")
        lines.append("")
    else:
        lines.append("*Aucun challenge validé pour le moment — fresh start !*")
        lines.append("")

    lines.append(ROOTME_END)
    return "\n".join(lines)


def update_readme_section(readme_path: str, section_md: str) -> None:
    """Remplace ou ajoute la section Root-Me dans le README sans toucher au reste."""
    if os.path.exists(readme_path):
        with open(readme_path, "r", encoding="utf-8") as f:
            content = f.read()
    else:
        content = ""

    pattern = re.compile(
        re.escape(ROOTME_START) + r".*?" + re.escape(ROOTME_END),
        re.DOTALL,
    )
    if pattern.search(content):
        new_content = pattern.sub(section_md, content, count=1)
    else:
        marker = "## 🚀 42 Common Core — Roadmap & Progression"
        target = "---\n\n" + marker
        if target in content:
            new_content = content.replace(
                target, section_md + "\n\n---\n\n" + marker, 1
            )
        elif marker in content:
            new_content = content.replace(
                marker, section_md + "\n\n---\n\n" + marker, 1
            )
        else:
            sep = "\n\n" if content and not content.endswith("\n\n") else ""
            new_content = content.rstrip() + sep + section_md + "\n"

    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(new_content)


def main() -> None:
    """Point d'entree CLI."""
    parser = argparse.ArgumentParser(
        description="Update Root-Me section in README.md"
    )
    parser.add_argument(
        "-o", "--output", default="README.md", help="Path to README.md"
    )
    parser.add_argument(
        "--author-id",
        default=os.environ.get("ROOTME_AUTHOR_ID", DEFAULT_AUTHOR_ID),
        help="Root-Me author ID",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("ROOTME_API_KEY", ""),
        help="Root-Me API key (or set ROOTME_API_KEY env var)",
    )
    parser.add_argument(
        "--commit", action="store_true", help="Auto-commit git changes"
    )
    parser.add_argument(
        "--push", action="store_true", help="Push changes to remote"
    )
    args = parser.parse_args()

    if not args.api_key:
        print(
            "Error: ROOTME_API_KEY environment variable or --api-key is required.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"[*] Fetching Root-Me data for author {args.author_id}...")
    data = fetch_author(args.author_id, args.api_key)
    section_md = format_rootme_section(data, args.author_id)

    output_path = os.path.abspath(args.output)
    update_readme_section(output_path, section_md)
    print(f"[+] Root-Me section updated in: {output_path}")

    if args.commit or args.push:
        repo_dir = os.path.dirname(output_path)
        subprocess.run(["git", "-C", repo_dir, "add", output_path], check=True)
        diff_res = subprocess.run(
            ["git", "-C", repo_dir, "diff", "--cached", "--quiet"]
        )
        has_staged = diff_res.returncode != 0

        if has_staged:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            subprocess.run(
                [
                    "git",
                    "-C",
                    repo_dir,
                    "commit",
                    "-m",
                    f"chore(rootme): auto-update Root-Me stats ({now_str})",
                ],
                check=True,
            )
        else:
            print("[*] Root-Me section already up to date.")

        if args.push:
            status_proc = subprocess.run(
                ["git", "-C", repo_dir, "status", "-sb"],
                capture_output=True,
                text=True,
            )
            if "ahead" in status_proc.stdout or has_staged:
                subprocess.run(["git", "-C", repo_dir, "push"], check=True)
                print("[+] Push completed!")


if __name__ == "__main__":
    main()

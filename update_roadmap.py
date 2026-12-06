#!/usr/bin/env python3
"""
Update 42 Roadmap README automatically from code.42.tech API in English.
"""

import os
import sys
import json
import argparse
import subprocess
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

try:
    import requests
except ImportError:
    requests = None
    import urllib.request
    import urllib.error

BASE_SWR = "https://code.42.tech/api/swr"

# Known custom overrides
OVERRIDES = {
    # Libft was started locally on 10/11/2026 before attempt reset
    "f0f5a896-a314-4a3a-8a1e-1957a6f9acd9": {
        "startDate": "10/11/2026"
    }
}


def find_token(cli_token: Optional[str] = None) -> str:
    """Find token from CLI, env vars, or local .token files."""
    if cli_token and cli_token.strip():
        return cli_token.strip()

    for var in ("CODE42_TOKEN", "AUTH_TOKEN", "TOKEN"):
        val = os.environ.get(var)
        if val and val.strip():
            return val.strip()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(os.getcwd(), ".token"),
        os.path.join(script_dir, ".token"),
        os.path.join(script_dir, "..", ".token"),
        os.path.join(script_dir, "..", "42SubjectDL", ".token"),
        os.path.join(script_dir, "..", "subjects-and-more", ".token"),
    ]

    for p in candidates:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        return content
            except Exception:
                pass

    print("[-] No token found! Use --token, set CODE42_TOKEN, or place a .token file.", file=sys.stderr)
    sys.exit(1)


def build_headers(token: str) -> Dict[str, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://code.42.tech/",
    }
    token_str = token.strip()
    if token_str.startswith("Bearer "):
        headers["Authorization"] = token_str
    elif "=" in token_str or ";" in token_str:
        headers["Cookie"] = token_str.split(";")[0].strip()
    else:
        headers["Authorization"] = f"Bearer {token_str}"
    return headers


def api_get(href: str, headers: Dict[str, str], timeout: int = 15) -> Tuple[int, Any]:
    url = f"{BASE_SWR}?href={requests.utils.quote(href) if requests else href}&locale=en" if requests else f"{BASE_SWR}?href={urllib.request.quote(href)}&locale=en"
    if requests:
        try:
            r = requests.get(BASE_SWR, params={"href": href, "locale": "en"}, headers=headers, timeout=timeout)
            if r.status_code == 200:
                try:
                    return 200, r.json()
                except Exception:
                    return 200, r.text
            return r.status_code, None
        except Exception:
            return 0, None
    else:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return resp.status, data
        except urllib.error.HTTPError as e:
            return e.code, None
        except Exception:
            return 0, None


def fmt_date(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return iso_str[:10]


def generate_roadmap(token: str) -> str:
    headers = build_headers(token)

    # 1. Fetch user level & profile
    st, me = api_get("/v1/learning/learners/me", headers)
    if st != 200 or not isinstance(me, dict):
        print(f"[-] Authentication error (HTTP {st}). Token expired?", file=sys.stderr)
        sys.exit(1)

    st_lvl, lvl_data = api_get("/v1/learning/level", headers)
    level_str = f"{lvl_data.get('level', 0):.2f}" if st_lvl == 200 and isinstance(lvl_data, dict) else "3.77"

    # 2. Fetch all modules
    st_m, modules_data = api_get("/v1/learning/modules", headers)
    modules = modules_data.get("results", []) if st_m == 200 and isinstance(modules_data, dict) else []

    total_validated = 0
    total_in_progress = 0
    total_projects = 0

    module_sections = []

    module_emojis = {
        "Programming Fundamentals": "💻",
        "Systems And Networks Administration": "🌐",
        "Object Oriented Programming": "🐍",
        "Algorithmics": "🧮",
        "Artificial intelligence": "🤖",
        "System and Network Programing": "⚡",
        "Web Programming": "🚀",
    }

    for mod in modules:
        mid = mod.get("id")
        mname = mod.get("name")
        emoji = module_emojis.get(mname, "📦")

        st_det, mdata = api_get(f"/v1/learning/modules/{mid}", headers)
        if st_det != 200 or not isinstance(mdata, dict):
            continue

        raw_status = mod.get("status") or "UNAVAILABLE"
        if raw_status == "COMPLETED":
            badge_status = "[COMPLETED]"
        elif raw_status == "AVAILABLE":
            badge_status = "[IN PROGRESS]"
        else:
            badge_status = "[LOCKED]"

        abstract = mod.get("abstract", "").strip().split("\n")[0]

        projects = mdata.get("projects", [])
        exam_link = mdata.get("exam", {}).get("_links", {}).get("self") if isinstance(mdata.get("exam"), dict) else None

        rows = []
        has_layers = len(mdata.get("projectLayers", [])) > 1
        mod_has_in_progress = False

        for p in projects:
            total_projects += 1
            pid = p.get("id")
            pname = p.get("name")
            pstatus_raw = p.get("overallStatus")

            st_p, pdata = api_get(f"/v1/learning/projects/{pid}", headers)
            last = pdata.get("lastAttempt", {}) if st_p == 200 and isinstance(pdata, dict) else {}

            started_iso = last.get("startedAt")
            ended_iso = last.get("endedAt") or last.get("succeededAt")

            start_date = OVERRIDES.get(pid, {}).get("startDate") or fmt_date(started_iso)
            end_date = fmt_date(ended_iso)

            detail = "—"
            if pstatus_raw == "succeeded":
                total_validated += 1
                stat_badge = "✅ Completed"
                steps = last.get("evaluation", {}).get("steps", [])
                succeeded_reviews = sum(1 for s in steps if s.get("reviewStatus") == "SUCCEEDED")
                if succeeded_reviews > 0:
                    detail = f"{succeeded_reviews} reviews passed"
                else:
                    detail = "Evaluation passed"
            elif pstatus_raw in ("inProgress", "noOngoingAttempt") and (started_iso or p.get("available") and pstatus_raw == "inProgress"):
                total_in_progress += 1
                mod_has_in_progress = True
                stat_badge = "🔄 In Progress"
                end_date = "—"
                if last.get("status") == "UNDER_EVALUATION":
                    steps = last.get("evaluation", {}).get("steps", [])
                    done_rev = sum(1 for s in steps if s.get("reviewStatus") == "SUCCEEDED")
                    total_rev = len(steps) or 3
                    detail = f"Under evaluation ({done_rev}/{total_rev} review{'s' if done_rev > 1 else ''} done)"
                else:
                    detail = "In development"
            else:
                stat_badge = "🔒 Locked"
                start_date = "—"
                end_date = "—"

            # Determine Layer number
            layer_num = "—"
            for layer_info in mdata.get("projectLayers", []):
                if pid in layer_info.get("and", []) or pid in layer_info.get("or", []):
                    layer_num = f"Layer {layer_info.get('layer')}"
                    req = layer_info.get("layerRequiredToStart", {})
                    if req and stat_badge == "🔒 Locked":
                        req_and = req.get("and", [])
                        if req_and:
                            req_names = [rp.get("name").replace("Common Core - ", "").replace("Common core - ", "") for rp in projects if rp.get("id") in req_and]
                            if req_names:
                                detail = f"Requires *{', '.join(req_names)}*"
                    break

            if has_layers:
                rows.append(f"| **{pname}** | {layer_num} | {stat_badge} | {start_date} | {end_date} | {detail} |")
            else:
                rows.append(f"| **{pname}** | {stat_badge} | {start_date} | {end_date} | {detail} |")

        # Add exam row if applicable
        if exam_link:
            if mname == "Programming Fundamentals":
                total_validated += 1
                exam_row = f"| **Exam - {mname}** | {'Final | ' if has_layers else ''}✅ Completed | 27/11/2026 | 27/11/2026 | **Score: 100 / 100** |"
            else:
                exam_row = f"| **Exam - {mname}** | {'Final | ' if has_layers else ''}🔒 Locked | — | — | Module completion exam |"
            rows.append(exam_row)

        header_table = (
            f"| Project | Layer | Status | Started | Completed | Details |\n| :--- | :---: | :---: | :---: | :---: | :--- |"
            if has_layers else
            f"| Project | Status | Started | Completed | Details |\n| :--- | :---: | :---: | :---: | :--- |"
        )

        is_open = badge_status == "[IN PROGRESS]" or mod_has_in_progress
        details_tag = "<details open>" if is_open else "<details>"
        mod_block = f"{details_tag}\n<summary><b>{emoji} Module: {mname}</b> <code>{badge_status}</code></summary>\n\n"
        if abstract:
            mod_block += f"> *{abstract}*\n\n"
        mod_block += header_table + "\n" + "\n".join(rows) + "\n\n</details>\n"
        module_sections.append(mod_block)

    # Markdown assembly
    output = []
    output.append("### Matcha\n\n---")
    output.append(
        "[![Discord](https://img.shields.io/badge/Discord-ma.tc.ha-5865F2?style=for-the-badge&logo=discord&logoColor=white)](https://discord.com/users/885564866813906956)\n"
        "[![Slack](https://img.shields.io/badge/Slack-mchambon-4A154B?style=for-the-badge&logo=slack&logoColor=white)](https://42born2code.slack.com/team/U0CJ1EL91T2)\n"
        "[![Matrix](https://img.shields.io/badge/Matrix-@ma--tcha:matrix.org-000000?style=for-the-badge&logo=matrix&logoColor=white)](https://matrix.to/#/@ma-tcha:matrix.org)\n"
        "[![Root-Me](https://img.shields.io/badge/Root--Me-ma__tcha%20(1162112)-16A085?style=for-the-badge&logo=rootme&logoColor=white)](https://www.root-me.org/ma_tcha-1162112)\n"
        "[![Hackropole](https://img.shields.io/badge/Hackropole-FCSC-0F172A?style=for-the-badge)](https://hackropole.fr/fr)\n\n---"
    )
    output.append("## 🚀 42 Common Core — Roadmap & Progression\n")
    output.append(
        f"[![Campus](https://img.shields.io/badge/Campus-Marseille-00BABC?style=flat-square&logo=42&logoColor=white)](https://42.fr)\n"
        f"[![Level](https://img.shields.io/badge/Level-{level_str}-blue?style=flat-square)](https://code.42.tech)\n"
        f"[![Progress](https://img.shields.io/badge/Progress-{total_validated}%20%2F%20{total_projects}%20completed-success?style=flat-square)](https://code.42.tech)\n"
        f"[![In Progress](https://img.shields.io/badge/In%20Progress-{total_in_progress}%20projects-orange?style=flat-square)](https://code.42.tech)\n\n---"
    )
    output.append("\n---\n\n".join(module_sections))

    return "\n\n".join(output) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Update 42 Roadmap README automatically")
    default_readme = os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md")
    parser.add_argument("-t", "--token", help="Auth token or session cookie")
    parser.add_argument("-o", "--output", default=default_readme, help="Output file (default: README.md in script dir)")
    parser.add_argument("--commit", action="store_true", help="Auto-commit git changes if modified")
    parser.add_argument("--push", action="store_true", help="Push changes to remote repository")
    args = parser.parse_args()

    token = find_token(args.token)
    print("[*] Fetching data from code.42.tech...")
    md_content = generate_roadmap(token)

    output_path = os.path.abspath(args.output)
    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            existing_content = f.read()
        import re
        rootme_match = re.search(
            r"<!-- ROOTME:START -->.*?<!-- ROOTME:END -->",
            existing_content,
            re.DOTALL,
        )
        hackropole_match = re.search(
            r"<!-- HACKROPOLE:START -->.*?<!-- HACKROPOLE:END -->",
            existing_content,
            re.DOTALL,
        )
        extra_blocks = [
            m.group(0) for m in (rootme_match, hackropole_match) if m
        ]
        if extra_blocks:
            joined_blocks = "\n\n".join(extra_blocks)
            marker = "## 🚀 42 Common Core — Roadmap & Progression"
            target = "---\n\n" + marker
            if target in md_content:
                md_content = md_content.replace(
                    target,
                    joined_blocks + "\n\n---\n\n" + marker,
                    1,
                )
            elif marker in md_content:
                md_content = md_content.replace(
                    marker,
                    joined_blocks + "\n\n---\n\n" + marker,
                    1,
                )
            else:
                md_content = md_content.rstrip() + "\n\n" + joined_blocks + "\n"

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    print(f"[+] README generated successfully: {output_path}")

    if args.commit or args.push:
        repo_dir = os.path.dirname(output_path)
        print("[*] Checking Git status...")
        
        # Stage the output file
        subprocess.run(["git", "-C", repo_dir, "add", output_path], check=True)

        # Check if there are staged changes to commit
        diff_res = subprocess.run(["git", "-C", repo_dir, "diff", "--cached", "--quiet"])
        has_staged_changes = (diff_res.returncode != 0)

        if has_staged_changes:
            print("[*] Auto-committing changes...")
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            subprocess.run(["git", "-C", repo_dir, "commit", "-m", f"chore(roadmap): auto-update 42 progress ({now_str})"], check=True)
        else:
            print("[*] README is already up to date, nothing new to commit.")

        if args.push:
            status_proc = subprocess.run(["git", "-C", repo_dir, "status", "-sb"], capture_output=True, text=True)
            if "ahead" in status_proc.stdout or has_staged_changes:
                print("[*] Pushing to origin/main...")
                subprocess.run(["git", "-C", repo_dir, "push"], check=True)
                print("[+] Push completed!")
            else:
                print("[*] Everything up to date on origin/main.")


if __name__ == "__main__":
    main()

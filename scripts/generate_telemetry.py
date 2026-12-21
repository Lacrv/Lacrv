from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path

USERNAME = os.environ.get("PROFILE_USERNAME", "Lacrv").strip()
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUTPUT_PATH = Path(os.environ.get("TELEMETRY_OUTPUT", "assets/telemetry.svg"))

LANG_COLORS = {
    "Python": "#C9322C",
    "Shell": "#8D96A0",
    "C": "#6E7681",
    "C++": "#5C6570",
    "HTML": "#484F58",
    "JavaScript": "#9DA7B3",
    "TypeScript": "#B4BCC6",
    "Rust": "#A0463E",
    "Go": "#7D8590",
}
FALLBACK_COLORS = ["#C9322C", "#8D96A0", "#6E7681", "#484F58", "#30363D"]


def api_get(url: str) -> object | None:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-telemetry-bot",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"[warn] request failed for {url}: {exc}", file=sys.stderr)
        return None


def collect_metrics(username: str) -> dict:
    user = api_get(f"https://api.github.com/users/{username}") or {}
    repos = api_get(f"https://api.github.com/users/{username}/repos?per_page=100&type=owner") or []
    events = api_get(f"https://api.github.com/users/{username}/events/public?per_page=100") or []

    public_repos = int(user.get("public_repos", len(repos)))
    followers = int(user.get("followers", 0))
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in repos if isinstance(r, dict))

    recent_pushes = 0
    for ev in events:
        if isinstance(ev, dict) and ev.get("type") == "PushEvent":
            recent_pushes += len(ev.get("payload", {}).get("commits", [])) or 1

    lang_bytes: dict[str, int] = {}
    for repo in repos:
        if not isinstance(repo, dict) or repo.get("fork"):
            continue
        if str(repo.get("name", "")).lower() == username.lower():
            continue
        lang_url = repo.get("languages_url")
        if not isinstance(lang_url, str):
            continue
        data = api_get(lang_url)
        if isinstance(data, dict):
            for lang, size in data.items():
                if isinstance(size, int) and size > 0:
                    lang_bytes[lang] = lang_bytes.get(lang, 0) + size

    top_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return {
        "username": username,
        "public_repos": public_repos,
        "total_stars": total_stars,
        "followers": followers,
        "recent_pushes": recent_pushes,
        "top_langs": top_langs,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def render_svg(data: dict) -> str:
    width = 1200
    height = 176
    kpis = [
        ("Public repos", str(data["public_repos"])),
        ("Stars", str(data["total_stars"])),
        ("Recent commits", str(data["recent_pushes"])),
        ("Followers", str(data["followers"])),
    ]

    kpi_svg = []
    col_w = 288
    for idx, (label, value) in enumerate(kpis):
        x = 24 + idx * col_w
        divider = (
            f'<line x1="{x}" y1="64" x2="{x}" y2="112" stroke="#E6EDF3" stroke-opacity="0.08" stroke-width="1"/>'
            if idx > 0
            else ""
        )
        pad_x = 28 if idx > 0 else 0
        kpi_svg.append(
            f"{divider}"
            f'<g transform="translate({x + pad_x},62)">'
            f'<text x="0" y="12" font-family="\'Segoe UI\',-apple-system,sans-serif" '
            f'font-size="13" font-weight="400" fill="#8D96A0">{escape(label)}</text>'
            f'<text x="0" y="48" font-family="\'Cascadia Code\',Consolas,monospace" '
            f'font-size="32" font-weight="500" fill="#E6EDF3">{escape(value)}</text>'
            f"</g>"
        )

    bar_x = 24
    bar_y = 132
    bar_w = 1152
    bar_h = 4
    top_langs: list[tuple[str, int]] = data["top_langs"]
    total_bytes = sum(size for _, size in top_langs)

    bar_svg = [
        f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="2" fill="#1C2128"/>'
    ]
    legend_svg = []

    if total_bytes > 0:
        cur_x = float(bar_x)
        legend_x = bar_x
        for idx, (lang, size) in enumerate(top_langs):
            pct = size / total_bytes
            seg_w = bar_w * pct if idx < len(top_langs) - 1 else (bar_x + bar_w) - cur_x
            color = LANG_COLORS.get(lang, FALLBACK_COLORS[idx % len(FALLBACK_COLORS)])
            bar_svg.append(
                f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 2.0):.2f}" '
                f'height="{bar_h}" fill="{color}"/>'
            )
            cur_x += seg_w
            legend_svg.append(
                f'<g transform="translate({legend_x},152)">'
                f'<circle cx="4" cy="5" r="3" fill="{color}"/>'
                f'<text x="14" y="9" font-family="\'Cascadia Code\',Consolas,monospace" '
                f'font-size="11.5" fill="#9DA7B3">{escape(lang)} '
                f'<tspan fill="#5C6570">{pct * 100:.1f}%</tspan></text>'
                f"</g>"
            )
            legend_x += max(132, len(lang) * 9 + 76)
    else:
        legend_svg.append(
            f'<text x="{bar_x}" y="160" font-family="\'Cascadia Code\',Consolas,monospace" '
            'font-size="11.5" fill="#5C6570">No public code repositories yet</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="GitHub activity for {escape(data['username'])}">
  <rect width="{width}" height="{height}" fill="#0D1117"/>
  <rect x="24" y="20" width="14" height="2" fill="#C9322C"/>
  <text x="48" y="25" font-family="'Segoe UI',-apple-system,sans-serif" font-size="16" font-weight="500" fill="#E6EDF3">Activity</text>
  <text x="1176" y="25" text-anchor="end" font-family="'Cascadia Code',Consolas,monospace" font-size="12" fill="#7D8590">Updated {escape(data['updated'])}</text>
  <line x1="24" y1="42" x2="1176" y2="42" stroke="#E6EDF3" stroke-opacity="0.08" stroke-width="1"/>
  {"".join(kpi_svg)}
  {"".join(bar_svg)}
  {"".join(legend_svg)}
  <text x="1176" y="160" text-anchor="end" font-family="'Cascadia Code',Consolas,monospace" font-size="11" fill="#5C6570">GitHub Actions</text>
</svg>
"""


def main() -> int:
    data = collect_metrics(USERNAME)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render_svg(data), encoding="utf-8")
    print(f"[ok] wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

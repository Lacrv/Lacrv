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
    "Python": "#D91E18",
    "Shell": "#991B1B",
    "C": "#BDBDBD",
    "C++": "#8A8A8A",
    "HTML": "#6E6E6E",
    "JavaScript": "#A0A0A0",
    "TypeScript": "#D4D4D4",
    "Rust": "#B91C1C",
    "Go": "#7D7D7D",
}
FALLBACK_COLORS = ["#D91E18", "#991B1B", "#BDBDBD", "#7D7D7D", "#4A4A4A"]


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
    height = 178
    kpis = [
        ("PUBLIC REPOS", str(data["public_repos"])),
        ("STARS", str(data["total_stars"])),
        ("RECENT COMMITS", str(data["recent_pushes"])),
        ("FOLLOWERS", str(data["followers"])),
    ]

    kpi_svg = []
    col_w = 280
    start_x = 40
    for idx, (label, value) in enumerate(kpis):
        x = start_x + idx * col_w
        divider = (
            f'<line x1="{x}" y1="62" x2="{x}" y2="112" stroke="#242424" stroke-width="1"/>'
            if idx > 0
            else ""
        )
        accent_color = "#D91E18" if idx in (0, 2) else "#8A8A8A"
        kpi_svg.append(
            f"{divider}"
            f'<g transform="translate({x + (28 if idx > 0 else 0)},60)">'
            f'<text x="0" y="12" font-family="\'Cascadia Code\',Consolas,monospace" '
            f'font-size="10.5" font-weight="700" letter-spacing="2.2" fill="{accent_color}">{escape(label)}</text>'
            f'<text x="0" y="49" font-family="\'Bahnschrift\',\'Segoe UI\',sans-serif" '
            f'font-size="36" font-weight="700" fill="#F0F0F0">{escape(value)}</text>'
            f"</g>"
        )

    bar_x = 40
    bar_y = 132
    bar_w = 1120
    bar_h = 4
    top_langs: list[tuple[str, int]] = data["top_langs"]
    total_bytes = sum(size for _, size in top_langs)

    bar_svg = [
        f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" fill="#1A1A1A"/>'
    ]
    legend_svg = []

    if total_bytes > 0:
        cur_x = float(bar_x)
        legend_x = 40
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
                f'<g transform="translate({legend_x},150)">'
                f'<rect width="7" height="7" y="1" fill="{color}"/>'
                f'<text x="14" y="9" font-family="\'Cascadia Code\',Consolas,monospace" '
                f'font-size="11" fill="#CFCFCF">{escape(lang)} '
                f'<tspan fill="#7D7D7D">{pct * 100:.1f}%</tspan></text>'
                f"</g>"
            )
            legend_x += max(140, len(lang) * 10 + 82)
    else:
        legend_svg.append(
            '<text x="40" y="159" font-family="\'Cascadia Code\',Consolas,monospace" '
            'font-size="10.5" letter-spacing="1.4" fill="#666666">NO PUBLIC CODE REPOS YET // READY FOR DEPLOY</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="fsociety telemetry {escape(data['username'])}">
  <defs>
    <pattern id="crt" width="4" height="3" patternUnits="userSpaceOnUse">
      <rect width="4" height="1" fill="#FFFFFF" opacity="0.018"/>
    </pattern>
    <linearGradient id="topRule" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#D91E18"/>
      <stop offset="30%" stop-color="#1E1E1E"/>
      <stop offset="100%" stop-color="#1E1E1E"/>
    </linearGradient>
  </defs>
  <rect width="{width}" height="{height}" fill="#060606"/>
  <rect width="{width}" height="{height}" fill="url(#crt)"/>
  <line x1="0" y1="0.5" x2="{width}" y2="0.5" stroke="url(#topRule)" stroke-width="1"/>
  <line x1="0" y1="{height - 0.5}" x2="{width}" y2="{height - 0.5}" stroke="#1E1E1E" stroke-width="1"/>
  <rect x="40" y="25" width="18" height="3" fill="#D91E18"/>
  <text x="68" y="30" font-family="'Cascadia Code',Consolas,monospace" font-size="11.5" font-weight="700" letter-spacing="3" fill="#EAEAEA">FSOCIETY // TELEMETRY @{escape(data['username'].upper())}</text>
  <text x="1160" y="30" text-anchor="end" font-family="'Cascadia Code',Consolas,monospace" font-size="10.5" letter-spacing="2" fill="#666666">UPDATED {escape(data['updated'])}</text>
  <line x1="40" y1="45" x2="1160" y2="45" stroke="#1C1C1C" stroke-width="1"/>
  {"".join(kpi_svg)}
  {"".join(bar_svg)}
  {"".join(legend_svg)}
  <text x="1160" y="159" text-anchor="end" font-family="'Cascadia Code',Consolas,monospace" font-size="10" letter-spacing="1.6" fill="#525252">AUTO // GITHUB ACTIONS</text>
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

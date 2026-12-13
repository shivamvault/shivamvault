"""
Generates custom, watermark-free SVG components for @shivamvault's GitHub Profile README:
  1. assets/hero.svg           - Editorial dark + acid-lime hero banner with full-color portrait & animated ticker
  2. assets/wrapped.svg        - Compact 6-slide animated "2026 on GitHub" story card
  3. assets/continue-{1..4}.svg - 4 clickable Netflix-style "Continue building" project cards
  4. assets/activity.svg       - 90-day glowing spline contribution activity graph
  5. assets/city.svg           - 3D isometric Contribution City skyline

Supports live GitHub GraphQL (when GITHUB_TOKEN is set in Actions) with automatic
public REST + contributions HTML fallback so it runs anywhere without configuration.
"""

from __future__ import annotations

import base64
import datetime as dt
import html as html_lib
import json
import math
import os
import re
import urllib.request
from pathlib import Path
from typing import Any

USERNAME = os.environ.get("GITHUB_USERNAME", "shivamvault")
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Data Fetching (GraphQL primary, Public HTML/REST fallback)
# ---------------------------------------------------------------------------

def _http_get(url: str, headers: dict[str, str] | None = None) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "shivamvault-profile-generator/1.0",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _fetch_graphql(token: str) -> dict[str, Any] | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        name
        login
        avatarUrl
        repositories(first: 20, ownerAffiliations: OWNER, orderBy: {field: PUSHED_AT, direction: DESC}, privacy: PUBLIC) {
          nodes {
            name
            description
            stargazerCount
            pushedAt
            url
            primaryLanguage { name color }
          }
        }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "shivamvault-profile-generator/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("data", {}).get("user")
    except Exception as exc:
        print(f"GraphQL fallback triggered: {exc}")
        return None


def _fetch_public_fallback() -> dict[str, Any]:
    user_json = json.loads(_http_get(f"https://api.github.com/users/{USERNAME}"))
    repos_json = json.loads(_http_get(f"https://api.github.com/users/{USERNAME}/repos?sort=pushed&per_page=20"))
    contrib_html = _http_get(f"https://github.com/users/{USERNAME}/contributions")

    # Parse day cells: date + level
    # GitHub renders <td ... data-date="YYYY-MM-DD" ... data-level="0..4" ...>
    # followed by <tool-tip ...>N contributions on Month Day.</tool-tip>
    day_matches = re.findall(
        r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"',
        contrib_html,
    )
    tip_matches = re.findall(
        r'>(\d+|No)\s+contributions?\s+on\s+([A-Za-z]+\s+\d+)',
        contrib_html,
    )

    days: list[dict[str, Any]] = []
    for idx, (date_str, level_str) in enumerate(day_matches):
        count = 0
        if idx < len(tip_matches):
            raw_count = tip_matches[idx][0]
            count = 0 if raw_count == "No" else int(raw_count)
        days.append({
            "date": date_str,
            "contributionCount": count,
            "level": int(level_str),
        })

    # Sort chronologically and group into weeks of 7
    days.sort(key=lambda d: d["date"])
    total_match = re.search(r'([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year', contrib_html)
    total = int(total_match.group(1).replace(",", "")) if total_match else sum(d["contributionCount"] for d in days)

    weeks: list[dict[str, Any]] = []
    for i in range(0, len(days), 7):
        weeks.append({"contributionDays": days[i : i + 7]})

    lang_colors = {
        "TypeScript": "#3178C6",
        "JavaScript": "#F7DF1E",
        "Python": "#3572A5",
        "HTML": "#E34C26",
        "CSS": "#563D7C",
    }

    repos = []
    for r in repos_json:
        if r.get("fork"):
            continue
        lang = r.get("language")
        repos.append({
            "name": r["name"],
            "description": r.get("description") or "",
            "stargazerCount": r.get("stargazers_count", 0),
            "pushedAt": r.get("pushed_at", ""),
            "url": r.get("html_url", f"https://github.com/{USERNAME}/{r['name']}"),
            "primaryLanguage": {"name": lang, "color": lang_colors.get(lang, "#94A3B8")} if lang else None,
        })

    return {
        "name": user_json.get("name") or USERNAME,
        "login": USERNAME,
        "avatarUrl": user_json.get("avatar_url"),
        "repositories": {"nodes": repos},
        "contributionsCollection": {
            "contributionCalendar": {
                "totalContributions": total,
                "weeks": weeks,
            }
        },
    }


def load_profile_data() -> dict[str, Any]:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    data = _fetch_graphql(token) if token else None
    if not data:
        data = _fetch_public_fallback()

    # Ensure local avatar exists & encode as base64 for GitHub CSP compatibility
    avatar_path = ASSETS / "avatar.jpg"
    if not avatar_path.exists() and data.get("avatarUrl"):
        urllib.request.urlretrieve(data["avatarUrl"], avatar_path)

    avatar_b64 = ""
    if avatar_path.exists():
        avatar_b64 = base64.b64encode(avatar_path.read_bytes()).decode("ascii")

    hero_photo_path = ASSETS / "hero-photo.jpg"
    hero_photo_b64 = (
        base64.b64encode(hero_photo_path.read_bytes()).decode("ascii")
        if hero_photo_path.exists()
        else avatar_b64
    )

    weeks = data["contributionsCollection"]["contributionCalendar"]["weeks"]
    all_days = [d for w in weeks for d in w["contributionDays"]]
    all_days.sort(key=lambda d: d["date"])

    total_contribs = data["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    active_days = sum(1 for d in all_days if d["contributionCount"] > 0)

    busiest = max(all_days, key=lambda d: d["contributionCount"], default={"date": "2026-01-01", "contributionCount": 0})

    # Longest & current streak
    longest_streak = 0
    longest_end = ""
    running = 0
    for d in all_days:
        if d["contributionCount"] > 0:
            running += 1
            if running >= longest_streak:
                longest_streak = running
                longest_end = d["date"]
        else:
            running = 0

    current_streak = 0
    for d in reversed(all_days):
        if d["contributionCount"] > 0:
            current_streak += 1
        elif current_streak > 0:
            break

    # Busiest weekday (e.g. Thursdays)
    weekday_totals: dict[int, int] = {i: 0 for i in range(7)}
    for d in all_days:
        try:
            wd = dt.date.fromisoformat(d["date"]).weekday()
            weekday_totals[wd] += d["contributionCount"]
        except Exception:
            pass
    best_wd = max(weekday_totals, key=lambda k: weekday_totals[k])
    wd_names = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]
    wd_singular = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    # Top language across owned repos
    lang_counts: dict[str, int] = {}
    repos = data["repositories"]["nodes"]
    for r in repos:
        pl = r.get("primaryLanguage")
        if pl and pl.get("name"):
            lang_counts[pl["name"]] = lang_counts.get(pl["name"], 0) + 1
    top_lang = max(lang_counts, key=lambda k: lang_counts[k], default="TypeScript")

    # Most starred repo (tie-breaker: most recently pushed)
    top_starred = max(
        repos,
        key=lambda r: (r.get("stargazerCount", 0), r.get("pushedAt", "")),
        default={"name": "OCDEC_LIFE", "stargazerCount": 0, "primaryLanguage": {"name": "TypeScript"}},
    )

    return {
        "name": (data.get("name") or "Shivam Ch").upper(),
        "login": USERNAME,
        "avatar_b64": avatar_b64,
        "hero_photo_b64": hero_photo_b64,
        "total_contribs": total_contribs,
        "active_days": active_days,
        "busiest_date": busiest["date"],
        "busiest_count": busiest["contributionCount"],
        "busiest_weekday_plural": wd_names[best_wd],
        "busiest_weekday_singular": wd_singular[best_wd],
        "busiest_weekday_count": weekday_totals[best_wd],
        "longest_streak": longest_streak,
        "longest_end": longest_end,
        "current_streak": current_streak,
        "top_lang": top_lang,
        "lang_counts": lang_counts,
        "top_starred": top_starred,
        "repos": repos,
        "weeks": weeks,
        "days": all_days,
    }


def _fmt_date(iso_date: str) -> str:
    try:
        d = dt.date.fromisoformat(iso_date[:10])
        return d.strftime("%b %d").replace(" 0", " ")
    except Exception:
        return iso_date


def _relative_time(iso_ts: str) -> str:
    if not iso_ts:
        return "recently"
    try:
        pushed = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        now = dt.datetime.now(dt.timezone.utc)
        diff = now - pushed
        days = diff.days
        if days <= 0:
            return "updated today"
        if days == 1:
            return "updated 1d ago"
        if days < 30:
            return f"updated {days}d ago"
        months = days // 30
        return f"updated {months}mo ago"
    except Exception:
        return "updated recently"


def _esc(text: str) -> str:
    return html_lib.escape(text, quote=True)


# ---------------------------------------------------------------------------
# 0. Top Multilingual Welcome Bar (Date/Day Left · 14-Lang Center · Time Right)
# ---------------------------------------------------------------------------

def render_welcome() -> str:
    W, H = 900, 74
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    now_ist = dt.datetime.now(ist)
    date_day_str = now_ist.strftime("%a · %b %d, %Y").upper()
    time_str = now_ist.strftime("%I:%M %p IST").lstrip("0")
    clock_x = W - 36 - len(time_str) * 9.5 - 24

    greetings = [
        ("Welcome",  "#0B0F19", "#1E1B4B"),
        ("नमस्ते",    "#2A1205", "#5C200B"),
        ("Ciao",     "#06281E", "#0F4C4D"),
        ("Bonjour",  "#09152B", "#1E3A8A"),
        ("Hola",     "#2D0A18", "#6B1D45"),
        ("こんにちは", "#230C2B", "#5B21B6"),
        ("안녕하세요", "#071E2E", "#0E5A75"),
        ("Hallo",    "#111827", "#334155"),
        ("Olá",      "#072617", "#155E34"),
        ("Merhaba",  "#2E0B0B", "#8C2D12"),
        ("Привет",   "#091326", "#1D4ED8"),
        ("مرحبا",    "#261A06", "#5C3808"),
        ("Salve",    "#1E0B36", "#4F46E5"),
        ("Sawubona", "#2B1108", "#7C2D12"),
    ]
    n = len(greetings)
    slot = 2.8  # seconds per greeting
    total_dur = n * slot  # 39.2s
    fade_pct = (0.7 / total_dur) * 100  # 0.7s silky cross-fade

    c1_vals = ";".join(g[1] for g in greetings) + ";" + greetings[0][1]
    c2_vals = ";".join(g[2] for g in greetings) + ";" + greetings[0][2]

    styles = []
    texts = []
    for i, (word, _, _) in enumerate(greetings):
        t0 = (i / n) * 100
        t_in = t0 + fade_pct
        t_hold = ((i + 1) / n) * 100 - fade_pct * 0.4
        t_out = ((i + 1) / n) * 100 + fade_pct * 0.6
        if i == 0:
            kf = (
                f"@keyframes g{i} {{ "
                f"0%,{t_hold:.2f}%{{opacity:1;transform:translateY(0)}} "
                f"{t_out:.2f}%{{opacity:0;transform:translateY(-6px)}} "
                f"{100 - fade_pct:.2f}%{{opacity:0;transform:translateY(6px)}} "
                f"100%{{opacity:1;transform:translateY(0)}} }}"
            )
        else:
            kf = (
                f"@keyframes g{i} {{ "
                f"0%,{max(0, t0 - fade_pct * 0.4):.2f}%{{opacity:0;transform:translateY(6px)}} "
                f"{t_in:.2f}%,{t_hold:.2f}%{{opacity:1;transform:translateY(0)}} "
                f"{min(100, t_out):.2f}%,100%{{opacity:0;transform:translateY(-6px)}} }}"
            )
        styles.append(f".g{i} {{ opacity: 0; animation: g{i} {total_dur:.1f}s cubic-bezier(0.4, 0, 0.2, 1) infinite; will-change: opacity, transform; }}")
        styles.append(kf)
        texts.append(
            f'<text x="{W / 2}" y="45" text-anchor="middle" class="g{i}" '
            f'fill="url(#whiteGrad)" font-family="\'Georgia\', \'Palatino Linotype\', \'Book Antiqua\', \'Noto Sans Devanagari\', serif" '
            f'font-size="29" font-style="italic" font-weight="600" letter-spacing="0.8">{_esc(word)}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <style>
    {"".join(styles)}
  </style>
  <defs>
    <linearGradient id="welBg" x1="0" y1="0" x2="1" y2="0.4">
      <stop offset="0%" stop-color="{greetings[0][1]}">
        <animate attributeName="stop-color" values="{c1_vals}" dur="{total_dur:.1f}s" begin="0s" repeatCount="indefinite"/>
      </stop>
      <stop offset="100%" stop-color="{greetings[0][2]}">
        <animate attributeName="stop-color" values="{c2_vals}" dur="{total_dur:.1f}s" begin="0s" repeatCount="indefinite"/>
      </stop>
    </linearGradient>
    <linearGradient id="whiteGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="55%" stop-color="#E4E4E7"/>
      <stop offset="100%" stop-color="#9CA3AF"/>
    </linearGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="16" fill="url(#welBg)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.16"/>

  <!-- Subtle floating sparkle doodles -->
  <g fill="#FFFFFF" fill-opacity="0.22">
    <text x="235" y="22" font-size="10">✦<animate attributeName="opacity" values="0.15;0.55;0.15" dur="4s" repeatCount="indefinite"/></text>
    <text x="665" y="60" font-size="9">✦<animate attributeName="opacity" values="0.2;0.6;0.2" dur="3.4s" begin="1s" repeatCount="indefinite"/></text>
    <circle cx="275" cy="56" r="1.5"><animate attributeName="opacity" values="0.1;0.45;0.1" dur="5s" repeatCount="indefinite"/></circle>
    <circle cx="625" cy="18" r="1.5"><animate attributeName="opacity" values="0.1;0.45;0.1" dur="4.5s" begin="0.8s" repeatCount="indefinite"/></circle>
  </g>

  <!-- Left: Calendar Icon + Date & Day (aligned to x=36) -->
  <g transform="translate(36, 28)">
    <rect x="1" y="2.5" width="14" height="12.5" rx="2.5" fill="none" stroke="#E4E4E7" stroke-width="1.5"/>
    <line x1="1" y1="6.5" x2="15" y2="6.5" stroke="#C8FF00" stroke-width="1.5"/>
    <line x1="5" y1="0.8" x2="5" y2="3.8" stroke="#C8FF00" stroke-width="1.5" stroke-linecap="round"/>
    <line x1="11" y1="0.8" x2="11" y2="3.8" stroke="#C8FF00" stroke-width="1.5" stroke-linecap="round"/>
  </g>
  <text x="60" y="42" fill="#E4E4E7" font-family="'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="1.4">{_esc(date_day_str)}</text>

  <!-- Center: 14-Language Gradient Greeting -->
  {"".join(texts)}

  <!-- Right: Clock Icon + Time (IST) (aligned to W-36) -->
  <g transform="translate({clock_x:.1f}, 29)">
    <circle cx="8" cy="8" r="6.8" fill="none" stroke="#E4E4E7" stroke-width="1.5"/>
    <polyline points="8,4.2 8,8.2 10.8,9.8" fill="none" stroke="#C8FF00" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
  <text x="{W - 36}" y="42" text-anchor="end" fill="#E4E4E7" font-family="'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="1.4">{_esc(time_str)}</text>
</svg>'''


# ---------------------------------------------------------------------------
# 1. Hero Banner (Editorial Dark + Acid Lime + Full-Color Portrait + Ticker)
# ---------------------------------------------------------------------------

def render_hero(p: dict[str, Any]) -> str:
    W, H = 900, 375
    lime = "#C8FF00"

    avatar_tag = ""
    photo_b64 = p.get("hero_photo_b64") or p.get("avatar_b64")
    if photo_b64:
        avatar_tag = f'''
  <g clip-path="url(#heroClip)">
    <image href="data:image/jpeg;base64,{photo_b64}" x="430" y="0" width="470" height="{H}" preserveAspectRatio="xMidYMid slice"/>
    <!-- Smooth left, top & bottom fades into dark editorial canvas -->
    <rect x="420" y="0" width="240" height="{H}" fill="url(#fadeLeft)"/>
    <rect x="420" y="0" width="480" height="68" fill="url(#fadeTop)"/>
    <rect x="420" y="{H - 125}" width="480" height="125" fill="url(#fadeBottom)"/>
    <rect x="430" y="0" width="470" height="{H}" fill="url(#vignetteRight)" opacity="0.5"/>
  </g>'''

    # 4 Role Pills (Developer, Designer, AI Explorer, Builder) — balanced padding
    pills = [
        (36,  112, "#C8FF00", "Developer",
         '<path d="M5.5 5L2 8l3.5 3M10.5 5L14 8l-3.5 3M9 3.5l-2 9" fill="none" stroke="#C8FF00" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'),
        (158, 104, "#A855F7", "Designer",
         '<path d="M8 2.5L14 5.8 8 9 2 5.8 8 2.5zM2 8.5L8 11.7 14 8.5M2 11.2L8 14.4 14 11.2" fill="none" stroke="#C084FC" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'),
        (272, 116, "#38BDF8", "AI Explorer",
         '<rect x="4.5" y="4.5" width="7" height="7" rx="1.2" fill="none" stroke="#38BDF8" stroke-width="1.4"/><path d="M6.5 2v2.5M9.5 2v2.5M6.5 11.5V14M9.5 11.5V14M2 6.5h2.5M2 9.5h2.5M11.5 6.5H14M11.5 9.5H14" stroke="#38BDF8" stroke-width="1.3" stroke-linecap="round"/>'),
        (398, 96,  "#F59E0B", "Builder",
         '<path d="M9.5 2.5c2.2 0 4 1.8 4 4 0 2.5-2.5 5-5 6.5l-2.5-2.5C7.5 8 10 5.5 9.5 2.5z" fill="none" stroke="#FBBF24" stroke-width="1.4" stroke-linejoin="round"/><path d="M5.5 10.5L3.5 12.5M7 6.5h.1" stroke="#FBBF24" stroke-width="1.6" stroke-linecap="round"/>'),
    ]
    pills_svg = []
    for px, pw, pcol, plabel, picon in pills:
        pills_svg.append(
            f'<g>'
            f'<rect x="{px}" y="302" width="{pw}" height="30" rx="15" fill="#141419" fill-opacity="0.92" stroke="{pcol}" stroke-opacity="0.55" stroke-width="1.1"/>'
            f'<g transform="translate({px + 12}, 309)">{picon}</g>'
            f'<text x="{px + 34}" y="321" fill="#F4F4F5" font-family="\'Segoe UI\', system-ui, sans-serif" font-size="12" font-weight="600">{plabel}</text>'
            f'</g>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <clipPath id="heroClip">
      <rect x="0" y="0" width="{W}" height="{H}" rx="16"/>
    </clipPath>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B0B0D"/>
      <stop offset="60%" stop-color="#101013"/>
      <stop offset="100%" stop-color="#09090B"/>
    </linearGradient>
    <linearGradient id="fadeLeft" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#0B0B0D" stop-opacity="1"/>
      <stop offset="38%" stop-color="#0B0B0D" stop-opacity="0.88"/>
      <stop offset="78%" stop-color="#0B0B0D" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="fadeTop" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B0B0D" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="fadeBottom" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B0B0D" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="vignetteRight" x1="0" y1="0" x2="1" y2="0">
      <stop offset="72%" stop-color="#0B0B0D" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0.8"/>
    </linearGradient>
    <radialGradient id="heroLimeAura" cx="0.25" cy="0.45" r="0.42">
      <stop offset="0%" stop-color="#C8FF00" stop-opacity="0.09"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0"/>
    </radialGradient>
    <pattern id="heroDots" x="0" y="0" width="24" height="24" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="#FFFFFF" fill-opacity="0.05"/>
    </pattern>
  </defs>

  <g clip-path="url(#heroClip)">
    <rect width="{W}" height="{H}" fill="url(#bgGrad)"/>
    <rect width="460" height="{H}" fill="url(#heroDots)"/>
    <rect width="520" height="{H}" fill="url(#heroLimeAura)"/>

    <!-- Full-color blended portrait on right (full height, behind top bar) -->
    {avatar_tag}

    <!-- Subtle editorial top bar -->
    <line x1="36" y1="42" x2="{W - 36}" y2="42" stroke="#FFFFFF" stroke-opacity="0.14" stroke-width="1"/>
    <text x="36" y="27" fill="#D4D4D8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">@SHIVAMVAULT</text>
    <text x="450" y="27" text-anchor="middle" fill="#A1A1AA" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">(PORTFOLIO)</text>
    <text x="{W - 36}" y="27" text-anchor="end" fill="#D4D4D8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">BASED IN LUCKNOW</text>

    <!-- Left Editorial Typography -->
    <rect x="36" y="64" width="11" height="11" fill="{lime}" rx="1.5"/>
    <text x="56" y="74" fill="#E4E4E7" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13" font-weight="700" letter-spacing="2.2">HI, I&apos;M</text>

    <!-- Main Bold 2-Line Display Name -->
    <text x="34" y="138" fill="#FAFAFA" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="66" font-weight="900" letter-spacing="-2">SHIVAM</text>
    <text x="34" y="194" fill="#FAFAFA" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="56" font-weight="900" letter-spacing="-1.8">CHAUDHARY</text>
    <rect x="432" y="180" width="14" height="14" fill="{lime}" rx="2"/>

    <!-- Outlined Subtitle -->
    <text x="36" y="242" fill="none" stroke="#E4E4E7" stroke-width="1.5" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="33" font-weight="900" letter-spacing="0.5">FULL-STACK</text>
    <text x="36" y="278" fill="none" stroke="#E4E4E7" stroke-width="1.5" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="33" font-weight="900" letter-spacing="0.5">DEVELOPER</text>

    <!-- 4 Role Pills -->
    {"".join(pills_svg)}

    <!-- Scroll Indicator (bouncing arrow) -->
    <text x="36" y="356" fill="#71717A" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" letter-spacing="1.5">(SCROLL)</text>
    <text x="100" y="357" fill="{lime}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13.5" font-weight="700">↓<animateTransform attributeName="transform" type="translate" values="0 0;0 4;0 0" dur="1.8s" repeatCount="indefinite"/></text>

    <!-- Crisp Outer Border -->
    <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.14"/>
  </g>
</svg>'''
    return svg


# ---------------------------------------------------------------------------
# 2. 2026 on GitHub (Compact 6-Slide Animated Story Card)
# ---------------------------------------------------------------------------

def render_wrapped(p: dict[str, Any]) -> str:
    W, H = 900, 245
    dur = 24  # 4s per slide * 6 slides

    # Language breakdown top 3 + percentage
    sorted_langs = sorted(p["lang_counts"].items(), key=lambda kv: kv[1], reverse=True)
    total_lang_repos = sum(c for _, c in sorted_langs) or 1
    top_lang_pct = round((sorted_langs[0][1] / total_lang_repos) * 100) if sorted_langs else 100
    top_lang_code = p["top_lang"][:2].upper()
    if p["top_lang"].lower() == "typescript":
        top_lang_code = "TS"
    elif p["top_lang"].lower() == "javascript":
        top_lang_code = "JS"
    elif p["top_lang"].lower() == "python":
        top_lang_code = "PY"

    star_repo = p["top_starred"]
    star_name = star_repo.get("name", "OCdec")
    star_count = star_repo.get("stargazerCount", 0)

    # Cumulative progress bar segments (6) — exact 36..864 span
    seg_w = 130.5
    seg_gap = 9
    start_x = 36
    bars_svg = []
    for i in range(6):
        bx = start_x + i * (seg_w + seg_gap)
        t_start = i / 6.0
        t_end = (i + 1) / 6.0
        if i == 0:
            kt = f"0;{t_end:.4f};0.985;1"
            vals = f"0;{seg_w};{seg_w};0"
        elif i < 5:
            kt = f"0;{t_start:.4f};{t_end:.4f};0.985;1"
            vals = f"0;0;{seg_w};{seg_w};0"
        else:
            kt = f"0;{t_start:.4f};0.985;1"
            vals = f"0;0;{seg_w};0"
        bars_svg.append(
            f'<rect x="{bx}" y="18" width="{seg_w}" height="4" rx="2" fill="#FFFFFF" fill-opacity="0.28"/>'
            f'<rect x="{bx}" y="18" width="0" height="4" rx="2" fill="#FFFFFF">'
            f'<animate attributeName="width" values="{vals}" keyTimes="{kt}" '
            f'dur="{dur}s" begin="0s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    # Avatar for Slide 1
    avatar_slide1 = ""
    if p["avatar_b64"]:
        avatar_slide1 = f'''
      <defs>
        <clipPath id="wrappedAvatar">
          <circle cx="792" cy="128" r="68"/>
        </clipPath>
      </defs>
      <circle cx="792" cy="128" r="71" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-opacity="0.92"/>
      <image href="data:image/jpeg;base64,{p["avatar_b64"]}" x="724" y="60" width="136" height="136" clip-path="url(#wrappedAvatar)" preserveAspectRatio="xMidYMid slice"/>'''

    # Smooth background color morphing + silky overlapping slide cross-fades
    slide_styles = """
      .wrap-bg {
        fill: #0E6F2F;
        animation: bgShift 24s ease-in-out infinite;
      }
      @keyframes bgShift {
        0%, 13.5%   { fill: #0E6F2F; }
        17.5%, 30%  { fill: #0A58CA; }
        34%, 46.5%  { fill: #2563EB; }
        50.5%, 63%  { fill: #7C3AED; }
        67%, 79.5%  { fill: #C2410C; }
        83.5%, 96%  { fill: #C81E1E; }
        100%        { fill: #0E6F2F; }
      }
      .s1, .s2, .s3, .s4, .s5, .s6 { opacity: 0; will-change: opacity, transform; }
      .s1 { animation: sl1 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .s2 { animation: sl2 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .s3 { animation: sl3 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .s4 { animation: sl4 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .s5 { animation: sl5 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .s6 { animation: sl6 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      @keyframes sl1 { 0%,13.5%{opacity:1;transform:translateY(0)} 17%{opacity:0;transform:translateY(-6px)} 97%{opacity:0;transform:translateY(6px)} 100%{opacity:1;transform:translateY(0)} }
      @keyframes sl2 { 0%,14%{opacity:0;transform:translateY(6px)} 17.5%,30%{opacity:1;transform:translateY(0)} 33.5%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes sl3 { 0%,30.5%{opacity:0;transform:translateY(6px)} 34%,46.5%{opacity:1;transform:translateY(0)} 50%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes sl4 { 0%,47%{opacity:0;transform:translateY(6px)} 50.5%,63%{opacity:1;transform:translateY(0)} 66.5%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes sl5 { 0%,63.5%{opacity:0;transform:translateY(6px)} 67%,79.5%{opacity:1;transform:translateY(0)} 83%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes sl6 { 0%,80%{opacity:0;transform:translateY(6px)} 83.5%,96%{opacity:1;transform:translateY(0)} 99.5%,100%{opacity:0;transform:translateY(-6px)} }
    """

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <style>{slide_styles}</style>
  <defs>
    <radialGradient id="wrapSheen" cx="0.82" cy="0.22" r="0.65">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0.12"/>
    </radialGradient>
  </defs>

  <rect class="wrap-bg" width="{W}" height="{H}" rx="16"/>
  <rect width="{W}" height="{H}" rx="16" fill="url(#wrapSheen)"/>
  <!-- Subtle orbital doodle rings -->
  <g fill="none" stroke="#FFFFFF" stroke-opacity="0.06" stroke-width="1.2">
    <circle cx="840" cy="210" r="95"/>
    <circle cx="840" cy="210" r="140"/>
  </g>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.18"/>

  <!-- 6 Cumulative Story Progress Bars -->
  {"".join(bars_svg)}

  <!-- SLIDE 1: Intro -->
  <g class="s1">
    <text x="36" y="108" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="42" font-weight="900" letter-spacing="-1">2026 on GitHub</text>
    <text x="36" y="144" fill="#FFFFFF" fill-opacity="0.92" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="20" font-weight="700">@{_esc(p["login"])}</text>
    <text x="36" y="176" fill="#FFFFFF" fill-opacity="0.82" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">A year of building, in a few slides.</text>
    {avatar_slide1}
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">1 / 6</text>
  </g>

  <!-- SLIDE 2: Contributions -->
  <g class="s2">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="68" font-weight="900" letter-spacing="-2">{p["total_contribs"]}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">contributions</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">Across {p["active_days"]} active days in the last year.</text>
    <rect x="652" y="72" width="212" height="114" rx="14" fill="#000000" fill-opacity="0.22" stroke="#FFFFFF" stroke-opacity="0.2"/>
    <text x="676" y="104" fill="#FFFFFF" fill-opacity="0.72" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.5">DAILY AVERAGE</text>
    <text x="676" y="148" fill="#FFFFFF" font-family="'Arial Black', sans-serif" font-size="34" font-weight="900">{p["total_contribs"] / 365:.1f} / d</text>
    <text x="676" y="170" fill="#FFFFFF" fill-opacity="0.75" font-family="'Segoe UI', sans-serif" font-size="12">{p["active_days"]} active days</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">2 / 6</text>
  </g>

  <!-- SLIDE 3: Top Language -->
  <g class="s3">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="56" font-weight="900" letter-spacing="-1.5">{_esc(p["top_lang"])}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">was my top language</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">{top_lang_pct}% of my primary repositories.</text>
    <rect x="720" y="64" width="144" height="132" rx="14" fill="#FFFFFF" fill-opacity="0.94"/>
    <text x="792" y="154" text-anchor="middle" fill="#2563EB" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="64" font-weight="900" letter-spacing="-2">{_esc(top_lang_code)}</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">3 / 6</text>
  </g>

  <!-- SLIDE 4: Busiest Day -->
  <g class="s4">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="58" font-weight="900" letter-spacing="-1.5">{_esc(p["busiest_weekday_plural"])}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">were my busiest day</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">{p["busiest_weekday_count"]} contributions landed on a {_esc(p["busiest_weekday_singular"])} (peak: {p["busiest_count"]}).</text>
    <rect x="652" y="72" width="212" height="114" rx="14" fill="#000000" fill-opacity="0.22" stroke="#FFFFFF" stroke-opacity="0.2"/>
    <text x="676" y="104" fill="#FFFFFF" fill-opacity="0.72" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.5">SINGLE-DAY PEAK</text>
    <text x="676" y="148" fill="#FFFFFF" font-family="'Arial Black', sans-serif" font-size="34" font-weight="900">{p["busiest_count"]} commits</text>
    <text x="676" y="170" fill="#FFFFFF" fill-opacity="0.75" font-family="'Segoe UI', sans-serif" font-size="12">Recorded on {_esc(_fmt_date(p["busiest_date"]))}</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">4 / 6</text>
  </g>

  <!-- SLIDE 5: Longest Streak -->
  <g class="s5">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="62" font-weight="900" letter-spacing="-1.8">{p["longest_streak"]} days</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">my longest streak</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">Showing up, day after day. Current streak: {p["current_streak"]}d.</text>
    <rect x="652" y="72" width="212" height="114" rx="14" fill="#000000" fill-opacity="0.22" stroke="#FFFFFF" stroke-opacity="0.2"/>
    <text x="676" y="104" fill="#FFFFFF" fill-opacity="0.72" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.5">ACTIVE STREAK</text>
    <text x="676" y="148" fill="#FFFFFF" font-family="'Arial Black', sans-serif" font-size="34" font-weight="900">{p["current_streak"]} days</text>
    <text x="676" y="170" fill="#FFFFFF" fill-opacity="0.75" font-family="'Segoe UI', sans-serif" font-size="12">And counting</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">5 / 6</text>
  </g>

  <!-- SLIDE 6: Most Starred Project -->
  <g class="s6">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="56" font-weight="900" letter-spacing="-1.5">{_esc(star_name)}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">my most-starred project · ★ {star_count}</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">Built in the open.</text>
    <rect x="652" y="72" width="212" height="114" rx="14" fill="#000000" fill-opacity="0.22" stroke="#FFFFFF" stroke-opacity="0.2"/>
    <text x="676" y="104" fill="#FFFFFF" fill-opacity="0.72" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.5">PUBLIC REPOS</text>
    <text x="676" y="148" fill="#FFFFFF" font-family="'Arial Black', sans-serif" font-size="34" font-weight="900">{len(p["repos"])} shipped</text>
    <text x="676" y="170" fill="#FFFFFF" fill-opacity="0.75" font-family="'Segoe UI', sans-serif" font-size="12">Top: {_esc(star_name)}</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">6 / 6</text>
  </g>

  <!-- Footer handle -->
  <text x="36" y="{H - 22}" fill="#FFFFFF" fill-opacity="0.72" font-family="ui-monospace, Consolas, monospace" font-size="12">@{_esc(p["login"])}</text>
</svg>'''
    return svg


# ---------------------------------------------------------------------------
# 3. Continue Building (4 Clickable Netflix-Style Project Cards)
# ---------------------------------------------------------------------------

CARD_THEMES = [
    # (grad_start, grad_end, accent, motif_type)
    ("#1E293B", "#7F1D1D", "#E50914", "stripes"),
    ("#3F6212", "#14532D", "#E50914", "orb"),
    ("#365314", "#1E3A8A", "#E50914", "rings"),
    ("#7C2D12", "#1E3A8A", "#E50914", "orb2"),
]


def render_continue_card(idx: int, repo: dict[str, Any]) -> str:
    W, H = 216, 178
    g1, g2, bar_color, motif = CARD_THEMES[idx % len(CARD_THEMES)]
    name = repo["name"].replace("_", " ").replace("-", " ").upper()
    if len(name) > 15:
        name = name[:14] + "…"
    lang = (repo.get("primaryLanguage") or {}).get("name") or "Project"
    desc = repo.get("description") or f"{lang} · Public repository"
    if len(desc) > 28:
        desc = desc[:27] + "…"
    updated = _relative_time(repo.get("pushedAt", ""))
    ep = f"S1:E{idx + 1}"
    prog_w = [196, 162, 134, 108][idx % 4]

    if motif == "stripes":
        motif_svg = (
            '<g opacity="0.22">'
            '<polygon points="110,0 140,0 90,112 60,112" fill="#F43F5E"/>'
            '<polygon points="155,0 185,0 135,112 105,112" fill="#F43F5E"/>'
            '<polygon points="200,0 220,0 180,112 150,112" fill="#F43F5E"/>'
            '</g>'
        )
    elif motif == "rings":
        motif_svg = (
            '<g fill="none" stroke="#60A5FA" stroke-opacity="0.28" stroke-width="2">'
            '<circle cx="152" cy="48" r="22"/><circle cx="152" cy="48" r="40"/><circle cx="152" cy="48" r="58"/>'
            '</g>'
        )
    else:
        motif_svg = '<circle cx="158" cy="52" r="50" fill="#FFFFFF" fill-opacity="0.1"/>'

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="cg{idx}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{g1}"/>
      <stop offset="100%" stop-color="{g2}"/>
    </linearGradient>
    <clipPath id="thumb{idx}">
      <rect x="0" y="0" width="{W}" height="114" rx="8"/>
    </clipPath>
  </defs>

  <rect width="{W}" height="{H}" rx="10" fill="#0D1117"/>

  <!-- Thumbnail -->
  <g clip-path="url(#thumb{idx})">
    <rect x="0" y="0" width="{W}" height="114" fill="url(#cg{idx})"/>
    {motif_svg}
    <rect x="0" y="54" width="{W}" height="60" fill="#000000" fill-opacity="0.28"/>
    <!-- Language Pill -->
    <rect x="{W - 82}" y="10" width="72" height="18" rx="9" fill="#000000" fill-opacity="0.45"/>
    <text x="{W - 46}" y="22.5" text-anchor="middle" fill="#E2E8F0" font-family="ui-monospace, Consolas, monospace" font-size="9.5" font-weight="700">{_esc(lang[:10])}</text>
    <!-- Repo Title -->
    <text x="12" y="99" fill="#FFFFFF" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="18" font-weight="900" letter-spacing="-0.3">{_esc(name)}</text>
  </g>

  <!-- Netflix Progress Bar -->
  <rect x="0" y="121" width="{W}" height="3" rx="1.5" fill="#30363D"/>
  <rect x="0" y="121" width="{prog_w}" height="3" rx="1.5" fill="{bar_color}"/>

  <!-- Episode Metadata -->
  <text x="2" y="143" fill="#F0F6FC" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5" font-weight="700">{ep} <tspan fill="#8B949E" font-weight="400">· {_esc(updated)}</tspan></text>
  <text x="2" y="162" fill="#8B949E" font-family="'Segoe UI', system-ui, sans-serif" font-size="11">{_esc(desc)}</text>
</svg>'''


# ---------------------------------------------------------------------------
# 4. 90-Day Contribution Activity Spline Chart
# ---------------------------------------------------------------------------

def render_activity(p: dict[str, Any]) -> str:
    W, H = 900, 300
    days90 = p["days"][-90:] if len(p["days"]) >= 90 else p["days"]
    if not days90:
        days90 = [{"date": "2026-12-10", "contributionCount": 0}]

    total_90 = sum(d["contributionCount"] for d in days90)
    active_90 = sum(1 for d in days90 if d["contributionCount"] > 0)
    peak_day = max(days90, key=lambda d: d["contributionCount"])
    max_val = max(peak_day["contributionCount"], 10)
    # Round y-axis top nicely to multiple of 15
    y_top = int(math.ceil(max_val / 15.0) * 15)
    if y_top < 15:
        y_top = 15

    px0, px1 = 58, W - 36
    py0, py1 = 112, H - 36
    pw = px1 - px0
    ph = py1 - py0

    pts: list[tuple[float, float]] = []
    n = len(days90)
    for i, d in enumerate(days90):
        x = px0 + (i / max(n - 1, 1)) * pw
        y = py1 - (d["contributionCount"] / y_top) * ph
        pts.append((x, y))

    # Smooth cubic Bezier path (Catmull-Rom-like)
    def smooth_path(points: list[tuple[float, float]]) -> str:
        if len(points) < 2:
            return ""
        cmds = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
        for i in range(len(points) - 1):
            p0 = points[max(i - 1, 0)]
            p1 = points[i]
            p2 = points[i + 1]
            p3 = points[min(i + 2, len(points) - 1)]
            c1x = p1[0] + (p2[0] - p0[0]) / 6.0
            c1y = min(py1, max(py0, p1[1] + (p2[1] - p0[1]) / 6.0))
            c2x = p2[0] - (p3[0] - p1[0]) / 6.0
            c2y = min(py1, max(py0, p2[1] - (p3[1] - p1[1]) / 6.0))
            cmds.append(f"C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        return " ".join(cmds)

    line_d = smooth_path(pts)
    area_d = f"{line_d} L {pts[-1][0]:.1f} {py1:.1f} L {pts[0][0]:.1f} {py1:.1f} Z"

    # Peak marker & pill
    peak_idx = days90.index(peak_day)
    pk_x, pk_y = pts[peak_idx]
    pill_w = 136
    pill_x = min(max(pk_x - pill_w - 14, px0 + 8), px1 - pill_w - 14)
    pill_y = max(pk_y - 14, py0 + 2)

    # Grid lines (4 steps)
    grid_svg = []
    for step in range(5):
        val = int((y_top / 4) * step)
        gy = py1 - (step / 4) * ph
        grid_svg.append(
            f'<line x1="{px0}" y1="{gy:.1f}" x2="{px1}" y2="{gy:.1f}" stroke="#1E293B" stroke-dasharray="3 4" stroke-width="1"/>'
            f'<text x="{px0 - 10}" y="{gy + 3.5:.1f}" text-anchor="end" fill="#64748B" font-family="ui-monospace, Consolas, monospace" font-size="10.5">{val}</text>'
        )

    # Month labels
    month_svg = []
    seen_months: set[str] = set()
    for i, d in enumerate(days90):
        m_label = dt.date.fromisoformat(d["date"]).strftime("%b")
        if m_label not in seen_months and (i > 4 or len(seen_months) == 0):
            seen_months.add(m_label)
            mx = px0 + (i / max(n - 1, 1)) * pw
            if mx < px1 - 30:
                month_svg.append(
                    f'<line x1="{mx:.1f}" y1="{py0}" x2="{mx:.1f}" y2="{py1}" stroke="#1E293B" stroke-opacity="0.6" stroke-width="1"/>'
                    f'<text x="{mx + 4:.1f}" y="{py1 + 18}" fill="#64748B" font-family="ui-monospace, Consolas, monospace" font-size="10.5">{m_label}</text>'
                )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="actBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1F3A"/>
      <stop offset="55%" stop-color="#103158"/>
      <stop offset="100%" stop-color="#07172C"/>
    </linearGradient>
    <radialGradient id="actGlow" cx="0.82" cy="0.25" r="0.6">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#0B1F3A" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
    </linearGradient>
    <filter id="cyanGlow" x="-10%" y="-20%" width="120%" height="140%">
      <feGaussianBlur stdDeviation="3" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <rect width="{W}" height="{H}" rx="16" fill="url(#actBg)"/>
  <rect width="{W}" height="{H}" rx="16" fill="url(#actGlow)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#38BDF8" stroke-opacity="0.32"/>

  <!-- Header -->
  <text x="36" y="30" fill="#94A3B8" font-family="'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8">CONTRIBUTION ACTIVITY · @{_esc(p["login"].upper())}</text>

  <!-- 4 KPIs -->
  <text x="36" y="66" fill="#38BDF8" font-family="'Inter', 'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800">{total_90}</text>
  <text x="36" y="84" fill="#94A3B8" font-family="'Inter', 'Segoe UI', system-ui, sans-serif" font-size="11.5">contributions · last 90 days</text>

  <text x="240" y="66" fill="#F8FAFC" font-family="'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800">{active_90}</text>
  <text x="240" y="84" fill="#94A3B8" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5">active days</text>

  <text x="440" y="66" fill="#F8FAFC" font-family="'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800">{peak_day["contributionCount"]}</text>
  <text x="440" y="84" fill="#94A3B8" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5">best day · {_esc(_fmt_date(peak_day["date"]))}</text>

  <text x="640" y="66" fill="#F8FAFC" font-family="'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800">{p["current_streak"]}d</text>
  <text x="640" y="84" fill="#94A3B8" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5">current streak</text>

  <!-- Grid & Months -->
  {"".join(grid_svg)}
  {"".join(month_svg)}

  <!-- Area & Glowing Spline -->
  <path d="{area_d}" fill="url(#areaGrad)"/>
  <path d="{line_d}" fill="none" stroke="#38BDF8" stroke-width="2.4" stroke-linecap="round" filter="url(#cyanGlow)"/>

  <!-- Peak Marker & Callout (with live beacon pulse) -->
  <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="11" fill="#38BDF8" fill-opacity="0.22">
    <animate attributeName="r" values="7;18;7" dur="2.6s" repeatCount="indefinite"/>
    <animate attributeName="fill-opacity" values="0.35;0.05;0.35" dur="2.6s" repeatCount="indefinite"/>
  </circle>
  <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="4.5" fill="#060D1A" stroke="#7DD3FC" stroke-width="2.2"/>
  <rect x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w}" height="24" rx="12" fill="#0F172A" stroke="#38BDF8" stroke-opacity="0.6"/>
  <text x="{pill_x + pill_w / 2:.1f}" y="{pill_y + 15.5:.1f}" text-anchor="middle" fill="#E2E8F0" font-family="'Segoe UI', system-ui, sans-serif" font-size="11" font-weight="600">Peak · {_esc(_fmt_date(peak_day["date"]))} · {peak_day["contributionCount"]}</text>
</svg>'''
    return svg


# ---------------------------------------------------------------------------
# 5. Contribution City (3D Isometric Skyline)
# ---------------------------------------------------------------------------

def render_city(p: dict[str, Any]) -> str:
    W, H = 900, 355
    weeks = p["weeks"][-53:]

    # Isometric projection helpers
    # Grid: col = week (0..52), row = day of week (0..6)
    dx = 8.8
    dy = 4.2
    origin_x = 335.0
    origin_y = 82.0
    max_c = max((d["contributionCount"] for w in weeks for d in w["contributionDays"]), default=1)
    max_c = max(max_c, 1)

    def iso_top_color(c: int) -> tuple[str, str, str]:
        if c == 0:
            return ("#0E3A36", "#0A2B28", "#07201E")
        if c <= 2:
            return ("#1E6B63", "#15524C", "#0F3D38")
        if c <= 5:
            return ("#2DD4BF", "#149E8E", "#0D756A")
        if c <= 12:
            return ("#67F5DE", "#2DD4BF", "#149E8E")
        return ("#CCFBF1", "#7FFFD4", "#2DD4BF")

    bars_svg: list[str] = []
    # Painter's algorithm: back-to-front (col ascending, row ascending)
    for c_idx, week in enumerate(weeks):
        for r_idx, day in enumerate(week["contributionDays"]):
            cnt = day["contributionCount"]
            # Height scaled with sqrt so medium days remain visible while peak towers stand out
            h = 3.5 if cnt == 0 else 6.0 + (math.sqrt(cnt) / math.sqrt(max_c)) * 68.0
            cx = origin_x + (c_idx - r_idx) * dx
            cy = origin_y + (c_idx + r_idx) * dy

            top_col, left_col, right_col = iso_top_color(cnt)

            # Top diamond
            tx0, ty0 = cx, cy - h
            tx1, ty1 = cx + dx, cy + dy - h
            tx2, ty2 = cx, cy + 2 * dy - h
            tx3, ty3 = cx - dx, cy + dy - h

            # Bottom points
            bx1, by1 = cx + dx, cy + dy
            bx2, by2 = cx, cy + 2 * dy
            bx3, by3 = cx - dx, cy + dy

            bars_svg.append(
                f'<polygon points="{tx3:.1f},{ty3:.1f} {tx2:.1f},{ty2:.1f} {bx2:.1f},{by2:.1f} {bx3:.1f},{by3:.1f}" fill="{left_col}"/>'
                f'<polygon points="{tx2:.1f},{ty2:.1f} {tx1:.1f},{ty1:.1f} {bx1:.1f},{by1:.1f} {bx2:.1f},{by2:.1f}" fill="{right_col}"/>'
                f'<polygon points="{tx0:.1f},{ty0:.1f} {tx1:.1f},{ty1:.1f} {tx2:.1f},{ty2:.1f} {tx3:.1f},{ty3:.1f}" fill="{top_col}"/>'
            )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="cityBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0C4A43"/>
      <stop offset="50%" stop-color="#113F52"/>
      <stop offset="100%" stop-color="#072129"/>
    </linearGradient>
    <radialGradient id="cityGlow" cx="0.68" cy="0.42" r="0.6">
      <stop offset="0%" stop-color="#2DD4BF" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#0C4A43" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="16" fill="url(#cityBg)"/>
  <rect width="{W}" height="{H}" rx="16" fill="url(#cityGlow)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#2DD4BF" stroke-opacity="0.35"/>

  <!-- Twinkling skyline stars -->
  <g fill="#99F6E4">
    <circle cx="520" cy="48" r="1.4"><animate attributeName="opacity" values="0.15;0.7;0.15" dur="3.8s" repeatCount="indefinite"/></circle>
    <circle cx="680" cy="72" r="1.2"><animate attributeName="opacity" values="0.15;0.65;0.15" dur="4.4s" begin="1.1s" repeatCount="indefinite"/></circle>
    <circle cx="790" cy="54" r="1.5"><animate attributeName="opacity" values="0.2;0.75;0.2" dur="3.2s" begin="0.6s" repeatCount="indefinite"/></circle>
    <text x="615" y="42" font-size="9" fill-opacity="0.45">✦<animate attributeName="opacity" values="0.2;0.8;0.2" dur="4s" repeatCount="indefinite"/></text>
  </g>

  <!-- Left Stats -->
  <text x="36" y="48" fill="#5EEAD4" font-family="ui-monospace, Consolas, monospace" font-size="11.5" font-weight="700" letter-spacing="2">CONTRIBUTION CITY</text>
  <text x="36" y="88" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="40" font-weight="900">{p["total_contribs"]}</text>
  <text x="36" y="108" fill="#99F6E4" font-family="'Segoe UI', system-ui, sans-serif" font-size="13">contributions in the last year</text>
  <text x="36" y="138" fill="#5EEAD4" font-family="'Segoe UI', system-ui, sans-serif" font-size="12.5">{p["active_days"]} active days</text>
  <text x="36" y="156" fill="#5EEAD4" font-family="'Segoe UI', system-ui, sans-serif" font-size="12.5">Busiest day: {p["busiest_count"]}</text>

  <!-- 3D Isometric Skyline -->
  <g>
    {"".join(bars_svg)}
  </g>

  <text x="36" y="{H - 24}" fill="#5EEAD4" fill-opacity="0.78" font-family="ui-monospace, Consolas, monospace" font-size="11.5">@{_esc(p["login"])}</text>
</svg>'''
    return svg


# ---------------------------------------------------------------------------
# 6. Tech Stack Showcase (4-Category 2x2 Gradient Cards · Premium Logos Only)
# ---------------------------------------------------------------------------

def _load_icon_cache() -> dict[str, dict[str, str]]:
    cache_path = ASSETS / "icons-cache.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    return {}


def _custom_badge(label: str, bg: str, fg: str = "#FFFFFF", font_size: int = 12) -> str:
    return (
        f'<rect x="1" y="1" width="22" height="22" rx="5" fill="{bg}"/>'
        f'<text x="12" y="16" text-anchor="middle" fill="{fg}" '
        f'font-family="\'Segoe UI\', \'Arial Black\', sans-serif" font-size="{font_size}" font-weight="800">{_esc(label)}</text>'
    )


def _icon_svg(key: str, cache: dict[str, dict[str, str]], size: float) -> str:
    """Returns SVG markup scaled to `size x size` at (0,0) for a Simple Icon slug or custom key."""
    custom: dict[str, str] = {
        "ps": _custom_badge("Ps", "#001E36", "#31A8FF", 11),
        "ai": _custom_badge("Ai", "#330000", "#FF9A00", 11),
        "id": _custom_badge("Id", "#49021F", "#FF3366", 11),
        "pr": _custom_badge("Pr", "#00005B", "#9999FF", 11),
        "ae": _custom_badge("Ae", "#00005B", "#9999FF", 11),
        "capcut": '<rect x="2" y="2" width="20" height="20" rx="5" fill="#FFFFFF"/><path d="M7 8l10 8M17 8l-10 8" stroke="#09090B" stroke-width="2.4" stroke-linecap="round"/>',
        "word": _custom_badge("W", "#185ABD", "#FFFFFF", 12),
        "excel": _custom_badge("X", "#107C41", "#FFFFFF", 12),
        "ppt": _custom_badge("P", "#C43E1C", "#FFFFFF", 12),
        "outlook": _custom_badge("O", "#0078D4", "#FFFFFF", 12),
        "access": _custom_badge("A", "#A4373A", "#FFFFFF", 12),
        "powerbi": '<rect x="4" y="12" width="4" height="9" rx="1" fill="#F2C811"/><rect x="10" y="8" width="4" height="13" rx="1" fill="#F2C811"/><rect x="16" y="4" width="4" height="17" rx="1" fill="#F2C811"/>',
        "matplotlib": '<circle cx="12" cy="12" r="9.5" fill="none" stroke="#93C5FD" stroke-width="1.6"/><path d="M12 12 L19 7 A8.5 8.5 0 0 1 20 14 Z" fill="#F97316"/><path d="M12 12 L10 4 A8.5 8.5 0 0 1 18 6 Z" fill="#38BDF8"/><path d="M12 12 L5 16 A8.5 8.5 0 0 1 9 4.5 Z" fill="#4ADE80"/>',
        "notebooklm": '<rect x="3" y="4" width="18" height="16" rx="3" fill="none" stroke="#E2E8F0" stroke-width="1.8"/><path d="M7 15c1.5-4 8.5-4 10 0M9 11c1-2.5 5-2.5 6 0" fill="none" stroke="#C8FF00" stroke-width="1.8" stroke-linecap="round"/>',
        "antigravity": '<polygon points="12,3 21,20 15.5,20 12,13 8.5,20 3,20" fill="#C8FF00"/>',
        "linkedin": '<rect x="0" y="0" width="24" height="24" rx="5" fill="#0A66C2"/><path d="M6.5 9.5v8M6.5 6.2v.6M10.5 17.5v-4.6c0-1.8 1.1-2.8 2.6-2.8 1.5 0 2.4 1 2.4 2.8v4.6M10.5 9.5v8" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    }
    scale = size / 24.0
    if key in custom:
        return f'<g transform="scale({scale:.4f})">{custom[key]}</g>'
    info = cache.get(key)
    if info and info.get("d"):
        bright_overrides = {
            "langchain": "#34D399",
            "davinciresolve": "#60A5FA",
            "audacity": "#60A5FA",
            "virtualbox": "#60A5FA",
            "mysql": "#60A5FA",
            "postgresql": "#60A5FA",
            "opencv": "#818CF8",
            "cplusplus": "#38BDF8",
            "githubactions": "#38BDF8",
        }
        col = bright_overrides.get(key, info.get("color", "#FFFFFF"))
        return f'<g transform="scale({scale:.4f})"><path d="{info["d"]}" fill="{col}"/></g>'
    return f'<circle cx="{size / 2:.1f}" cy="{size / 2:.1f}" r="{size / 3:.1f}" fill="#FFFFFF" fill-opacity="0.5"/>'


ICON_LABELS: dict[str, str] = {
    "c": "C",
    "cplusplus": "C++",
    "openjdk": "Java",
    "python": "Python",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "html5": "HTML5",
    "css": "CSS3",
    "react": "React",
    "nextdotjs": "Next.js",
    "vite": "Vite",
    "tailwindcss": "Tailwind",
    "bootstrap": "Bootstrap",
    "nodedotjs": "Node.js",
    "express": "Express",
    "flask": "Flask",
    "mysql": "MySQL",
    "postgresql": "Postgres",
    "mongodb": "MongoDB",
    "supabase": "Supabase",
    "firebase": "Firebase",
    "git": "Git",
    "github": "GitHub",
    "gitlab": "GitLab",
    "docker": "Docker",
    "linux": "Linux",
    "ubuntu": "Ubuntu",
    "githubactions": "Actions",
    "amazonwebservices": "AWS",
    "googlecloud": "GCP",
    "cloudflare": "Cloudflare",
    "vercel": "Vercel",
    "netlify": "Netlify",
    "visualstudiocode": "VS Code",
    "postman": "Postman",
    "windowsterminal": "Terminal",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
    "scikitlearn": "Scikit",
    "opencv": "OpenCV",
    "huggingface": "HuggingFace",
    "langchain": "LangChain",
    "openai": "OpenAI",
    "anthropic": "Claude",
    "googlegemini": "Gemini",
    "notebooklm": "NotebookLM",
    "perplexity": "Perplexity",
    "githubcopilot": "Copilot",
    "cursor": "Cursor",
    "antigravity": "Antigravity",
    "excel": "Excel",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "googlesheets": "Sheets",
    "pandas": "Pandas",
    "numpy": "NumPy",
    "matplotlib": "Matplotlib",
    "jupyter": "Jupyter",
    "n8n": "n8n",
    "zapier": "Zapier",
    "make": "Make",
    "figma": "Figma",
    "ps": "Photoshop",
    "ai": "Illustrator",
    "id": "InDesign",
    "canva": "Canva",
    "framer": "Framer",
    "pr": "Premiere",
    "davinciresolve": "DaVinci",
    "capcut": "CapCut",
    "ae": "After FX",
    "blender": "Blender",
    "audacity": "Audacity",
    "obsstudio": "OBS",
    "word": "Word",
    "ppt": "PowerPoint",
    "outlook": "Outlook",
    "access": "Access",
    "googledocs": "Docs",
    "googleslides": "Slides",
    "googledrive": "Drive",
    "googleforms": "Forms",
    "notion": "Notion",
    "trello": "Trello",
    "jira": "Jira",
    "virtualbox": "VirtualBox",
}


def render_techstack() -> str:
    W, H = 900, 316
    dur = 24  # 6s per category * 4 categories
    cache = _load_icon_cache()

    categories = [
        {
            "num": "01",
            "title": "Development & Engineering",
            "g1": "#9A3412",
            "g2": "#5C1D0C",
            "cols": 12,
            "tile_w": 58,
            "tile_h": 56,
            "gap_x": 12,
            "gap_y": 10,
            "gy0": 96,
            "icon_sz": 22,
            "lbl_sz": 8.5,
            "icons": [
                "c", "cplusplus", "openjdk", "python", "javascript", "typescript",
                "html5", "css", "react", "nextdotjs", "vite", "tailwindcss", "bootstrap",
                "nodedotjs", "express", "flask", "mysql", "postgresql", "mongodb", "supabase", "firebase",
                "git", "github", "gitlab", "docker", "linux", "ubuntu", "githubactions",
                "amazonwebservices", "googlecloud", "cloudflare", "vercel", "netlify",
                "visualstudiocode", "postman", "windowsterminal",
            ],
        },
        {
            "num": "02",
            "title": "AI, Data & Automation",
            "g1": "#B91C1C",
            "g2": "#6B1111",
            "cols": 9,
            "tile_w": 68,
            "tile_h": 56,
            "gap_x": 16,
            "gap_y": 10,
            "gy0": 96,
            "icon_sz": 22,
            "lbl_sz": 8.5,
            "icons": [
                "tensorflow", "pytorch", "scikitlearn", "opencv", "huggingface", "langchain", "openai",
                "anthropic", "googlegemini", "notebooklm", "perplexity", "githubcopilot", "cursor", "antigravity",
                "excel", "powerbi", "tableau", "googlesheets",
                "pandas", "numpy", "matplotlib", "jupyter",
                "n8n", "zapier", "make",
            ],
        },
        {
            "num": "03",
            "title": "Design & Creative",
            "g1": "#9D174D",
            "g2": "#5B1033",
            "cols": 7,
            "tile_w": 84,
            "tile_h": 72,
            "gap_x": 20,
            "gap_y": 16,
            "gy0": 112,
            "icon_sz": 28,
            "lbl_sz": 9.5,
            "icons": [
                "figma", "ps", "ai", "id", "canva", "framer",
                "pr", "davinciresolve", "capcut", "ae", "blender", "audacity", "obsstudio",
            ],
        },
        {
            "num": "04",
            "title": "Productivity & Collaboration",
            "g1": "#6D28D9",
            "g2": "#43188A",
            "cols": 7,
            "tile_w": 84,
            "tile_h": 72,
            "gap_x": 20,
            "gap_y": 16,
            "gy0": 112,
            "icon_sz": 28,
            "lbl_sz": 9.5,
            "icons": [
                "word", "excel", "ppt", "outlook", "access",
                "googledocs", "googlesheets", "googleslides", "googledrive", "googleforms",
                "notion", "trello", "jira", "virtualbox",
            ],
        },
    ]

    kt_bg = "0;0.22;0.27;0.47;0.52;0.72;0.77;0.97;1"
    c1_smooth = f"{categories[0]['g1']};{categories[0]['g1']};{categories[1]['g1']};{categories[1]['g1']};{categories[2]['g1']};{categories[2]['g1']};{categories[3]['g1']};{categories[3]['g1']};{categories[0]['g1']}"
    c2_smooth = f"{categories[0]['g2']};{categories[0]['g2']};{categories[1]['g2']};{categories[1]['g2']};{categories[2]['g2']};{categories[2]['g2']};{categories[3]['g2']};{categories[3]['g2']};{categories[0]['g2']}"

    seg_w = 198
    seg_gap = 12
    bars_svg: list[str] = []
    for i in range(4):
        bx = 36 + i * (seg_w + seg_gap)
        t_start = i / 4.0
        t_end = (i + 1) / 4.0
        if i == 0:
            kt = f"0;{t_end:.4f};0.985;1"
            vals = f"0;{seg_w};{seg_w};0"
        elif i < 3:
            kt = f"0;{t_start:.4f};{t_end:.4f};0.985;1"
            vals = f"0;0;{seg_w};{seg_w};0"
        else:
            kt = f"0;{t_start:.4f};0.985;1"
            vals = f"0;0;{seg_w};0"
        bars_svg.append(
            f'<rect x="{bx}" y="18" width="{seg_w}" height="4" rx="2" fill="#FFFFFF" fill-opacity="0.26"/>'
            f'<rect x="{bx}" y="18" width="0" height="4" rx="2" fill="#FFFFFF">'
            f'<animate attributeName="width" values="{vals}" keyTimes="{kt}" '
            f'dur="{dur}s" begin="0s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    cat_css = """
      .tc0, .tc1, .tc2, .tc3 { opacity: 0; will-change: opacity, transform; }
      .tc0 { animation: tc0 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .tc1 { animation: tc1 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .tc2 { animation: tc2 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      .tc3 { animation: tc3 24s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      @keyframes tc0 { 0%,21%{opacity:1;transform:translateY(0)} 25%{opacity:0;transform:translateY(-6px)} 96%{opacity:0;transform:translateY(6px)} 100%{opacity:1;transform:translateY(0)} }
      @keyframes tc1 { 0%,22%{opacity:0;transform:translateY(6px)} 26%,46%{opacity:1;transform:translateY(0)} 50%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes tc2 { 0%,47%{opacity:0;transform:translateY(6px)} 51%,71%{opacity:1;transform:translateY(0)} 75%,100%{opacity:0;transform:translateY(-6px)} }
      @keyframes tc3 { 0%,72%{opacity:0;transform:translateY(6px)} 76%,96%{opacity:1;transform:translateY(0)} 100%{opacity:0;transform:translateY(-6px)} }
    """

    slides_svg: list[str] = []
    for idx, cat in enumerate(categories):
        cols = cat["cols"]
        tw = cat["tile_w"]
        th = cat["tile_h"]
        gx = cat["gap_x"]
        gy = cat["gap_y"]
        isz = cat["icon_sz"]
        lsz = cat["lbl_sz"]
        grid_w = cols * tw + (cols - 1) * gx
        x0 = (W - grid_w) / 2.0
        y0 = cat["gy0"]

        tiles = []
        for i, key in enumerate(cat["icons"]):
            r = i // cols
            c = i % cols
            tx = x0 + c * (tw + gx)
            ty = y0 + r * (th + gy)
            ix = tx + (tw - isz) / 2.0
            iy = ty + (8.0 if th < 65 else 12.0)
            ly = ty + (th - 10.0 if th < 65 else th - 13.0)
            label = ICON_LABELS.get(key, key)
            tiles.append(
                f'<rect x="{tx:.1f}" y="{ty:.1f}" width="{tw}" height="{th}" rx="9" '
                f'fill="#09090B" fill-opacity="0.58" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1"/>'
                f'<g transform="translate({ix:.1f}, {iy:.1f})">{_icon_svg(key, cache, isz)}</g>'
                f'<text x="{tx + tw / 2:.1f}" y="{ly:.1f}" text-anchor="middle" fill="#E4E4E7" '
                f'font-family="\'Segoe UI\', system-ui, sans-serif" font-size="{lsz}" font-weight="600">{_esc(label)}</text>'
            )

        slides_svg.append(f'''
  <g class="tc{idx}">
    <text x="36" y="48" fill="#FFFFFF" fill-opacity="0.78" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8">CATEGORY {cat["num"]}</text>
    <text x="{W - 36}" y="48" text-anchor="end" fill="#FFFFFF" fill-opacity="0.78" font-family="ui-monospace, Consolas, monospace" font-size="11.5" font-weight="700">{idx + 1} / 4</text>
    <text x="36" y="76" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="24" font-weight="800" letter-spacing="-0.4">{_esc(cat["title"])}</text>
    {"".join(tiles)}
  </g>''')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <style>{cat_css}</style>
  <defs>
    <linearGradient id="techGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{categories[0]["g1"]}">
        <animate attributeName="stop-color" values="{c1_smooth}" keyTimes="{kt_bg}" dur="{dur}s" begin="0s" repeatCount="indefinite"/>
      </stop>
      <stop offset="100%" stop-color="{categories[0]["g2"]}">
        <animate attributeName="stop-color" values="{c2_smooth}" keyTimes="{kt_bg}" dur="{dur}s" begin="0s" repeatCount="indefinite"/>
      </stop>
    </linearGradient>
    <radialGradient id="techSheen" cx="0.85" cy="0.2" r="0.65">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0.12"/>
    </radialGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="16" fill="url(#techGrad)"/>
  <rect width="{W}" height="{H}" rx="16" fill="url(#techSheen)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.18"/>

  <!-- 4 Cumulative Category Progress Bars -->
  {"".join(bars_svg)}

  <!-- 4 Animated Category Slides -->
  {"".join(slides_svg)}
</svg>'''


# ---------------------------------------------------------------------------
# 7. Let's Connect (7 Sleek Custom Vector Icon Cards)
# ---------------------------------------------------------------------------

def render_connect_header() -> str:
    W, H = 900, 74
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="chBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0D111C"/>
      <stop offset="50%" stop-color="#141829"/>
      <stop offset="100%" stop-color="#0B0D14"/>
    </linearGradient>
    <radialGradient id="chGlow" cx="0.15" cy="0.5" r="0.55">
      <stop offset="0%" stop-color="#C8FF00" stop-opacity="0.12"/>
      <stop offset="100%" stop-color="#0D111C" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="{W}" height="{H}" rx="16" fill="url(#chBg)"/>
  <rect width="{W}" height="{H}" rx="16" fill="url(#chGlow)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.15"/>
  <circle cx="36" cy="26" r="3.5" fill="#C8FF00"/>
  <text x="48" y="30" fill="#C8FF00" font-family="'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8">LET&apos;S CONNECT</text>
  <text x="36" y="55" fill="#FAFAFA" font-family="'Inter', 'Segoe UI', system-ui, sans-serif" font-size="21" font-weight="800" letter-spacing="-0.4">Open to collaborations, startups &amp; cool builds</text>
  <text x="720" y="28" fill="#C8FF00" fill-opacity="0.35" font-size="10">✦<animate attributeName="opacity" values="0.2;0.75;0.2" dur="3.6s" repeatCount="indefinite"/></text>
  <text x="{W - 36}" y="44" text-anchor="end" fill="#94A3B8" font-family="'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.4">LUCKNOW, INDIA</text>
</svg>'''


def render_footer() -> str:
    W, H = 900, 46
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="ftBg" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#0B0B0D"/>
      <stop offset="50%" stop-color="#13151F"/>
      <stop offset="100%" stop-color="#0B0B0D"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" rx="16" fill="url(#ftBg)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#FFFFFF" stroke-opacity="0.14"/>
  <text x="{W / 2}" y="28" text-anchor="middle" fill="#CBD5E1" font-family="'Inter', 'Segoe UI', 'Noto Sans Devanagari', 'Nirmala UI', system-ui, sans-serif" font-size="13.5" font-weight="600" letter-spacing="0.4">
    Created with <tspan fill="#FB7185" font-size="14.5">♥<animate attributeName="opacity" values="0.65;1;0.65" dur="1.8s" repeatCount="indefinite"/></tspan> by <tspan fill="#FFFFFF" font-weight="700">शिवम चौधरी</tspan>
  </text>
</svg>'''


def render_connect_cards() -> list[tuple[str, str]]:
    cache = _load_icon_cache()
    # (filename, icon_key, label, accent, grad_top, grad_bottom)
    items = [
        ("connect-1.svg", "vercel",    "ocdec.vercel.app", "#C8FF00", "#182E08", "#0A1205"),
        ("connect-2.svg", "gmail",     "Email",            "#EA4335", "#340D0D", "#150506"),
        ("connect-3.svg", "github",    "@shivamvault",     "#CBD5E1", "#1B2234", "#0B0E18"),
        ("connect-4.svg", "linkedin",  "in/ocdec",         "#38BDF8", "#0A2547", "#061224"),
        ("connect-5.svg", "x",         "@shivam_ocdec",    "#A78BFA", "#1D1633", "#0B0814"),
        ("connect-6.svg", "instagram", "@ishivamch",       "#FB7185", "#3B0E24", "#180610"),
        ("connect-7.svg", "instagram", "@ocdec",           "#FBBF24", "#382006", "#160C03"),
    ]
    W, H = 124, 68
    out: list[tuple[str, str]] = []
    for idx, (fname, icon_key, label, accent, g1, g2) in enumerate(items):
        isz = 24
        ix = (W - isz) / 2.0
        iy = 11.0
        lbl_sz = 9.5 if len(label) > 14 else 10.5
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="cb{idx}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{g1}"/>
      <stop offset="100%" stop-color="{g2}"/>
    </linearGradient>
    <radialGradient id="cglow{idx}" cx="0.5" cy="0.32" r="0.55">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="csheen{idx}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.1"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" rx="12" fill="url(#cb{idx})"/>
  <rect width="{W}" height="{H}" rx="12" fill="url(#cglow{idx})"/>
  <rect width="{W}" height="{H}" rx="12" fill="url(#csheen{idx})"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="none" stroke="{accent}" stroke-opacity="0.42"/>
  <g transform="translate({ix:.1f}, {iy:.1f})">{_icon_svg(icon_key, cache, isz)}</g>
  <text x="{W / 2:.1f}" y="53" text-anchor="middle" fill="#F4F4F5" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="{lbl_sz}" font-weight="700">{_esc(label)}</text>
</svg>'''
        out.append((fname, svg))
    return out


# ---------------------------------------------------------------------------
# Main Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    print(f"Generating profile SVGs for @{USERNAME}...")
    profile = load_profile_data()

    (ASSETS / "welcome.svg").write_text(render_welcome(), encoding="utf-8")
    (ASSETS / "hero.svg").write_text(render_hero(profile), encoding="utf-8")
    (ASSETS / "wrapped.svg").write_text(render_wrapped(profile), encoding="utf-8")
    (ASSETS / "techstack.svg").write_text(render_techstack(), encoding="utf-8")
    (ASSETS / "activity.svg").write_text(render_activity(profile), encoding="utf-8")
    (ASSETS / "city.svg").write_text(render_city(profile), encoding="utf-8")
    (ASSETS / "connect-header.svg").write_text(render_connect_header(), encoding="utf-8")
    (ASSETS / "footer.svg").write_text(render_footer(), encoding="utf-8")

    for fname, svg_content in render_connect_cards():
        (ASSETS / fname).write_text(svg_content, encoding="utf-8")

    # Top 4 most recently pushed public non-fork repos (excluding profile repo itself)
    recent_repos = [r for r in profile["repos"] if r["name"].lower() != USERNAME.lower()][:4]
    for i, repo in enumerate(recent_repos):
        (ASSETS / f"continue-{i + 1}.svg").write_text(render_continue_card(i, repo), encoding="utf-8")

    print(
        f"Done! Total={profile['total_contribs']}, Active={profile['active_days']}, "
        f"Busiest={profile['busiest_count']} ({profile['busiest_date']}), "
        f"LongestStreak={profile['longest_streak']}d, CurrentStreak={profile['current_streak']}d, "
        f"RecentRepos={[r['name'] for r in recent_repos]}"
    )


if __name__ == "__main__":
    main()

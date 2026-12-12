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
    W, H = 900, 56
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    now_ist = dt.datetime.now(ist)
    date_day_str = now_ist.strftime("%a · %b %d, %Y").upper()
    time_str = now_ist.strftime("%I:%M %p IST").lstrip("0")

    greetings = [
        "Welcome",
        "नमस्ते",
        "Ciao",
        "Bonjour",
        "Hola",
        "こんにちは",
        "안녕하세요",
        "Hallo",
        "Olá",
        "Merhaba",
        "Привет",
        "مرحبا",
        "Salve",
        "Sawubona",
    ]
    n = len(greetings)
    slot = 2.8  # seconds per greeting
    total_dur = n * slot  # 39.2s
    fade_pct = (0.7 / total_dur) * 100  # 0.7s silky cross-fade

    styles = []
    texts = []
    for i, word in enumerate(greetings):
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
            f'<text x="{W / 2}" y="36" text-anchor="middle" class="g{i}" '
            f'fill="url(#whiteGrad)" font-family="\'Georgia\', \'Palatino Linotype\', \'Book Antiqua\', \'Noto Sans Devanagari\', serif" '
            f'font-size="24" font-style="italic" font-weight="600" letter-spacing="0.8">{_esc(word)}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <style>
    {"".join(styles)}
  </style>
  <defs>
    <linearGradient id="welBg" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#0B0B0D"/>
      <stop offset="50%" stop-color="#141418"/>
      <stop offset="100%" stop-color="#0B0B0D"/>
    </linearGradient>
    <linearGradient id="whiteGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="55%" stop-color="#E4E4E7"/>
      <stop offset="100%" stop-color="#9CA3AF"/>
    </linearGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="12" fill="url(#welBg)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="none" stroke="#FFFFFF" stroke-opacity="0.14"/>

  <!-- Left: Date & Day -->
  <circle cx="26" cy="28" r="4" fill="#C8FF00"/>
  <text x="40" y="33" fill="#D4D4D8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="1.4">{_esc(date_day_str)}</text>

  <!-- Center: 14-Language Gradient Greeting -->
  {"".join(texts)}

  <!-- Right: Time (IST) -->
  <text x="{W - 24}" y="33" text-anchor="end" fill="#D4D4D8" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="1.4">{_esc(time_str)}</text>
</svg>'''


# ---------------------------------------------------------------------------
# 1. Hero Banner (Editorial Dark + Acid Lime + Full-Color Portrait + Ticker)
# ---------------------------------------------------------------------------

def render_hero(p: dict[str, Any]) -> str:
    W, H = 900, 420
    lime = "#C8FF00"
    ticker_items = "✦  TYPESCRIPT  ✦  PYTHON  ✦  JAVASCRIPT  ✦  REACT  ✦  NEXT.JS  ✦  NODE.JS  ✦  HTML  ✦  CSS  ✦  SYSTEMS  "
    ticker_full = ticker_items * 4

    avatar_tag = ""
    if p["avatar_b64"]:
        avatar_tag = f'''
  <g clip-path="url(#heroClip)">
    <image href="data:image/jpeg;base64,{p["avatar_b64"]}" x="455" y="34" width="445" height="355" preserveAspectRatio="xMidYMin slice"/>
    <!-- Smooth left & bottom fade into dark editorial canvas -->
    <rect x="440" y="34" width="260" height="355" fill="url(#fadeLeft)"/>
    <rect x="440" y="260" width="460" height="130" fill="url(#fadeBottom)"/>
    <rect x="455" y="34" width="445" height="355" fill="url(#vignetteRight)" opacity="0.55"/>
  </g>'''

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <clipPath id="heroClip">
      <rect x="0" y="0" width="{W}" height="{H}" rx="14"/>
    </clipPath>
    <clipPath id="tickerClip">
      <rect x="0" y="{H - 46}" width="{W}" height="46"/>
    </clipPath>
    <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B0B0D"/>
      <stop offset="60%" stop-color="#101013"/>
      <stop offset="100%" stop-color="#09090B"/>
    </linearGradient>
    <linearGradient id="fadeLeft" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#0B0B0D" stop-opacity="1"/>
      <stop offset="35%" stop-color="#0B0B0D" stop-opacity="0.88"/>
      <stop offset="75%" stop-color="#0B0B0D" stop-opacity="0.25"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="fadeBottom" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B0B0D" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="vignetteRight" x1="0" y1="0" x2="1" y2="0">
      <stop offset="70%" stop-color="#0B0B0D" stop-opacity="0"/>
      <stop offset="100%" stop-color="#0B0B0D" stop-opacity="0.85"/>
    </linearGradient>
  </defs>

  <g clip-path="url(#heroClip)">
    <rect width="{W}" height="{H}" fill="url(#bgGrad)"/>

    <!-- Subtle editorial grid lines -->
    <line x1="36" y1="42" x2="{W - 36}" y2="42" stroke="#FFFFFF" stroke-opacity="0.12" stroke-width="1"/>
    <text x="36" y="27" fill="#A1A1AA" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">@SHIVAMVAULT</text>
    <text x="450" y="27" text-anchor="middle" fill="#71717A" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">(PORTFOLIO)</text>
    <text x="{W - 36}" y="27" text-anchor="end" fill="#A1A1AA" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.6">BASED IN LUCKNOW</text>

    <!-- Full-color blended portrait on right -->
    {avatar_tag}

    <!-- Left Editorial Typography -->
    <rect x="36" y="80" width="11" height="11" fill="{lime}" rx="1.5"/>
    <text x="56" y="90" fill="#E4E4E7" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13" font-weight="700" letter-spacing="2.2">HI, I&apos;M</text>

    <!-- Main Bold Display Name -->
    <text x="34" y="168" fill="#FAFAFA" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="78" font-weight="900" letter-spacing="-2.5">SHIVAM CH</text>
    <rect x="498" y="152" width="16" height="16" fill="{lime}" rx="2"/>

    <!-- Outlined Subtitle -->
    <text x="36" y="222" fill="none" stroke="#E4E4E7" stroke-width="1.6" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="44" font-weight="900" letter-spacing="0.5">FULL-STACK</text>
    <text x="36" y="268" fill="none" stroke="#E4E4E7" stroke-width="1.6" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="44" font-weight="900" letter-spacing="0.5">DEVELOPER</text>

    <!-- Custom Tagline Pill -->
    <rect x="36" y="286" width="234" height="24" rx="4" fill="#18181B" stroke="{lime}" stroke-opacity="0.45" stroke-width="1"/>
    <text x="48" y="302" fill="{lime}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.4">// SYSTEMS &amp; STARTUPS</text>

    <!-- Scroll Indicator -->
    <text x="36" y="348" fill="#71717A" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" letter-spacing="1.5">(SCROLL)</text>
    <text x="104" y="349" fill="{lime}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="14" font-weight="700">↓</text>

    <!-- Bottom Acid-Lime Animated Marquee Bar -->
    <rect x="0" y="{H - 46}" width="{W}" height="46" fill="{lime}"/>
    <g clip-path="url(#tickerClip)">
      <g>
        <animateTransform attributeName="transform" type="translate" from="0 0" to="-920 0" dur="18s" repeatCount="indefinite"/>
        <text x="0" y="{H - 16}" fill="#09090B" font-family="'Arial Black', 'Impact', 'Segoe UI', sans-serif" font-size="19" font-weight="900" letter-spacing="1.5">{_esc(ticker_full)}</text>
      </g>
    </g>

    <!-- Crisp Outer Border -->
    <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#FFFFFF" stroke-opacity="0.12"/>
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

    # Cumulative progress bar segments (6) — all phase-locked to begin="0s"
    seg_w = 132
    seg_gap = 8
    start_x = 32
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
          <circle cx="755" cy="128" r="68"/>
        </clipPath>
      </defs>
      <circle cx="755" cy="128" r="71" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-opacity="0.92"/>
      <image href="data:image/jpeg;base64,{p["avatar_b64"]}" x="687" y="60" width="136" height="136" clip-path="url(#wrappedAvatar)" preserveAspectRatio="xMidYMid slice"/>'''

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

  <rect class="wrap-bg" width="{W}" height="{H}" rx="14"/>
  <rect width="{W}" height="{H}" rx="14" fill="url(#wrapSheen)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#FFFFFF" stroke-opacity="0.18"/>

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
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">2 / 6</text>
  </g>

  <!-- SLIDE 3: Top Language -->
  <g class="s3">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="56" font-weight="900" letter-spacing="-1.5">{_esc(p["top_lang"])}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">was my top language</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">{top_lang_pct}% of my primary repositories.</text>
    <rect x="708" y="64" width="144" height="132" rx="14" fill="#FFFFFF" fill-opacity="0.94"/>
    <text x="780" y="154" text-anchor="middle" fill="#2563EB" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="64" font-weight="900" letter-spacing="-2">{_esc(top_lang_code)}</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">3 / 6</text>
  </g>

  <!-- SLIDE 4: Busiest Day -->
  <g class="s4">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="58" font-weight="900" letter-spacing="-1.5">{_esc(p["busiest_weekday_plural"])}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">were my busiest day</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">{p["busiest_weekday_count"]} contributions landed on a {_esc(p["busiest_weekday_singular"])} (peak: {p["busiest_count"]}).</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">4 / 6</text>
  </g>

  <!-- SLIDE 5: Longest Streak -->
  <g class="s5">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="62" font-weight="900" letter-spacing="-1.8">{p["longest_streak"]} days</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">my longest streak</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">Showing up, day after day. Current streak: {p["current_streak"]}d.</text>
    <text x="{W - 36}" y="{H - 22}" text-anchor="end" fill="#FFFFFF" fill-opacity="0.88" font-family="ui-monospace, Consolas, monospace" font-size="12.5" font-weight="700">5 / 6</text>
  </g>

  <!-- SLIDE 6: Most Starred Project -->
  <g class="s6">
    <text x="36" y="128" fill="#FFFFFF" font-family="'Arial Black', 'Segoe UI', sans-serif" font-size="56" font-weight="900" letter-spacing="-1.5">{_esc(star_name)}</text>
    <text x="36" y="164" fill="#FFFFFF" font-family="'Segoe UI', system-ui, sans-serif" font-size="22" font-weight="700">my most-starred project · ★ {star_count}</text>
    <text x="36" y="192" fill="#FFFFFF" fill-opacity="0.85" font-family="'Segoe UI', system-ui, sans-serif" font-size="14.5">Built in the open.</text>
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

    px0, px1 = 56, W - 32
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
      <stop offset="0%" stop-color="#060D1A"/>
      <stop offset="55%" stop-color="#081426"/>
      <stop offset="100%" stop-color="#050B16"/>
    </linearGradient>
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

  <rect width="{W}" height="{H}" rx="14" fill="url(#actBg)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#1E3A5F" stroke-opacity="0.8"/>

  <!-- Header -->
  <text x="34" y="30" fill="#64748B" font-family="ui-monospace, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8">CONTRIBUTION ACTIVITY · @{_esc(p["login"].upper())}</text>

  <!-- 4 KPIs -->
  <text x="34" y="66" fill="#38BDF8" font-family="'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800">{total_90}</text>
  <text x="34" y="84" fill="#94A3B8" font-family="'Segoe UI', system-ui, sans-serif" font-size="11.5">contributions · last 90 days</text>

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

  <!-- Peak Marker & Callout -->
  <circle cx="{pk_x:.1f}" cy="{pk_y:.1f}" r="11" fill="#38BDF8" fill-opacity="0.22"/>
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
            return ("#134E4A", "#0F3D3A", "#0B2E2C")
        ratio = c / max_c
        if ratio < 0.25:
            return ("#2DD4BF", "#14B8A6", "#0D9488")
        if ratio < 0.6:
            return ("#5EEAD4", "#2DD4BF", "#0F766E")
        return ("#A7F3D0", "#5EEAD4", "#14B8A6")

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
      <stop offset="0%" stop-color="#052321"/>
      <stop offset="55%" stop-color="#093B36"/>
      <stop offset="100%" stop-color="#041917"/>
    </linearGradient>
    <radialGradient id="cityGlow" cx="0.65" cy="0.45" r="0.55">
      <stop offset="0%" stop-color="#2DD4BF" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#052321" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{W}" height="{H}" rx="14" fill="url(#cityBg)"/>
  <rect width="{W}" height="{H}" rx="14" fill="url(#cityGlow)"/>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#2DD4BF" stroke-opacity="0.28"/>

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
# 6. Tech Stack Showcase (Logos Only · Overhead Lamp · Pull-String Toggle)
# ---------------------------------------------------------------------------

def _tech_icons() -> list[tuple[str, str]]:
    """Returns 15 (accent_color, inner_svg_at_0_0_to_32_32) logo-only tuples."""
    return [
        # 1. HTML5
        ("#E34F26", '<path d="M5 3h22l-2 22-9 3-9-3L5 3z" fill="#E34F26"/><path d="M16 5v21.2l7.2-2.4L24.8 5H16z" fill="#EF652A"/><path d="M16 11H10.5l.4 4.2H16v3.4h-4.7l.3 3.2L16 23v3.2l-6.6-2-.8-9.2h-.1L8 8.2h8V11z" fill="#EBEBEB"/><path d="M16 11v-2.8h7.6l-.3 2.8H16zm0 4.2h5.2l-.5 5.4-4.7 1.4v3.2l6.6-2 .9-10.8H16v2.8z" fill="#FFF"/>'),
        # 2. CSS3
        ("#1572B6", '<path d="M5 3h22l-2 22-9 3-9-3L5 3z" fill="#1572B6"/><path d="M16 5v21.2l7.2-2.4L24.8 5H16z" fill="#33A9DC"/><path d="M9.5 8.2H16V11h-3.6l.2 2.4H16v2.8h-5.8l-.7-8zm.9 10.2h2.8l.2 2.2 2.6.8v3l-5.2-1.6-.4-4.4z" fill="#EBEBEB"/><path d="M16 8.2h6.8l-.7 8H16v-2.8h3.5l.2-2.4H16V8.2zm0 8h5.7l-.6 6.6L16 24.4v-3l2.7-.8.3-2.6H16v-1.8z" fill="#FFF"/>'),
        # 3. JavaScript
        ("#F7DF1E", '<rect x="3" y="3" width="26" height="26" rx="4" fill="#F7DF1E"/><text x="25" y="25" text-anchor="end" fill="#09090B" font-family="\'Arial Black\', sans-serif" font-size="14" font-weight="900">JS</text>'),
        # 4. TypeScript
        ("#3178C6", '<rect x="3" y="3" width="26" height="26" rx="4" fill="#3178C6"/><text x="25" y="25" text-anchor="end" fill="#FFFFFF" font-family="\'Arial Black\', sans-serif" font-size="14" font-weight="900">TS</text>'),
        # 5. React
        ("#61DAFB", '<circle cx="16" cy="16" r="2.8" fill="#61DAFB"/><g fill="none" stroke="#61DAFB" stroke-width="1.6"><ellipse cx="16" cy="16" rx="12.5" ry="4.8"/><ellipse cx="16" cy="16" rx="12.5" ry="4.8" transform="rotate(60 16 16)"/><ellipse cx="16" cy="16" rx="12.5" ry="4.8" transform="rotate(120 16 16)"/></g>'),
        # 6. Next.js
        ("#E4E4E7", '<circle cx="16" cy="16" r="13" fill="#09090B" stroke="#E4E4E7" stroke-width="1.5"/><path d="M11.5 21.5V10.5l10.2 12.6" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><line x1="20.5" y1="10.5" x2="20.5" y2="18.2" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"/>'),
        # 7. Tailwind CSS
        ("#38BDF8", '<path d="M16 9c-3.7 0-6 1.8-7 5.5 1.4-1.8 3-2.5 4.9-2 1.1.3 1.8 1.1 2.7 2 1.4 1.4 3 3 6.4 3 3.7 0 6-1.8 7-5.5-1.4 1.8-3 2.5-4.9 2-1.1-.3-1.8-1.1-2.7-2C21 10.6 19.4 9 16 9zm-7 8.5c-3.7 0-6 1.8-7 5.5 1.4-1.8 3-2.5 4.9-2 1.1.3 1.8 1.1 2.7 2 1.4 1.4 3 3 6.4 3 3.7 0 6-1.8 7-5.5-1.4 1.8-3 2.5-4.9 2-1.1-.3-1.8-1.1-2.7-2-1.4-1.4-3-3-6.4-3z" transform="scale(0.9) translate(2 2)" fill="#38BDF8"/>'),
        # 8. Node.js
        ("#5FA04E", '<polygon points="16,2 28,9 28,23 16,30 4,23 4,9" fill="none" stroke="#5FA04E" stroke-width="2.2"/><text x="16" y="19.5" text-anchor="middle" fill="#5FA04E" font-family="\'Arial Black\', sans-serif" font-size="10.5" font-weight="900">JS</text>'),
        # 9. Python
        ("#3776AB", '<path d="M15.8 4c-5.2 0-4.9 2.3-4.9 2.3v2.4h5v.7H8.9S5.5 9 5.5 14.3s3 5.1 3 5.1h1.8v-2.5s-.1-3 2.9-3h5.1s2.8 0 2.8-2.7V6.8S21.5 4 15.8 4zm-2.8 1.6a1 1 0 1 1 0 2 1 1 0 0 1 0-2z" fill="#3776AB"/><path d="M16.2 28c5.2 0 4.9-2.3 4.9-2.3v-2.4h-5v-.7h7s3.4.4 3.4-4.9-3-5.1-3-5.1h-1.8v2.5s.1 3-2.9 3h-5.1s-2.8 0-2.8 2.7v4.4S10.5 28 16.2 28zm2.8-1.6a1 1 0 1 1 0-2 1 1 0 0 1 0 2z" fill="#FFD43B"/>'),
        # 10. SQL / Database
        ("#38BDF8", '<ellipse cx="16" cy="8" rx="9.5" ry="3.5" fill="none" stroke="#38BDF8" stroke-width="2"/><path d="M6.5 8v16c0 1.9 4.3 3.5 9.5 3.5s9.5-1.6 9.5-3.5V8" fill="none" stroke="#38BDF8" stroke-width="2"/><path d="M6.5 13.5c0 1.9 4.3 3.5 9.5 3.5s9.5-1.6 9.5-3.5" fill="none" stroke="#38BDF8" stroke-width="1.8"/><path d="M6.5 19c0 1.9 4.3 3.5 9.5 3.5s9.5-1.6 9.5-3.5" fill="none" stroke="#38BDF8" stroke-width="1.8"/>'),
        # 11. Git
        ("#F05032", '<rect x="6.5" y="6.5" width="19" height="19" rx="3" transform="rotate(45 16 16)" fill="#F05032"/><line x1="12.5" y1="9.5" x2="19.5" y2="16.5" stroke="#FFF" stroke-width="2" stroke-linecap="round"/><line x1="16" y1="13" x2="16" y2="21.5" stroke="#FFF" stroke-width="2" stroke-linecap="round"/><circle cx="16" cy="13" r="2" fill="#FFF"/><circle cx="19.5" cy="16.5" r="2" fill="#FFF"/><circle cx="16" cy="21.5" r="2" fill="#FFF"/>'),
        # 12. GitHub
        ("#F0F6FC", '<path d="M16 3.2C9 3.2 3.4 8.9 3.4 16c0 5.7 3.6 10.5 8.6 12.2.6.1.9-.3.9-.6v-2.2c-3.5.8-4.2-1.5-4.2-1.5-.6-1.5-1.4-1.9-1.4-1.9-1.1-.8.1-.8.1-.8 1.3.1 1.9 1.3 1.9 1.3 1.1 2 3 1.4 3.7 1.1.1-.8.4-1.4.8-1.7-2.8-.3-5.7-1.4-5.7-6.4 0-1.4.5-2.6 1.3-3.5-.1-.3-.6-1.6.1-3.4 0 0 1.1-.4 3.5 1.3 1-.3 2.1-.4 3.2-.4s2.2.1 3.2.4c2.4-1.7 3.5-1.3 3.5-1.3.7 1.8.2 3.1.1 3.4.8.9 1.3 2.1 1.3 3.5 0 5-2.9 6.1-5.8 6.4.5.4.9 1.2.9 2.4v3.5c0 .3.2.7.9.6 5-1.7 8.6-6.5 8.6-12.2 0-7.1-5.6-12.8-12.6-12.8z" fill="#F0F6FC"/>'),
        # 13. Vercel
        ("#FFFFFF", '<polygon points="16,5 28,26 4,26" fill="#FFFFFF"/>'),
        # 14. Docker
        ("#2496ED", '<rect x="13" y="8" width="3.5" height="3.2" fill="#2496ED"/><rect x="17.2" y="8" width="3.5" height="3.2" fill="#2496ED"/><rect x="8.8" y="12" width="3.5" height="3.2" fill="#2496ED"/><rect x="13" y="12" width="3.5" height="3.2" fill="#2496ED"/><rect x="17.2" y="12" width="3.5" height="3.2" fill="#2496ED"/><path d="M4.5 16.5h20.5c1.5 0 2.5-.6 3.2-1.5.5 1.2.4 3-.8 4.6-1.8 2.4-4.6 3.9-9.4 3.9-6.2 0-11-3.1-13.5-7z" fill="#2496ED"/>'),
        # 15. Figma
        ("#A259FF", '<path d="M12.5 4h3.5v7.5h-3.5a3.75 3.75 0 1 1 0-7.5z" fill="#F24E1E"/><path d="M16 4h3.5a3.75 3.75 0 1 1 0 7.5H16V4z" fill="#FF7262"/><path d="M16 15.25a3.75 3.75 0 1 1 7.5 0 3.75 3.75 0 1 1-7.5 0z" fill="#1ABCFE"/><path d="M8.75 15.25A3.75 3.75 0 0 1 12.5 11.5H16v7.5h-3.5a3.75 3.75 0 0 1-3.75-3.75z" fill="#A259FF"/><path d="M8.75 22.75A3.75 3.75 0 0 1 12.5 19H16v3.75a3.75 3.75 0 1 1-7.25 0z" fill="#0ACF83"/>'),
    ]


def render_techstack() -> str:
    W, H = 900, 365
    icons = _tech_icons()

    # 5 cols x 3 rows grid
    cols, rows = 5, 3
    tile_w, tile_h = 138, 66
    gap_x, gap_y = 18, 16
    grid_w = cols * tile_w + (cols - 1) * gap_x  # 762
    start_x = (W - grid_w) / 2  # 69
    start_y = 114

    tiles_svg: list[str] = []
    for idx, (accent, icon_inner) in enumerate(icons):
        r = idx // cols
        c = idx % cols
        tx = start_x + c * (tile_w + gap_x)
        ty = start_y + r * (tile_h + gap_y)
        ix = tx + (tile_w - 32) / 2
        iy = ty + (tile_h - 32) / 2
        tiles_svg.append(
            f'<g>'
            f'<rect x="{tx:.1f}" y="{ty:.1f}" width="{tile_w}" height="{tile_h}" rx="10" fill="#111622" fill-opacity="0.88" stroke="{accent}" stroke-opacity="0.32" stroke-width="1.2"/>'
            f'<g transform="translate({ix:.1f}, {iy:.1f})">{icon_inner}</g>'
            f'</g>'
        )

    # 12s cycle: Lights ON (0%..62%), Pull string tugs & turns OFF (62%..66%), Lights OFF (66%..92%), Pull string tugs & turns ON (92%..96%)
    anim_css = """
      .light-on { animation: lightToggle 12s ease-in-out infinite; }
      .dark-veil { animation: veilToggle 12s ease-in-out infinite; }
      .pull-cord { animation: cordPull 12s cubic-bezier(0.4, 0, 0.2, 1) infinite; }
      @keyframes lightToggle {
        0%, 60%  { opacity: 1; }
        65%, 91% { opacity: 0.06; }
        96%, 100%{ opacity: 1; }
      }
      @keyframes veilToggle {
        0%, 60%  { opacity: 0; }
        65%, 91% { opacity: 0.68; }
        96%, 100%{ opacity: 0; }
      }
      @keyframes cordPull {
        0%, 57%  { transform: translateY(0px); }
        61%      { transform: translateY(15px); }
        65%, 88% { transform: translateY(0px); }
        92%      { transform: translateY(15px); }
        96%, 100%{ transform: translateY(0px); }
      }
    """

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <style>{anim_css}</style>
  <defs>
    <clipPath id="techClip">
      <rect width="{W}" height="{H}" rx="14"/>
    </clipPath>
    <linearGradient id="techBg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0B0E17"/>
      <stop offset="100%" stop-color="#070910"/>
    </linearGradient>
    <linearGradient id="topBeam" x1="0.5" y1="0" x2="0.5" y2="1">
      <stop offset="0%" stop-color="#FDE68A" stop-opacity="0.34"/>
      <stop offset="45%" stop-color="#FBBF24" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#FBBF24" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="bulbGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0%" stop-color="#FEF08A" stop-opacity="0.95"/>
      <stop offset="45%" stop-color="#F59E0B" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#F59E0B" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <g clip-path="url(#techClip)">
    <rect width="{W}" height="{H}" fill="url(#techBg)"/>

    <!-- Header -->
    <text x="69" y="42" fill="#FBBF24" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="11.5" font-weight="700" letter-spacing="1.8">// TECH ARSENAL</text>
    <text x="69" y="74" fill="#F8FAFC" font-family="'Segoe UI', system-ui, sans-serif" font-size="28" font-weight="800" letter-spacing="-0.6">Tools I build with</text>
    <text x="{W - 69}" y="42" text-anchor="end" fill="#64748B" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="11" letter-spacing="1.6">15 TECHNOLOGIES</text>

    <!-- Logo-Only 5x3 Grid -->
    {"".join(tiles_svg)}

    <!-- Lights-Off Mood Veil -->
    <rect class="dark-veil" x="0" y="96" width="{W}" height="{H - 96}" fill="#030509"/>

    <!-- Top Volumetric Spotlight Cone (behind lamp shade, over tiles) -->
    <g class="light-on">
      <polygon points="430,36 470,36 860,365 40,365" fill="url(#topBeam)"/>
      <circle cx="450" cy="40" r="46" fill="url(#bulbGlow)"/>
    </g>

    <!-- Overhead Pendant Lamp Fixture (Top Center) -->
    <line x1="450" y1="0" x2="450" y2="20" stroke="#475569" stroke-width="2.5"/>
    <path d="M424 36 C424 20, 476 20, 476 36 Z" fill="#1E293B" stroke="#94A3B8" stroke-opacity="0.45" stroke-width="1.2"/>
    <circle class="light-on" cx="450" cy="39" r="7" fill="#FEF08A"/>
    <circle cx="450" cy="39" r="7" fill="#334155" fill-opacity="0.3"/>

    <!-- Pull String & Tassel Knob (Next to Lamp) -->
    <g class="pull-cord">
      <line x1="474" y1="30" x2="474" y2="86" stroke="#94A3B8" stroke-width="1.4" stroke-dasharray="2.5 2"/>
      <circle cx="474" cy="48" r="1.8" fill="#CBD5E1"/>
      <circle cx="474" cy="62" r="1.8" fill="#CBD5E1"/>
      <circle cx="474" cy="76" r="1.8" fill="#CBD5E1"/>
      <rect x="469.5" y="86" width="9" height="13" rx="4.5" fill="#FBBF24" stroke="#FEF08A" stroke-width="1"/>
    </g>

    <!-- Outer Border -->
    <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#FBBF24" stroke-opacity="0.24"/>
  </g>
</svg>'''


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

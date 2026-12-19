"""Build the profile dashboard cards (SVG) from real GitHub data.

Standard library plus the GitHub CLI, which GitHub Actions runners already have.
Only public repositories owned by the user are named or counted per repository.
"""
import datetime as dt
import html
import json
import math
import pathlib
import subprocess
import sys

USER = "Yukivid"
OUT = pathlib.Path(__file__).resolve().parent.parent / "assets" / "cards"

# Repository name -> language, for repositories where GitHub detects the wrong one.
LANGUAGE_FIXES = {}

BG, BORDER, TITLE, TEXT, MUTED = "#0a0f1f", "#1e2b52", "#22d3ee", "#e6edff", "#8fa3cc"
BLUE, PURPLE = "#3b82f6", "#8b5cf6"
PALETTE = ["#22d3ee", "#3b82f6", "#8b5cf6", "#60a5fa", "#a78bfa", "#0ea5e9", "#64748b"]
FONT = "Segoe UI, -apple-system, Helvetica, Arial, sans-serif"


def graphql(query, **variables):
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        cmd += ["-F", f"{key}={value}"]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise SystemExit(f"GitHub query failed: {result.stderr.strip()}")
    return json.loads(result.stdout)["data"]


def stars_from_others():
    """Stars given by other people. Returns 0, which hides the row, if stargazers cannot be listed."""
    try:
        repos = graphql(
            """query($login:String!){user(login:$login){
            repositories(first:100,ownerAffiliations:OWNER,privacy:PUBLIC,isFork:false){
              nodes{stargazerCount stargazers(first:100){nodes{login}}}}}}""",
            login=USER,
        )["user"]["repositories"]["nodes"]
    except SystemExit as error:
        print(f"Stars not counted. {error}", file=sys.stderr)
        return 0
    # Starring your own repository is not earning a star.
    return sum(r["stargazerCount"] - any(s["login"] == USER for s in r["stargazers"]["nodes"]) for r in repos)


def collect():
    user = graphql(
        """query($login:String!){user(login:$login){createdAt
        contributionsCollection{contributionYears contributionCalendar{totalContributions
          weeks{contributionDays{date contributionCount}}}}
        repositories(first:100,ownerAffiliations:OWNER,privacy:PUBLIC,isFork:false){
          totalCount nodes{name primaryLanguage{name}}}}}""",
        login=USER,
    )["user"]
    repos = user["repositories"]["nodes"]
    language = {r["name"]: LANGUAGE_FIXES.get(r["name"]) or (r["primaryLanguage"] or {}).get("name") for r in repos}

    total, commits = 0, {}
    for year in user["contributionsCollection"]["contributionYears"]:
        c = graphql(
            """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
            contributionsCollection(from:$from,to:$to){contributionCalendar{totalContributions}
              commitContributionsByRepository(maxRepositories:100){
                repository{name isPrivate owner{login}} contributions{totalCount}}}}}""",
            login=USER, **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
        )["user"]["contributionsCollection"]
        total += c["contributionCalendar"]["totalContributions"]
        for item in c["commitContributionsByRepository"]:
            repo = item["repository"]
            if not repo["isPrivate"] and repo["owner"]["login"] == USER and repo["name"] in language:
                commits[repo["name"]] = commits.get(repo["name"], 0) + item["contributions"]["totalCount"]

    by_repo, by_commit = {}, {}
    for name, lang in language.items():
        if lang:
            by_repo[lang] = by_repo.get(lang, 0) + 1
            by_commit[lang] = by_commit.get(lang, 0) + commits.get(name, 0)

    months = {}
    for week in user["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            key = day["date"][:7]
            months[key] = months.get(key, 0) + day["contributionCount"]

    return {
        "since": int(user["createdAt"][:4]),
        "repos": user["repositories"]["totalCount"],
        "stars": stars_from_others(),
        "total": total,
        "last_year": user["contributionsCollection"]["contributionCalendar"]["totalContributions"],
        "commits": sum(commits.values()),
        "languages": len(by_repo),
        "by_repo": by_repo,
        "by_commit": {k: v for k, v in by_commit.items() if v},
        "months": sorted(months.items())[-12:],
    }


def text(x, y, value, size=14, fill=TEXT, anchor="start", weight=400):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{html.escape(str(value))}</text>')


def card(name, width, height, title, body):
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{html.escape(title)}" font-family="{FONT}">'
        f'<defs><linearGradient id="top" x1="0" x2="1"><stop offset="0" stop-color="{TITLE}"/>'
        f'<stop offset="0.55" stop-color="{BLUE}"/><stop offset="1" stop-color="{PURPLE}"/></linearGradient>'
        f'<linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BLUE}" stop-opacity="0.45"/>'
        f'<stop offset="1" stop-color="{BLUE}" stop-opacity="0"/></linearGradient></defs>'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" fill="{BG}" stroke="{BORDER}"/>'
        f'<rect x="20" y="0" width="{width - 40}" height="2" fill="url(#top)"/>'
        + text(20, 32, title, 16, TITLE, weight=600) + body + "</svg>"
    )
    (OUT / name).write_text(svg, encoding="utf-8", newline="\n")


def rows(items):
    out = []
    for i, (label, value) in enumerate(items):
        y = 70 + (3 - len(items)) * 15 + i * 30
        out.append(f'<circle cx="26" cy="{y - 5}" r="4" fill="{PALETTE[i % 3]}"/>')
        out.append(text(40, y, label, 14, MUTED) + text(250, y, value, 15, TEXT, "end", 600))
    return "".join(out)


def ring(cx, cy, big, small):
    return (f'<circle cx="{cx}" cy="{cy}" r="52" fill="none" stroke="{BORDER}" stroke-width="7"/>'
            f'<circle cx="{cx}" cy="{cy}" r="52" fill="none" stroke="url(#top)" stroke-width="7" '
            f'stroke-linecap="round" stroke-dasharray="245 327" transform="rotate(-90 {cx} {cy})"/>'
            + text(cx, cy + 6, big, 28, TEXT, "middle", 700) + text(cx, cy + 26, small, 11, MUTED, "middle"))


def donut(name, title, data):
    ordered = sorted(data.items(), key=lambda kv: -kv[1])
    if len(ordered) > 6:
        ordered = ordered[:5] + [("Other", sum(v for _, v in ordered[5:]))]
    total = sum(v for _, v in ordered) or 1
    body, offset, length = [], 0.0, 2 * math.pi * 54
    for i, (lang, count) in enumerate(ordered):
        share = count / total
        body.append(f'<circle cx="320" cy="116" r="54" fill="none" stroke="{PALETTE[i]}" stroke-width="22" '
                    f'stroke-dasharray="{share * length:.2f} {length:.2f}" stroke-dashoffset="{-offset * length:.2f}" '
                    f'transform="rotate(-90 320 116)"/>')
        y = 62 + i * 23
        body.append(f'<rect x="20" y="{y - 10}" width="11" height="11" rx="2" fill="{PALETTE[i]}"/>')
        body.append(text(38, y, lang, 13, TEXT) + text(215, y, f"{share:.0%}", 13, MUTED, "end"))
        offset += share
    body.append(text(320, 121, total, 17, TEXT, "middle", 700))
    card(name, 410, 200, title, "".join(body))


def activity(months, total):
    left, right, top, base = 46, 800, 62, 188
    peak = max([v for _, v in months] + [4])
    step = (right - left) / max(len(months) - 1, 1)
    points = [(left + i * step, base - v / peak * (base - top)) for i, (_, v) in enumerate(months)]
    body = [f'<line x1="{left - 14}" y1="{y}" x2="{right + 14}" y2="{y}" stroke="{BORDER}" stroke-dasharray="3 5"/>'
            for y in (top, (top + base) / 2, base)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    body.append(f'<polygon points="{left},{base} {line} {points[-1][0]:.1f},{base}" fill="url(#fill)"/>')
    body.append(f'<polyline points="{line}" fill="none" stroke="{TITLE}" stroke-width="2.5" stroke-linejoin="round"/>')
    for (month, value), (x, y) in zip(months, points):
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{BG}" stroke="{TITLE}" stroke-width="2"/>')
        if value:
            body.append(text(f"{x:.1f}", f"{y - 10:.1f}", value, 12, TEXT, "middle", 600))
        body.append(text(f"{x:.1f}", 208, dt.date.fromisoformat(month + "-01").strftime("%b %y"), 11, MUTED, "middle"))
    body.append(text(808, 32, f"{total} contributions in the last 12 months", 12, MUTED, "end"))
    card("activity.svg", 830, 224, "Contribution activity", "".join(body))


def chips(name, title, labels):
    x, y, lines = 20, 50, [[]]
    for label in labels:
        width = int(len(label) * 7.1) + 26
        if x + width > 810:
            lines.append([])
            x = 20
        lines[-1].append((x, width, label))
        x += width + 10
    body = []
    for i, line in enumerate(lines):
        used = line[-1][0] + line[-1][1] - line[0][0]
        shift = (830 - used) / 2 - line[0][0]
        for x, width, label in line:
            colour = PALETTE[len(body) % 3]
            body.append(f'<g><rect x="{x + shift:.1f}" y="{y + i * 38}" width="{width}" height="28" rx="14" '
                        f'fill="none" stroke="{colour}"/>'
                        + text(f"{x + shift + width / 2:.1f}", y + i * 38 + 19, label, 13, TEXT, "middle") + "</g>")
    card(name, 830, 50 + len(lines) * 38 + 8, title, "".join(body))


def achievements():
    tiles = [(20, TITLE, "Hackathon semifinalist", "Raptee CodeVolt'25, with EVXpert"),
             (420, PURPLE, "Research, 2025", "IoT-based unauthorized animal detection")]
    body = []
    for x, colour, head, sub in tiles:
        body.append(f'<rect x="{x}" y="48" width="390" height="62" rx="8" fill="none" stroke="{BORDER}"/>'
                    f'<rect x="{x}" y="60" width="3" height="38" fill="{colour}"/>'
                    + text(x + 20, 74, head, 15, TEXT, weight=600) + text(x + 20, 96, sub, 13, MUTED))
    card("achievements.svg", 830, 128, "Achievements", "".join(body))


def main():
    d = collect()
    if not d["repos"] or not d["commits"]:
        raise SystemExit("GitHub returned no repositories or commits; keeping the existing cards.")
    OUT.mkdir(parents=True, exist_ok=True)
    stats = [("Commits to my public repos", d["commits"]), ("Contributions, last 12 months", d["last_year"])]
    if d["stars"]:
        stats.append(("Stars earned", d["stars"]))
    card("stats.svg", 410, 200, "GitHub statistics", rows(stats) + ring(335, 112, d["total"], "contributions"))
    card("overview.svg", 410, 200, "Overview",
         rows([("Primary languages", d["languages"]), ("On GitHub since", d["since"]), ("Based in", "India")])
         + ring(335, 112, d["repos"], "public repos"))
    chips("focus.svg", "AI and engineering focus",
          ["LangGraph", "LangChain", "Multi-agent systems", "RAG", "Graph retrieval", "FAISS", "ChromaDB",
           "Tree-sitter", "LLM evaluation", "Prompt optimisation", "Reinforcement learning (PPO)", "Transformers",
           "XGBoost", "Image segmentation", "3D reconstruction", "COLMAP", "Meshroom", "REST APIs", "CI/CD"])
    achievements()
    activity(d["months"], d["last_year"])
    donut("languages-repo.svg", "Top languages by repository", d["by_repo"])
    donut("languages-commit.svg", "Top languages by my commits", d["by_commit"])
    print(json.dumps(d))


if __name__ == "__main__":
    main()

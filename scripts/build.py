#!/usr/bin/env python3
"""プロフィール README の「言語の割合」の画像を作り直す。

数え方
  - 先月末までの 12 か月に、自分のメールで作ったコミットを数える（マージコミットは除く）。
    今月の分は入れないので、月のどの日に動かしても同じ期間になる。
  - 言語はコミットで変更したファイルの拡張子で決める。1 コミットが複数の言語に触れたら等分する。
    Markdown・TeX・JSON・画像などコードでないものは数えない。
  - 対象は、自分が読めるリポジトリのうち、期間内に自分のコミットがあるもの（非公開・組織も含む）と、
    config の always_include（メールを切り替えたあとの Vault など、GitHub 上で自分と判定されないもの）。
  - リポジトリは既定ブランチだけを見る。フォークは除く。同じコミットは 1 回だけ数える。

使い方
  python3 scripts/build.py            # 取得して assets/ と README.md を更新
  python3 scripts/build.py --offline  # 取得せず、手元のキャッシュだけで作る

設定は scripts/config.local.json（Git に入れない）。リポジトリ名やメールは公開する画像・README に出さない。
Python 3.9 の標準ライブラリと git・gh だけで動く。
"""
import argparse
import collections
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, 'scripts', 'config.local.json')
CACHE = os.path.expanduser('~/Library/Caches/profile-langs')
REPOS_DIR = os.path.join(CACHE, 'repos')

# 拡張子 → 言語。ここにないものは数えない
EXT = {
    'cs': 'C#',
    'cpp': 'C++', 'cc': 'C++', 'cxx': 'C++', 'hpp': 'C++', 'hh': 'C++', 'hxx': 'C++', 'h': 'C++', 'ino': 'C++',
    'c': 'C',
    'py': 'Python', 'ipynb': 'Python',
    'r': 'R',
    'ts': 'TypeScript', 'tsx': 'TypeScript', 'mts': 'TypeScript', 'cts': 'TypeScript',
    'js': 'JavaScript', 'jsx': 'JavaScript', 'mjs': 'JavaScript', 'cjs': 'JavaScript', 'gs': 'JavaScript',
    'html': 'HTML', 'htm': 'HTML',
    'css': 'CSS', 'scss': 'CSS',
    'astro': 'Astro', 'vue': 'Vue', 'svelte': 'Svelte',
    'nim': 'Nim',
    'shader': 'ShaderLab', 'hlsl': 'HLSL', 'cginc': 'HLSL', 'compute': 'HLSL',
    'glsl': 'GLSL', 'vert': 'GLSL', 'frag': 'GLSL', 'geom': 'GLSL',
    'java': 'Java', 'kt': 'Kotlin', 'go': 'Go', 'rs': 'Rust', 'swift': 'Swift', 'lua': 'Lua',
    'rb': 'Ruby', 'php': 'PHP', 'dart': 'Dart', 'm': 'MATLAB',
    'sh': 'Shell', 'bash': 'Shell', 'zsh': 'Shell', 'ps1': 'PowerShell', 'bat': 'Batchfile',
}
# 他人のコードや生成物が入る場所。ここにあるファイルは数えない
SKIP_PATH = re.compile(
    r'(^|/)(node_modules|vendor|third_?party|dist|build|out|Library|Packages|Temp|Logs|obj|\.venv|venv|'
    r'site-packages|Plugins|TextMesh Pro|Samples|Oculus|MetaXR|Photon|ThirdParty)(/|$)'
    r'|\.min\.(js|css)$|\.d\.ts$', re.I)

# GitHub の言語の色（linguist）に合わせる
COLOR = {
    'C#': '#178600', 'C++': '#f34b7d', 'C': '#555555', 'Python': '#3572A5', 'R': '#198CE7',
    'TypeScript': '#3178c6', 'JavaScript': '#f1e05a', 'HTML': '#e34c26', 'CSS': '#663399',
    'Astro': '#ff5a03', 'Vue': '#41b883', 'Svelte': '#ff3e00', 'Nim': '#ffc200',
    'ShaderLab': '#222c37', 'HLSL': '#aace60', 'GLSL': '#5686a5', 'Java': '#b07219', 'Kotlin': '#A97BFF',
    'Go': '#00ADD8', 'Rust': '#dea584', 'Swift': '#F05138', 'Lua': '#000080', 'Ruby': '#701516',
    'PHP': '#4F5D95', 'Dart': '#00B4AB', 'MATLAB': '#e16737', 'Shell': '#89e051',
    'PowerShell': '#012456', 'Batchfile': '#C1F12E',
}
OTHER_COLOR = {'light': '#d1d9e0', 'dark': '#3d444d'}
THEME = {
    'light': dict(fg='#1f2328', sub='#59636e', track='#eff2f5'),
    'dark': dict(fg='#f0f6fc', sub='#9198a1', track='#262c36'),
}
WIDTH, COLS = 840, 4  # 画像の横幅と凡例の列数
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


def tool(name):
    path = shutil.which(name) or os.path.join('/opt/homebrew/bin', name)
    if not os.path.exists(path):
        sys.exit(f'{name} が見つかりません')
    return path


GH = None
GIT = None
# gh のログインで clone・fetch する（launchd から動かしても資格情報が引ける）
GIT_AUTH = ['-c', 'credential.helper=', '-c', 'credential.helper=!{gh} auth git-credential']


def gh_api(path):
    out = run([GH, 'api', '--paginate', path])
    # --paginate は配列をページごとに連結して返す
    items = []
    for chunk in re.split(r'(?<=\])\s*(?=\[)', out.strip()):
        if chunk:
            items.extend(json.loads(chunk))
    return items


def git(args, cwd=None):
    auth = [a.replace('{gh}', GH) for a in GIT_AUTH]
    return run([GIT] + auth + args, cwd=cwd)


def period(today):
    """集計する期間。先月末までの 12 か月の、最初の日と最後の日を返す。"""
    first_of_month = today.replace(day=1)
    return first_of_month.replace(year=today.year - 1), first_of_month - datetime.timedelta(days=1)


def local_time(day, clock):
    """この Mac の時刻帯での日時（例: 2026-01-01T00:00:00+09:00）。"""
    return datetime.datetime.combine(day, clock).astimezone()


def candidate_repos(cfg, since):
    repos = gh_api('user/repos?affiliation=owner,collaborator,organization_member&per_page=100')
    found = []
    exclude = set(cfg.get('exclude_repos', []))
    for r in repos:
        name = r['full_name']
        if r['fork'] or name in exclude or (r.get('pushed_at') or '') < since:
            continue
        if name in cfg.get('always_include', []):
            found.append(name)
            continue
        try:
            hit = json.loads(run([GH, 'api', f'repos/{name}/commits?author={cfg["login"]}&since={since}&per_page=1']))
        except subprocess.CalledProcessError:
            continue  # 空のリポジトリなど
        if hit:
            found.append(name)
    for name in cfg.get('always_include', []):
        if name not in found:
            found.append(name)
    return found


def sync(name):
    path = os.path.join(REPOS_DIR, name.replace('/', '__') + '.git')
    if os.path.isdir(path):
        git(['fetch', '--prune', '--quiet', 'origin', '+refs/heads/*:refs/heads/*'], cwd=path)
    else:
        os.makedirs(REPOS_DIR, exist_ok=True)
        # 中身（blob）は取らず、コミットとファイル名だけ取る
        git(['clone', '--quiet', '--bare', '--filter=blob:none', f'https://github.com/{name}.git', path])
    return path


def commits(path, emails, since, until):
    out = run([GIT, '-c', 'core.quotepath=off', 'log', 'HEAD', '--no-merges', f'--since={since}', f'--until={until}',
               '--format=%x1e%H%x1f%ae', '--name-only'], cwd=path)
    for block in out.split('\x1e')[1:]:
        head, _, files = block.partition('\n')
        sha, email = head.split('\x1f')
        if email.lower() in emails:
            yield sha, [f for f in files.splitlines() if f]


def language_of(path):
    if SKIP_PATH.search(path):
        return None
    ext = path.rsplit('.', 1)[-1].lower() if '.' in os.path.basename(path) else ''
    return EXT.get(ext)


def collect(cfg, offline, today):
    first, last = period(today)
    since_dt = local_time(first, datetime.time.min)
    since = since_dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    until = local_time(last, datetime.time(23, 59, 59)).isoformat()
    if offline:
        names = [d[:-4].replace('__', '/') for d in sorted(os.listdir(REPOS_DIR)) if d.endswith('.git')]
    else:
        names = candidate_repos(cfg, since)
    emails = {e.lower() for e in cfg['emails']}
    seen, total, langs = set(), 0, collections.Counter()
    per_repo = {}
    for name in names:
        path = os.path.join(REPOS_DIR, name.replace('/', '__') + '.git') if offline else sync(name)
        repo_langs, repo_commits = collections.Counter(), 0
        for sha, files in commits(path, emails, since, until):
            if sha in seen:
                continue
            seen.add(sha)
            touched = {l for l in map(language_of, files) if l}
            if not touched:
                continue
            repo_commits += 1
            for l in touched:
                repo_langs[l] += 1 / len(touched)
        total += repo_commits
        langs.update(repo_langs)
        per_repo[name] = dict(commits=repo_commits, languages={k: round(v, 2) for k, v in repo_langs.most_common()})
    return dict(since=first.isoformat(), until=last.isoformat(), commits=total,
                languages=[[k, v / total] for k, v in langs.most_common()] if total else [], per_repo=per_repo)


def fold(languages, keep):
    top = languages[:keep]  # 11 個 + Other で、凡例がちょうど 4 列 × 3 行になる
    rest = sum(s for _, s in languages) - sum(s for _, s in top)
    return top + ([['Other', rest]] if rest > 0.0005 else [])


def color_of(name, mode):
    if name == 'Other' or name not in COLOR:
        return OTHER_COLOR[mode]
    c = COLOR[name]
    if mode == 'dark':
        # 濃すぎる色（PowerShell の紺など）は暗い背景で見えないので、白を混ぜて明るくする
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        if 0.2126 * r + 0.7152 * g + 0.0722 * b < 70:
            r, g, b = (round(v + (255 - v) * 0.45) for v in (r, g, b))
            c = f'#{r:02x}{g:02x}{b:02x}'
    return c


def svg(data, mode):
    t = THEME[mode]
    items = fold(data["languages"], 11)
    # GitHub のプロフィール README は見出し 17.5px・本文 14px。画像はその幅（約 846px）にほぼ等倍で出るので、
    # 見出しは README の見出しより小さく、補足と凡例は本文より小さくして並べたときに浮かないようにする
    W, pad = WIDTH, 2
    cols, row_h = COLS, 24
    rows = (len(items) + cols - 1) // cols
    sub_y = 41                          # 説明文のベースライン（見出しとのあいだを空ける）
    bar_y, bar_h = 58, 8
    first = bar_y + bar_h + 26          # 凡例 1 行目のベースライン
    H = first + (rows - 1) * row_h + 5
    e = html.escape
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="{e(alt_text(data))}">',
           f'<style>text{{font-family:{FONT}}}</style>',
           f'<text x="0" y="17" font-size="16" font-weight="600" fill="{t["fg"]}">Languages</text>',
           # 自動更新が止まったときに気づけるよう、集計した期間を右上に出す
           f'<text x="{W}" y="17" font-size="12" text-anchor="end" fill="{t["sub"]}">{period_text(data)}</text>',
           f'<text x="0" y="{sub_y}" font-size="12" fill="{t["sub"]}">'
           f'Based on {data["commits"]:,} commits that changed code, including private repositories</text>',
           f'<clipPath id="bar"><rect x="0" y="{bar_y}" width="{W}" height="{bar_h}" rx="{bar_h / 2}"/></clipPath>',
           f'<g clip-path="url(#bar)"><rect x="0" y="{bar_y}" width="{W}" height="{bar_h}" fill="{t["track"]}"/>']
    x = 0.0
    usable = W - pad * (len(items) - 1)
    for i, (name, share) in enumerate(items):
        w = usable * share
        color = color_of(name, mode)
        out.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{max(w, 0):.2f}" height="{bar_h}" fill="{color}"/>')
        x += w + pad
    out.append('</g>')
    col_w = W / cols
    for i, (name, share) in enumerate(items):
        cx, cy = (i % cols) * col_w, first + (i // cols) * row_h
        color = color_of(name, mode)
        out.append(f'<circle cx="{cx + 4}" cy="{cy - 4}" r="4" fill="{color}"/>')
        out.append(f'<text x="{cx + 13}" y="{cy}" font-size="12" font-weight="600" fill="{t["fg"]}">{e(name)}'
                   f'<tspan font-weight="400" fill="{t["sub"]}" dx="5">{share * 100:.1f}%</tspan></text>')
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def period_text(data):
    first, last = (datetime.date.fromisoformat(data[k]) for k in ('since', 'until'))
    return f'{first:%b %Y} – {last:%b %Y}'


def alt_text(data):
    parts = ', '.join(f'{n} {s * 100:.1f}%' for n, s in fold(data["languages"], 11))
    return f'Languages by commit, {period_text(data)}: {parts}'


def update_readme(data):
    path = os.path.join(ROOT, 'README.md')
    block = ('<!-- languages:start -->\n<picture>\n'
             '  <source media="(prefers-color-scheme: dark)" srcset="assets/languages-dark.svg">\n'
             # 幅は指定しない。広い画面で引き伸ばさず本来の 840px で出し、狭い画面では GitHub が自動で縮める
             f'  <img src="assets/languages-light.svg" alt="{html.escape(alt_text(data))}">\n'
             '</picture>\n<!-- languages:end -->')
    text = open(path, encoding='utf-8').read() if os.path.exists(path) else block + '\n'
    text = re.sub(r'<!-- languages:start -->.*?<!-- languages:end -->', lambda _: block, text, flags=re.S)
    open(path, 'w', encoding='utf-8').write(text)


def main():
    global GH, GIT
    ap = argparse.ArgumentParser()
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--today', type=datetime.date.fromisoformat, default=datetime.date.today(),
                    help='この日に動かしたものとして集計する（確認用。例: 2027-01-01）')
    args = ap.parse_args()
    GH, GIT = tool('gh'), tool('git')
    cfg = json.load(open(CONFIG, encoding='utf-8'))
    data = collect(cfg, args.offline, args.today)
    if not data['commits']:
        sys.exit('コミットが 0 件でした。画像は変更しません')
    os.makedirs(os.path.join(ROOT, 'assets'), exist_ok=True)
    for mode in ('light', 'dark'):
        with open(os.path.join(ROOT, 'assets', f'languages-{mode}.svg'), 'w', encoding='utf-8') as f:
            f.write(svg(data, mode))
    update_readme(data)
    # リポジトリ別の内訳は確認用。非公開の名前が入るので Git に入れない
    os.makedirs(CACHE, exist_ok=True)
    with open(os.path.join(CACHE, 'last-run.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f'{data["commits"]} commits, {data["since"]}〜{data["until"]}')
    for n, s in fold(data["languages"], 11):
        print(f'  {n:12s} {s * 100:5.1f}%')


if __name__ == '__main__':
    main()

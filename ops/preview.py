#!/usr/bin/env python3
# Копия на сервере: /usr/local/bin/posle-preview (пользователь posle-build, таймер раз в минуту).
# Правки здесь на сервер сами НЕ попадают — копировать вручную. Установка: ops/PREVIEW.md.
"""Предпросмотр черновиков из редактора (только стандартная библиотека).

Для каждой открытой записи редактора (PR из ветки cms/...) собирает копию сайта
в /srv/posle-preview/pr-<номер>/ и ставит коммиту отметку «posle-preview» со ссылкой.
По этой отметке кнопка «Проверить предварительный просмотр» в редакторе находит страницу.

Из ветки черновика берутся только content/ и static/images/uploads/; шаблоны, стили
и настройки — всегда из main. Запись не может подменить код сайта даже в предпросмотре.

Секрет: GITHUB_TOKEN в /etc/posle-preview.env (fine-grained, только этот репозиторий,
права Commit statuses: Read and write, Pull requests: Read-only).
Проверка без отметок в GitHub: posle-preview --dry-run
"""
import json, os, shutil, subprocess, sys, urllib.error, urllib.request

REPO = os.environ.get("POSLE_REPO", "grechin-lab/posleai-site")
SRC = os.environ.get("POSLE_PREVIEW_SRC", "/opt/posle-preview-src")   # отдельный клон, не /opt/posle-site
WORK = os.environ.get("POSLE_PREVIEW_WORK", "/var/tmp/posle-preview")
OUT = os.environ.get("POSLE_PREVIEW_OUT", "/srv/posle-preview")
BASE = os.environ.get("POSLE_PREVIEW_URL", "https://preview.posle.ai").rstrip("/")
CONTEXT = "posle-preview"                      # то же имя в static/admin/config.yml → preview_context
PATHS = ["content", "static/images/uploads"]   # что берём из ветки черновика
TOKEN = os.environ.get("GITHUB_TOKEN", "")
DRY = "--dry-run" in sys.argv


def api(path, data=None):
    req = urllib.request.Request("https://api.github.com" + path, method="POST" if data else "GET")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "posle-preview")
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    body = json.dumps(data).encode() if data else None
    with urllib.request.urlopen(req, body, timeout=30) as r:
        return json.load(r)


def git(*args, binary=False):
    out = subprocess.run(["git", "-C", SRC, *args], check=True, capture_output=True).stdout
    return out if binary else out.decode()


def status(sha, state, text, url=None):
    data = {"state": state, "context": CONTEXT, "description": text}
    if url:
        data["target_url"] = url
    if DRY:
        print("  dry-run, отметка не отправлена:", json.dumps(data, ensure_ascii=False))
        return
    try:
        api(f"/repos/{REPO}/statuses/{sha}", data)
    except urllib.error.HTTPError as e:
        print(f"  не удалось поставить отметку ({e.code}): проверьте GITHUB_TOKEN", file=sys.stderr)


def build(number, sha):
    dest = os.path.join(OUT, f"pr-{number}")
    url = f"{BASE}/pr-{number}/"
    git("fetch", "-q", "origin", f"+refs/pull/{number}/head:refs/remotes/pr/{number}")

    tree = os.path.join(WORK, "tree")
    site = os.path.join(WORK, "site")
    for d in (tree, site):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(tree)
    archive = subprocess.Popen(["git", "-C", SRC, "archive", "origin/main"], stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", tree], stdin=archive.stdout, check=True)
    if archive.wait() != 0:
        raise RuntimeError("git archive не сработал")

    # main + то, что запись меняет в content/ и картинках (как будет после публикации).
    changed = git("diff", "--no-renames", "--name-status", "-z", f"origin/main...{sha}", "--", *PATHS).split("\0")
    uploads = []
    for state, path in zip(changed[0::2], changed[1::2]):
        target = os.path.join(tree, path)
        if state == "D":
            if os.path.lexists(target):
                os.remove(target)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(git("show", f"{sha}:{path}", binary=True))
        if path.startswith("static/images/uploads/"):
            uploads.append(path)

    # Черновики и материалы с датой в будущем показываем: иначе автору нечего смотреть.
    subprocess.run(["hugo", "--minify", "--quiet", "--buildDrafts", "--buildFuture",
                    "-s", tree, "-b", url, "-d", site], check=True, capture_output=True)

    # Картинки, на которые текст ссылается от корня (/images/uploads/...): кладём и в общий корень.
    for path in uploads:
        shared = os.path.join(OUT, path[len("static/"):])
        os.makedirs(os.path.dirname(shared), exist_ok=True)
        shutil.copyfile(os.path.join(tree, path), shared)

    old = dest + ".old"
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(dest):
        os.rename(dest, old)
    os.rename(site, dest)
    shutil.rmtree(old, ignore_errors=True)
    return url


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    with open(os.path.join(OUT, "robots.txt"), "w") as f:
        f.write("User-agent: *\nDisallow: /\n")
    if not os.path.isdir(os.path.join(SRC, ".git")):
        subprocess.run(["git", "clone", "-q", f"https://github.com/{REPO}", SRC], check=True)
    git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    main_sha = git("rev-parse", "origin/main").strip()

    pulls = api(f"/repos/{REPO}/pulls?state=open&per_page=100")
    live = set()
    for pr in pulls:
        head = pr["head"]
        if not head.get("repo") or head["repo"]["full_name"] != REPO or not head["ref"].startswith("cms/"):
            continue
        number, sha = pr["number"], head["sha"]
        live.add(f"pr-{number}")
        stamp = sha + " " + main_sha   # пересобираем и когда обновился main
        mark = os.path.join(OUT, f"pr-{number}", ".stamp")
        if os.path.exists(mark) and open(mark).read() == stamp:
            continue
        print(f"PR #{number} {head['ref']} {sha[:7]}")
        try:
            url = build(number, sha)
            with open(mark, "w") as f:
                f.write(stamp)
            status(sha, "success", "Предпросмотр собран", url)
            print("  готово:", url)
        except subprocess.CalledProcessError as e:
            err = (e.stderr or b"").decode(errors="replace").strip().splitlines()
            print("  ошибка сборки:", "\n  ".join(err[-8:]), file=sys.stderr)
            status(sha, "failure", "Предпросмотр не собрался")
        except Exception as e:  # одна запись не должна ломать остальные
            print("  ошибка:", e, file=sys.stderr)
            status(sha, "failure", "Предпросмотр не собрался")

    # Опубликованные и удалённые записи: убираем их копии.
    for name in os.listdir(OUT):
        if name.startswith("pr-") and name.split(".")[0] not in live:
            shutil.rmtree(os.path.join(OUT, name), ignore_errors=True)


if __name__ == "__main__":
    main()

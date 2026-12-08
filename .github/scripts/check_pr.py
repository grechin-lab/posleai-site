#!/usr/bin/env python3
"""Проверка PR с материалами posle.ai.

Использование: check_pr.py <корень_сайта> <файл_со_списком_изменений> <автор_PR> <владелец>
Список изменений — вывод `git diff --name-status base...head`.
Ошибки печатаются как ::error, предупреждения — ::warning (GitHub покажет их в PR).
Код выхода 1, если есть ошибки.
"""
import re
import sys
from pathlib import Path

import yaml

ROOT, CHANGES, AUTHOR, OWNER = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
ALLOWED = ("content/", "static/images/uploads/")  # что можно менять не владельцу
RUBRICS = {"Пост", "Подход", "Разбор"}
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".avif"}
errors = 0


def err(path, msg):
    global errors
    errors += 1
    print(f"::error file={path}::{msg}")


def warn(path, msg):
    print(f"::warning file={path}::{msg}")


changed = []
for line in CHANGES.read_text().splitlines():
    parts = line.split("\t")
    status, path = parts[0], parts[-1]
    changed.append((status[0], path))

if AUTHOR != OWNER:
    for status, path in changed:
        if not path.startswith(ALLOWED):
            err(path, "этот файл может менять только владелец сайта. Материалам можно трогать только content/ и static/images/uploads/")

for status, path in changed:
    p = ROOT / path
    if status == "D":
        continue
    if path.startswith("static/images/uploads/"):
        if p.suffix.lower() not in IMG_EXT:
            err(path, f"в uploads допускаются только картинки ({', '.join(sorted(IMG_EXT))})")
        elif p.stat().st_size > 1_500_000:
            warn(path, f"картинка {p.stat().st_size // 1024} КБ — лучше сжать до 1 МБ")
        if not SLUG.match(p.stem.lower()) or p.stem != p.stem.lower():
            warn(path, "имя картинки лучше латиницей в нижнем регистре через дефисы")
        continue
    if not (path.startswith("content/articles/") and path.endswith(".md")) or p.name == "_index.md":
        continue

    if status == "A" and not SLUG.match(p.stem):
        err(path, "имя файла: латиница в нижнем регистре, цифры и дефисы (например, podderzhka-v-100-raz-deshevle.md)")
    text = p.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        err(path, "нет шапки (front matter) между строками ---")
        continue
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        err(path, f"ошибка в шапке YAML: {e}".replace("\n", " "))
        continue
    body = m.group(2)

    if fm.get("slug") and not SLUG.match(str(fm["slug"])):
        err(path, "поле slug: латиница в нижнем регистре, цифры и дефисы")
    for key in ("title", "description", "date", "rubric"):
        if not fm.get(key):
            (warn if fm.get("draft") else err)(path, f"нет обязательного поля {key}")
    if fm.get("rubric") and fm["rubric"] not in RUBRICS:
        err(path, f"rubric должен быть одним из: {', '.join(sorted(RUBRICS))}")
    desc = str(fm.get("description") or "")
    if len(desc) > 200:
        err(path, f"description {len(desc)} знаков — нужно до 160")
    elif len(desc) > 160:
        warn(path, f"description {len(desc)} знаков — лучше до 160")
    title = str(fm.get("title") or "")
    seo = str(fm.get("seo_title") or "")
    if len(title) > 60 and not seo:
        warn(path, "title длиннее 60 знаков — добавьте seo_title до 60 знаков")
    if len(seo) > 60:
        warn(path, f"seo_title {len(seo)} знаков — нужно до 60")
    if fm.get("pinned") and status == "A" and AUTHOR != OWNER:
        err(path, "pinned: true ставит только владелец сайта")
    if fm.get("draft"):
        warn(path, "draft: true — материал не появится на сайте")
    if fm.get("photo") and not fm.get("photo_alt"):
        warn(path, "есть photo, но нет photo_alt (описание для незрячих)")
    if re.search(r"^# ", body, re.M):
        warn(path, "в тексте есть заголовок первого уровня (#) — используйте ##, заголовок задаётся полем title")

    # Все локальные картинки должны существовать в static/
    refs = [fm.get("photo"), fm.get("image")]
    refs += re.findall(r'src="(/[^"]+)"', body)
    refs += re.findall(r"!\[[^\]]*\]\((/[^)\s]+)", body)
    for ref in filter(None, refs):
        ref = str(ref)
        if ref.startswith("/") and not ref.startswith("//") and not (ROOT / "static" / ref.lstrip("/")).exists():
            err(path, f"картинка {ref} не найдена в static/ — загрузите её в static/images/uploads/")

if errors:
    print(f"Ошибок: {errors}")
    sys.exit(1)
print("Проверка пройдена")

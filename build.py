"""Build the GitHub Pages artifact in _site/ with python build.py."""

import hashlib
import re
import shutil
from pathlib import Path
from urllib.parse import unquote, urljoin

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markdown_it import MarkdownIt


ROOT = Path(__file__).resolve().parent
VIDEO = ROOT / "video"
METAPHOR_TITLE = "Объяснение, которое перевернёт ваше понимание аутизма"
ARTICLES = ROOT / "articles"
TRANSLATIONS = ROOT / "translations"
PODCAST_SCRIPT_NOTE = (
    "В записи я местами отступаю от сценария, поэтому текст и речь совпадают "
    "не на 100%, но все идеи сохраняются."
)
SITE = ROOT / "_site"
PUBLIC_URL = "https://yupic.github.io/science-demos/"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".ico", ".avif"}
HTML_ASSET = re.compile(
    r"""(\s(?:src|href|poster|content)\s*=\s*(["']))([^"']+)(\2)""", re.I
)
CSS_ASSET = re.compile(r"""(url\(\s*(["']?))([^"')\s]+)(\2\s*\))""", re.I)
templates = Environment(
    loader=FileSystemLoader([ROOT / "_templates", ROOT]),
    autoescape=True,
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)
templates.globals.update(
    lang="ru",
    site_name="Аутизм: научный взгляд",
    public_url=PUBLIC_URL,
    metaphor_title=METAPHOR_TITLE,
    podcast_script_note=PODCAST_SCRIPT_NOTE,
    assets="",
    series_title="Почему с психикой всё так сложно?",
    series_subtitle="Простые вопросы и сложные ответы на понятных каждому примерах",
)


def shift_headings(state):
    """Reserve h1 for the page title supplied by the template."""
    for token in state.tokens:
        if token.type in ("heading_open", "heading_close"):
            token.tag = f"h{min(int(token.tag[1:]) + 1, 6)}"


def paragraph_spacing(state):
    """Keep extra blank lines between top-level paragraphs and blockquotes."""
    lines = state.src.split("\n")
    previous_end = None
    for token in state.tokens:
        if token.level != 0 or token.nesting == -1:
            continue
        if token.type not in ("paragraph_open", "blockquote_open") or not token.map:
            previous_end = None
            continue
        start, end = token.map
        if previous_end is not None:
            gap = start - previous_end
            if gap > 1 and all(not line.strip() for line in lines[previous_end:start]):
                token.attrSet("style", f"margin-top: {gap}em")
        previous_end = end


markdown = MarkdownIt().enable("table")
markdown.core.ruler.after("block", "shift_headings", shift_headings)
markdown.core.ruler.after("block", "paragraph_spacing", paragraph_spacing)


def chapter_count(count):
    word = "глав"
    if not 11 <= count % 100 <= 14:
        if count % 10 == 1:
            word = "глава"
        elif count % 10 in (2, 3, 4):
            word = "главы"
    return f"{count} {word}"


def read_markdown(path):
    start, metadata, body = path.read_text(encoding="utf-8").split("---\n", 2)
    if start:
        raise ValueError(f"Expected YAML front matter in {path}")
    fields = yaml.safe_load(metadata)
    fields["url"] = path.relative_to(ROOT).with_suffix(".html").as_posix()
    return fields, body


def read_author_text(path):
    fields, body = read_markdown(path)
    fields.setdefault("author", "Юрий Пищальников")
    if fields.get("license", "CC-BY-NC-4.0") != "CC-BY-NC-4.0":
        raise ValueError(f"Unsupported license for the text template: {path}")
    fields.setdefault("license_url", "https://creativecommons.org/licenses/by-nc/4.0/deed.ru")
    fields["license_label"] = "CC BY-NC 4.0"
    return fields, body


def load_text(path):
    fields, body = read_author_text(path)
    if "chapter" not in fields:
        fields["date"] = str(fields["date"])
        fields.setdefault("date_label", fields["date"])
    # MarkdownIt treats <details> as raw HTML. Parse inline markup in its summary.
    body = re.sub(
        r"^<summary>(.+?)</summary>$",
        lambda match: f"<summary>{markdown.renderInline(match[1])}</summary>",
        body,
        flags=re.MULTILINE,
    )
    return {**fields, "body": markdown.render(body)}


def load_translations():
    translations = []
    for path in sorted(TRANSLATIONS.glob("*.md")):
        fields, body = read_markdown(path)
        if fields.get("fragment"):
            continue
        for key in ("title", "author", "original_url", "original_date", "license", "license_url"):
            if not fields.get(key):
                raise ValueError(f"Missing {key} in {path}")
        fields["original_date"] = str(fields["original_date"])
        translations.append({**fields, "body": render_with_toc(body)})
    return sorted(translations, key=lambda item: item["original_date"], reverse=True)


def render_with_toc(source, *, lang="ru"):
    tokens = markdown.parse(source)
    toc = []
    first_heading = len(tokens)
    for i, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        if not toc:
            first_heading = i
        depth = int(token.tag[1:]) - 2
        title = tokens[i + 1].content
        # Match the published Jekyll IDs, including two spaces around a removed dash.
        anchor = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        token.attrSet("id", anchor)
        toc.append("    " * depth + f"- [{title}](#{anchor})")
    intro = markdown.renderer.render(tokens[:first_heading], markdown.options, {})
    if not toc:
        return intro
    toc_id, label = ("contents", "Contents") if lang == "en" else ("оглавление", "Оглавление")
    return (
        (f'<div class="text-intro">{intro}</div>\n' if intro else "")
        + f'<details class="script-toc" id="{toc_id}"><summary>{label}</summary>'
        + markdown.render("\n".join(toc))
        + "</details>\n"
        + markdown.renderer.render(tokens[first_heading:], markdown.options, {})
    )


def output(path):
    dest = SITE / path.relative_to(ROOT)
    if dest.exists():
        raise ValueError(f"Duplicate output: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest


def build_demos(demo_dir, episode=None):
    assets = "../" * len(demo_dir.relative_to(ROOT).parts)
    manifest = demo_dir / "_demos.yml"
    demos = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    wrapper = templates.get_template("demonstration.html")
    preview = templates.get_template("preview.html")
    favicon = templates.get_template("favicon.html").render(assets=assets)
    seen = set()
    for demo in demos:
        page = demo["page"]
        if not re.fullmatch(r"[a-z0-9-]+\.html", page) or page in seen or page == "index.html":
            raise ValueError(f"Invalid demonstration page in {manifest}: {page}")
        seen.add(page)
        source = demo_dir / demo["source"]
        target = demo_dir / page
        if source.parent != demo_dir or not source.is_file():
            raise ValueError(f"Missing demonstration: {source}")
        image = None
        if episode:
            frame = demo_dir.parent / "images" / source.with_suffix(".png").name
            image = (frame if frame.is_file() else demo_dir.parent / "cover.jpg").relative_to(ROOT).as_posix()
        metadata = dict(
            preview_title=demo["title"],
            description=demo.get("description") or f"Интерактивная демонстрация к видео «{episode}».",
            preview_image=image,
        )
        tags = preview.render(page_path=source.relative_to(ROOT).as_posix(), **metadata)
        standalone = source.read_text(encoding="utf-8")
        standalone = standalone.replace("</title>", "</title>\n  " + tags, 1)
        standalone = standalone.replace("</head>", favicon + "\n</head>", 1)
        output(source).write_text(standalone, encoding="utf-8")
        html = wrapper.render(
            assets=assets, episode=episode, demo=demo,
            page_path=target.relative_to(ROOT).as_posix(), **metadata
        )
        output(target).write_text(html, encoding="utf-8")
    return demos


def build_section(folder, demos=(), **metadata):
    assets = "../" * len(folder.relative_to(ROOT).parts)
    template = (folder / "_page.jinja").relative_to(ROOT).as_posix()
    target = folder / "index.html"
    html = templates.get_template(template).render(
        assets=assets, demos=demos, page_path=target.relative_to(ROOT).as_posix(), **metadata
    )
    output(target).write_text(html, encoding="utf-8")


def build_redirects():
    targets = {
        "04-metaphor/index.html": "../video/04/index.html",
        "04-metaphor/script.html": "../video/04/script.html",
        "giraffe_neck_evolution.html": "demos/05_giraffe_neck_evolution.html",
    }
    for path in (VIDEO / "04/demos").glob("demo-*.html"):
        targets[f"04-metaphor/{path.name}"] = f"../video/04/demos/{path.name}"
    for path in (SITE / "demos").glob("*.html"):
        targets[f"unreleased/{path.name}"] = f"../demos/{path.name}"
    template = templates.get_template("redirect.html")
    for name, target in targets.items():
        dest = output(ROOT / name)
        if not (dest.parent / target).is_file():
            raise ValueError(f"Missing redirect target: {target}")
        # Link preview crawlers may never execute the JavaScript redirect.
        head = (dest.parent / target).read_text(encoding="utf-8").split("</head>", 1)[0]
        tags = re.findall(r'<meta property="og:[^>]+>', head)
        if not tags:
            raise ValueError(f"Missing preview for redirect target: {target}")
        html = template.render(
            target=target, assets="../" * len(Path(name).parent.parts), preview="\n  ".join(tags)
        )
        dest.write_text(html, encoding="utf-8")


def version_assets():
    """Version references in the published files, keeping source URLs intact."""
    versions = {}

    def remember(path):
        key = path.relative_to(SITE).as_posix()
        versions[key] = hashlib.sha256(path.read_bytes()).hexdigest()[:12]

    def rewrite(path, pattern, separator):
        base = PUBLIC_URL + path.relative_to(SITE).as_posix()

        def replace(match):
            prefix, _, url, suffix = match.groups()
            target, marker, fragment = url.partition("#")
            filename, _, query = target.partition("?")
            if not filename:
                return match[0]
            absolute = urljoin(base, filename)
            if not absolute.startswith(PUBLIC_URL):
                return match[0]
            key = unquote(absolute.removeprefix(PUBLIC_URL))
            if key not in versions:
                return match[0]
            params = [p for p in query.split(separator) if p and not p.startswith("v=")]
            params.append(f"v={versions[key]}")
            return f"{prefix}{filename}?{separator.join(params)}{marker}{fragment}{suffix}"

        original = path.read_text(encoding="utf-8")
        updated = pattern.sub(replace, original)
        if updated != original:
            path.write_text(updated, encoding="utf-8")

    # A changed background image must also change the stylesheet's version.
    for path in SITE.rglob("*"):
        if path.suffix.lower() in IMAGE_TYPES | {".js"}:
            remember(path)
    for path in SITE.rglob("*.css"):
        rewrite(path, CSS_ASSET, "&")
        remember(path)
    for path in SITE.rglob("*.html"):
        rewrite(path, HTML_ASSET, "&amp;")


def build():
    if SITE.resolve() != SITE:
        raise ValueError("Expected a local _site directory")
    if SITE.exists():
        shutil.rmtree(SITE)
    for pattern in (
        "style.css", "license.js", "icons/*", "covers/*.webp", "covers/*.jpg", "video/*/cover.jpg",
        "video/*/images/*", "video/*/demos/runtime/*.css", "video/*/demos/runtime/*.js",
        "demos/*.css", "demos/*.js",
    ):
        for path in ROOT.glob(pattern):
            if path.is_file():
                shutil.copyfile(path, output(path))

    for folder in (ARTICLES, TRANSLATIONS):
        for image in (folder / "images").glob("*"):
            if image.suffix.lower() in IMAGE_TYPES:
                shutil.copyfile(image, output(image))

    texts = [load_text(path) for path in ARTICLES.glob("*.md")]
    texts = [text for text in texts if not text.get("fragment")]
    translations = load_translations()
    chapters = sorted(
        (text for text in texts if "chapter" in text), key=lambda text: text["chapter"]
    )
    articles = sorted(
        (text for text in texts if "chapter" not in text),
        key=lambda text: (text["date"], text.get("day_order", 0)),
        reverse=True,
    )
    if [text["chapter"] for text in chapters] != list(range(1, len(chapters) + 1)):
        raise ValueError("Chapter numbers must start at 1 and be consecutive")

    scripts = {
        "01": ("Аутизм — не то, что вы думаете", None),
        "02": (
            "Реакция на подкаст с учёными",
            PODCAST_SCRIPT_NOTE + " Цитаты из подкаста выделены цветом.",
        ),
        "03": (
            "Детская шизофрения",
            "Цитата Михаила Никитина из подкаста выделена цветом. В шортсе она звучит в сокращении.",
        ),
        "04": (METAPHOR_TITLE, None),
    }
    script_template = templates.get_template("episode-script.html")
    previews = {}
    for number, (title, notice) in scripts.items():
        folder = VIDEO / number
        summary = templates.get_template(f"video/{number}/_summary.jinja").render()
        previews[number] = dict(
            description=templates.filters["striptags"](summary),
            preview_image=f"video/{number}/cover.jpg",
        )
        text, source = read_author_text(folder / "script.md")
        text["title"] = title
        body = render_with_toc(source) if number == "04" else markdown.render(source)
        html = script_template.render(
            text=text, notice=notice, body=body, assets="../../", short=number == "03",
            page_path=text["url"], **previews[number]
        )
        output(folder / "script.html").write_text(html, encoding="utf-8")

    # Direct link only. Keep the English script out of episode listings.
    text, source = read_author_text(VIDEO / "04/script.en.md")
    html = script_template.render(
        text=text, lang="en", site_name="Autism: A Scientific Perspective",
        episode_label="Episode 4", noindex=True, short=False, assets="../../", page_path=text["url"],
        description=text["description"], preview_image=previews["04"]["preview_image"],
        notice=(
            "This is an English translation of the video script. The video, interactive demos "
            "and most labels in the illustrations are in Russian."
        ),
        body=render_with_toc(source, lang="en"),
    )
    output(ROOT / text["url"]).write_text(html, encoding="utf-8")

    build_section(VIDEO)
    demo_dir = ROOT / "demos"
    build_section(demo_dir, build_demos(demo_dir))
    for path in VIDEO.glob("*/_page.jinja"):
        folder = path.parent
        demos = []
        if (folder / "demos" / "_demos.yml").exists():
            demos = build_demos(folder / "demos", scripts[folder.name][0])
        build_section(folder, demos, **previews.get(folder.name, {}))

    for name in ("index.html", "articles.html", "series.html", "translations.html"):
        target = ARTICLES / "index.html" if name == "articles.html" else ROOT / name
        html = templates.get_template(name).render(
            page_path=target.relative_to(ROOT).as_posix(),
            assets="../" if target.parent == ARTICLES else "",
            articles=articles, translations=translations, chapters=chapters,
            chapter_count=chapter_count(len(chapters))
        )
        output(target).write_text(html, encoding="utf-8")
    template = templates.get_template("text.html")
    for text in texts:
        html = template.render(text=text, chapters=chapters, assets="../", page_path=text["url"])
        output(ROOT / text["url"]).write_text(html, encoding="utf-8")
    template = templates.get_template("translation.html")
    for text in translations:
        html = template.render(text=text, assets="../", page_path=text["url"])
        output(ROOT / text["url"]).write_text(html, encoding="utf-8")
    build_redirects()
    version_assets()


if __name__ == "__main__":
    build()

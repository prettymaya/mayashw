from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CATALOG_PATH = DATA_DIR / "catalog.json"
MEDIA_DIR = ROOT / "media"


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    base: str
    seeds: tuple[str, ...]
    allow: tuple[str, ...]
    priority: int


SOURCES = [
    Source(
        key="randall",
        name="Randall's ESL Lab",
        base="https://www.esl-lab.com/",
        seeds=("https://www.esl-lab.com/",),
        allow=("/easy/", "/intermediate/", "/difficult/", "-script/"),
        priority=1,
    ),
    Source(
        key="talkenglish",
        name="TalkEnglish",
        base="https://www.talkenglish.com/",
        seeds=(
            "https://www.talkenglish.com/lessonindex.aspx",
        ),
        allow=("/lessonindex.aspx", "/lessondetails.aspx", "/lessonpractice.aspx", "/listening/lessonlisten.aspx", "/video/lessondetails.aspx", "/grammar/"),
        priority=2,
    ),
    Source(
        key="eslfast",
        name="ESL Fast",
        base="https://www.eslfast.com/",
        seeds=("https://www.eslfast.com/", "https://www.eslfast.com/sitemap.html"),
        allow=("/robot/", "/easydialogs/", "/kidsenglish", "/supereasy/", "/easyread/", "/begin", "/gradedread", "/eslread/", "/people/", "/essays/"),
        priority=3,
    ),
    Source(
        key="dailyesl",
        name="DailyESL",
        base="https://www.dailyesl.com/",
        seeds=("https://www.dailyesl.com/", "https://www.dailyesl.com/page-sitemap.xml"),
        allow=("/community/", "/at-home/", "/education/", "/hobbies/", "/holidays/", "/relationships/", "/vacations/"),
        priority=4,
    ),
    Source(
        key="listenaminute",
        name="Listen A Minute",
        base="https://www.listenaminute.com/",
        seeds=("https://www.listenaminute.com/",),
        allow= tuple(f"/{letter}/" for letter in "abcdefghijklmnopqrstuvwxyz"),
        priority=5,
    ),
    Source(
        key="listeninenglish",
        name="Listen in English",
        base="https://www.listeninenglish.com/",
        seeds=("https://www.listeninenglish.com/",),
        allow=(".php",),
        priority=6,
    ),
]


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.media: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key.lower(): value or "" for key, value in attrs}
        if tag == "title":
            self.in_title = True
        if tag == "a" and attrs_dict.get("href"):
            self.links.append(attrs_dict["href"])
        if tag in {"audio", "video", "source", "iframe"} and attrs_dict.get("src"):
            self.media.append(attrs_dict["src"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)


def clean_space(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(value or "")).strip()


def strip_to_lines(raw_html: str) -> list[str]:
    text = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", raw_html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</?(p|div|section|article|li|h[1-6]|tr|td|blockquote|ol|ul|center)\b[^>]*>", "\n", text)
    text = re.sub(r"(?i)</?(strong|b)\b[^>]*>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = []
    for line in html.unescape(text).splitlines():
        line = clean_space(line)
        if line:
            lines.append(line)
    return lines


def strip_fragment(fragment: str) -> str:
    return "\n".join(strip_to_lines(fragment))


def request_html(url: str) -> str:
    response = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0 ShadowingLocal/1.0"})
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response.text


def normalize_url(base: str, href: str) -> str:
    href = re.sub(r"\s+", "", href or "")
    url = urljoin(base, href)
    parsed = urlparse(url)
    return parsed._replace(fragment="").geturl()


def same_site(source: Source, url: str) -> bool:
    return urlparse(url).netloc.endswith(urlparse(source.base).netloc)


def allowed(source: Source, url: str) -> bool:
    path = urlparse(url).path
    if url in source.seeds:
        return True
    if source.key == "randall":
        return candidate_page(source, url)
    return any(token in path for token in source.allow)


def candidate_page(source: Source, url: str) -> bool:
    path = urlparse(url).path
    if source.key == "randall":
        if path.rstrip("/").endswith("-script"):
            return any(level in path for level in ("/easy/", "/intermediate/", "/difficult/"))
        return any(
            token in path
            for token in (
                "video-transcript",
                "/english-culture-videos/",
                "/interviews/",
                "/vocabulary-lessons/",
                "/idioms/",
            )
        ) and path not in {"/english-culture-videos/", "/interviews/", "/vocabulary-lessons/", "/idioms/"}
    if source.key == "talkenglish":
        return "/listening/lessonlisten.aspx" in url
    if source.key == "eslfast":
        return path.endswith(".htm") and path not in {"/"}
    if source.key == "dailyesl":
        return path.rstrip("/").endswith("-video-lesson")
    if source.key == "listenaminute":
        return re.fullmatch(r"/[a-z]/[^/]+\.html", path or "") is not None
    if source.key == "listeninenglish":
        return path.endswith(".php") and path not in {"/index.php"}
    return True


def parse_page(raw_html: str) -> tuple[str, list[str], list[str]]:
    parser = LinkParser()
    parser.feed(raw_html)
    title = clean_space(" ".join(parser.title_parts))
    return title, parser.links, parser.media


def extract_media_urls(base_url: str, raw_html: str, html_media: list[str]) -> list[str]:
    urls = [normalize_url(base_url, media_url) for media_url in html_media]
    for match in re.finditer(r"""(?is)(?:src|href)=["']([^"']+\.(?:mp3|mp4|m4a|webm)(?:\?[^"']*)?)["']""", raw_html):
        urls.append(normalize_url(base_url, match.group(1)))
    for match in re.finditer(r"""(?is)(?:src|href)=["']([^"']*(?:youtube\.com/embed/|youtu\.be/|vimeo\.com/video/)[^"']*)["']""", raw_html):
        urls.append(normalize_url(base_url, match.group(1)))
    seen = set()
    out = []
    for url in urls:
        low = url.lower()
        if any(token in low for token in ("sonix.ai", "youtube.com/esllab", "youtube.com/c/esllab", "riddle.com/")):
            continue
        key = re.sub(r"\?_=\d+$", "", url)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
    return out


def local_media_path(source_key: str, url: str) -> Path:
    parsed = urlparse(url)
    suffix = Path(parsed.path).suffix or ".bin"
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(parsed.path).stem).strip("-") or hashlib.sha1(url.encode()).hexdigest()[:12]
    return MEDIA_DIR / source_key / f"{stem}{suffix}"


def download_media(source_key: str, urls: list[str], enabled: bool) -> list[str]:
    if not enabled:
        return urls
    out = []
    for url in urls:
        if not re.search(r"\.(mp3|m4a)(\?|$)", url, re.I):
            out.append(url)
            continue
        target = local_media_path(source_key, url)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.stat().st_size == 0:
            try:
                response = requests.get(
                    url,
                    timeout=45,
                    headers={
                        "User-Agent": "Mozilla/5.0 ShadowingLocal/1.0",
                        "Referer": "https://www.esl-lab.com/",
                    },
                )
                response.raise_for_status()
                target.write_bytes(response.content)
            except Exception as exc:
                print(f"Media indirilemedi {url}: {exc}", flush=True)
                out.append(url)
                continue
        out.append(target.relative_to(ROOT).as_posix())
    return out


def section_after(lines: list[str], markers: tuple[str, ...], stops: tuple[str, ...]) -> list[str]:
    start = -1
    lower_markers = tuple(marker.lower() for marker in markers)
    lower_stops = tuple(stop.lower() for stop in stops)
    for index, line in enumerate(lines):
        low = line.lower().strip(":")
        if any(marker in low for marker in lower_markers):
            start = index + 1
            break
    if start == -1:
        return []
    out = []
    for line in lines[start:]:
        low = line.lower().strip(":")
        if out and any(stop in low for stop in lower_stops):
            break
        out.append(line)
    return clean_transcript_lines(out)


def clean_transcript_lines(lines: list[str]) -> list[str]:
    junk = (
        "automatically transcribed by sonix",
        "sonix is the world",
        "automatically convert your",
        "try sonix",
        "this transcript may contain errors",
        "speech-to-text",
        "copyright",
        "privacy policy",
        "cookie",
        "subscribe",
        "your browser does not support this audio player",
        "listen to the recording and read along with the conversation",
    )
    cleaned = []
    for line in lines:
        line = clean_space(line)
        if len(line) < 2:
            continue
        low = line.lower()
        if any(token in low for token in junk):
            continue
        cleaned.append(line)
    return cleaned


def extract_talkenglish(raw_html: str) -> list[str]:
    match = re.search(r"(?is)<div\s+id=['\"]?div3['\"]?[^>]*>(.*?)</div>", raw_html)
    if not match:
        return []
    return clean_transcript_lines(strip_fragment(match.group(1)).splitlines())


def extract_eslfast(raw_html: str, lines: list[str]) -> list[str]:
    candidates = [line for line in lines if re.match(r"^[A-Z][A-Za-z ]{0,18}:\s+", line) or re.match(r"^[AB]:\s+", line)]
    if len(candidates) >= 4:
        return clean_transcript_lines(candidates)
    start_tokens = ("Conversation:", "Reading:", "English Conversation")
    start = next((i for i, line in enumerate(lines) if any(token.lower() in line.lower() for token in start_tokens)), -1)
    if start >= 0:
        return clean_transcript_lines(lines[start + 1 : start + 80])
    return []


def extract_listenaminute(lines: list[str]) -> list[str]:
    start = next((index for index, line in enumerate(lines) if line.strip().upper() == "READ"), -1)
    transcript = []
    if start >= 0:
        for line in lines[start + 1 :]:
            if line.strip().upper() in {"MY E-BOOK", "LISTENING GAP FILL", "CORRECT THE SPELLING", "UNJUMBLE"}:
                break
            transcript.append(line)
        transcript = clean_transcript_lines(transcript)
    if transcript:
        return transcript
    title_index = next((i for i, line in enumerate(lines) if line.lower().startswith("english listening lesson on")), -1)
    if title_index >= 0:
        return clean_transcript_lines(lines[title_index + 1 : title_index + 25])
    return []


def extract_transcript(source: Source, url: str, raw_html: str) -> list[str]:
    lines = strip_to_lines(raw_html)
    if source.key == "talkenglish":
        return extract_talkenglish(raw_html)
    if source.key == "eslfast":
        return extract_eslfast(raw_html, lines)
    if source.key == "listenaminute":
        return extract_listenaminute(lines)
    if source.key in {"randall", "dailyesl"}:
        if source.key == "randall" and candidate_page(source, url):
            path = urlparse(url).path
            start = next((index for index, line in enumerate(lines) if ".mp3" in line.lower()), -1)
            if start == -1 and path.rstrip("/").endswith("-script"):
                start = next((index for index, line in enumerate(lines) if line.strip() == "Listening Exercise"), -1)
            if start == -1:
                start = next(
                    (
                        index
                        for index, line in enumerate(lines)
                        if line.strip().lower() in {"video script", "transcript"}
                        or line.strip().lower().endswith("video transcript")
                    ),
                    -1,
                )
            transcript = []
            if start >= 0:
                for line in lines[start + 1 :]:
                    low = line.lower()
                    if any(
                        token in low
                        for token in (
                            "disclosure:",
                            "back to listening activity",
                            "back to easy quizzes",
                            "back to culture videos",
                            "see video quiz",
                            "try more free listening",
                            "conversation questions",
                            "online investigations",
                            "follow randall:",
                        )
                    ):
                        break
                    if line.startswith("http") or line.startswith("[wp_quiz"):
                        continue
                    transcript.append(line)
                transcript = clean_transcript_lines(transcript)
            if transcript:
                return transcript
        sonix = re.search(r"(?is)<div class=\"sonix--embed-text\".*?</div>\s*</div>", raw_html)
        if sonix:
            transcript = section_after(
                strip_to_lines(sonix.group(0)),
                ("This transcript may contain errors",),
                ("Discussion", "Post-Listening", "Vocabulary"),
            )
            if transcript:
                return transcript
        transcript = section_after(
            lines,
            ("Transcript", "This transcript may contain errors"),
            ("Discussion", "Post-Listening", "Vocabulary", "Online Investigation", "More Listening", "Related"),
        )
        if transcript:
            return transcript
    if source.key == "listeninenglish":
        scriptbox = re.search(r"(?is)<div class=\"scriptbox\">(.*?)</div>", raw_html)
        if scriptbox:
            return clean_transcript_lines(strip_fragment(scriptbox.group(1)).splitlines())
        transcript = section_after(
            lines,
            ("Script", "Transcript"),
            ("Vocabulary", "Comprehension", "Discussion", "More Lessons", "More Activities"),
        )
        if transcript:
            return transcript
    return section_after(lines, ("Transcript", "Script", "Conversation Dialog"), ("Discussion", "Quiz", "Vocabulary", "Answers"))


def item_id(source_key: str, url: str) -> str:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    return f"{source_key}-{digest}"


def title_from_url(url: str) -> str:
    path = urlparse(url).path.strip("/")
    stem = Path(path).stem or path.split("/")[-1]
    stem = re.sub(r"-(script|video-transcript)$", "", stem)
    return clean_space(stem.replace("-", " ").replace("_", " ")).title() or urlparse(url).netloc


def randall_public_url(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    if path.endswith("-script"):
        return url.rstrip("/").removesuffix("-script") + "/"
    return url


def randall_category(url: str) -> tuple[str, str]:
    path = urlparse(url).path
    mappings = (
        ("/basic-english/", "basic-english", "Basic English Lessons"),
        ("/easy/", "easy", "Easy"),
        ("/intermediate/", "intermediate", "Intermediate"),
        ("/difficult/", "difficult", "Difficult"),
        ("/academic-english/", "academic-listening", "Academic Listening"),
        ("/interviews/", "interviews", "Interviews"),
        ("/grammar/", "grammar-lessons", "Grammar Lessons"),
        ("/stories/", "life-stories", "Life Stories"),
        ("/games", "language-games", "Language Games"),
        ("/idioms/", "english-idioms", "English Idioms"),
        ("/english-culture-videos/", "english-culture-videos", "English Culture Videos"),
        ("/vocabulary-lessons/", "vocabulary-lessons", "Vocabulary Lessons"),
        ("/esl-vocabulary-quizzes", "esl-vocabulary-quizzes", "ESL Vocabulary Quizzes"),
        ("/broadcasts/", "live-broadcasts", "Live Broadcasts"),
        ("video-transcript", "english-culture-videos", "English Culture Videos"),
    )
    for token, key, name in mappings:
        if token in path:
            return key, name
    return "other", "Other"


def slugify(value: str) -> str:
    value = html.unescape(value or "").lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "other"


def talkenglish_index_sections(raw_html: str) -> list[tuple[str, str]]:
    headings = list(re.finditer(r"(?is)<h2[^>]*>(.*?)</h2>", raw_html))
    sections = []
    for index, match in enumerate(headings):
        name = clean_space(re.sub(r"<[^>]+>", " ", match.group(1)))
        if not name:
            continue
        start = match.end()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(raw_html)
        sections.append((name, raw_html[start:end]))
    return sections


def talkenglish_lesson_link(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    if path in {"/lessondetails.aspx", "/lessonpractice.aspx", "/listening/lessonlisten.aspx", "/video/lessondetails.aspx"}:
        return "alid=" in parsed.query.lower()
    if path.startswith("/grammar/") and path.endswith(".aspx"):
        return path != "/grammar/grammar.aspx"
    return False


def talkenglish_urls() -> list[dict]:
    page_url = "https://www.talkenglish.com/lessonindex.aspx"
    rows = []
    try:
        raw_html = request_html(page_url)
    except Exception:
        return rows
    article_urls = {
        "https://www.talkenglish.com/extralessons/speakingrules.aspx",
        "https://www.talkenglish.com/grammar/grammar-speaking.aspx",
        "https://www.talkenglish.com/extralessons/intonation.aspx",
        "https://www.talkenglish.com/how-to-use/collocations.aspx",
        "https://www.talkenglish.com/studymethod.aspx",
    }
    for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", raw_html):
        href, label = match.groups()
        url = normalize_url(page_url, html.unescape(href))
        if url not in article_urls:
            continue
        rows.append(
            {
                "url": url,
                "category_key": "talkenglish-english-speaking-articles",
                "category_name": "English Speaking Articles",
                "title": clean_space(re.sub(r"<[^>]+>", " ", label)) or title_from_url(url),
            }
        )
    for category_name, section_html in talkenglish_index_sections(raw_html):
        category_key = f"talkenglish-{slugify(category_name)}"
        for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", section_html):
            href, label = match.groups()
            url = normalize_url(page_url, html.unescape(href))
            if not talkenglish_lesson_link(url):
                continue
            title = clean_space(re.sub(r"<[^>]+>", " ", label)) or category_name
            rows.append(
                {
                    "url": url,
                    "category_key": category_key,
                    "category_name": category_name,
                    "title": title,
                }
            )
    seen = set()
    out = []
    for row in rows:
        if row["url"] in seen:
            continue
        seen.add(row["url"])
        out.append(row)
    return out


ESLFAST_CATEGORY_SEEDS = (
    ("Easy Conversations", "https://www.eslfast.com/easydialogs/"),
    ("Start Reading for Children I", "https://www.eslfast.com/kidsenglish/"),
    ("Start Reading for Children II", "https://www.eslfast.com/kidsenglish2/"),
    ("Start Reading for Children III", "https://www.eslfast.com/kidsenglish3/"),
    ("Super Easy Reading", "https://www.eslfast.com/supereasy/"),
    ("Easy Reading", "https://www.eslfast.com/easyread/"),
    ("English Level 1", "https://www.eslfast.com/begin1/"),
    ("English Level 2", "https://www.eslfast.com/begin2/"),
    ("English Level 3", "https://www.eslfast.com/begin3/"),
    ("English Level 4", "https://www.eslfast.com/begin4/"),
    ("English Level 5", "https://www.eslfast.com/begin5/"),
    ("English Level 6", "https://www.eslfast.com/begin6/"),
    ("Graded Reading 1", "https://www.eslfast.com/gradedread1/"),
    ("Graded Reading 2", "https://www.eslfast.com/gradedread2/"),
    ("Graded Reading 3", "https://www.eslfast.com/gradedread3/"),
    ("English Conversations", "https://www.eslfast.com/robot/"),
    ("Graded Reading 4", "https://www.eslfast.com/gradedread4/"),
    ("Graded Reading 5", "https://www.eslfast.com/gradedread5/"),
    ("365 Essays for English Learners", "https://www.eslfast.com/eslread/"),
    ("100 American People", "https://www.eslfast.com/people/"),
    ("100 Essays: America Is Great", "https://www.eslfast.com/essays/"),
)


def eslfast_lesson_link(url: str) -> bool:
    path = urlparse(url).path.lower()
    patterns = (
        r"^/easydialogs/ec/.+\.htm$",
        r"^/robot/topics/.+\.htm$",
        r"^/kidsenglish/ke/.+\.htm$",
        r"^/kidsenglish2/ke2/.+\.htm$",
        r"^/kidsenglish3/ke3/.+\.htm$",
        r"^/supereasy/se/.+\.htm$",
        r"^/easyread/es/.+\.htm$",
        r"^/begin[1-6]/b[1-6]/.+\.htm$",
        r"^/gradedread[1-5]/gr[1-5]?/.+\.htm$",
        r"^/eslread/ss/.+\.htm$",
        r"^/people/p/.+\.htm$",
        r"^/essays/e/.+\.htm$",
    )
    return any(re.fullmatch(pattern, path) for pattern in patterns)


def eslfast_index_link(url: str) -> bool:
    path = urlparse(url).path.lower()
    if path in {"/", "/sitemap.html"}:
        return True
    seed_paths = {urlparse(seed_url).path.lower() for _, seed_url in ESLFAST_CATEGORY_SEEDS}
    if path in seed_paths:
        return True
    if re.fullmatch(r"/(kidsenglish|kidsenglish2|kidsenglish3|supereasy|easyread|begin[1-6]|gradedread[1-5]|eslread|people|essays)/index\d*\.htm", path):
        return True
    return re.fullmatch(r"/(easydialogs|robot)/[^/]+\.htm", path) is not None


def eslfast_category(url: str) -> tuple[str, str]:
    path = urlparse(url).path.lower()
    mappings = (
        (r"^/easydialogs/ec/", "easy-conversations", "Easy Conversations"),
        (r"^/robot/topics/", "english-conversations", "English Conversations"),
        (r"^/kidsenglish/ke/", "start-reading-children-1", "Start Reading for Children I"),
        (r"^/kidsenglish2/ke2/", "start-reading-children-2", "Start Reading for Children II"),
        (r"^/kidsenglish3/ke3/", "start-reading-children-3", "Start Reading for Children III"),
        (r"^/supereasy/se/", "super-easy-reading", "Super Easy Reading"),
        (r"^/easyread/es/", "easy-reading", "Easy Reading"),
        (r"^/begin1/b1/", "english-level-1", "English Level 1"),
        (r"^/begin2/b2/", "english-level-2", "English Level 2"),
        (r"^/begin3/b3/", "english-level-3", "English Level 3"),
        (r"^/begin4/b4/", "english-level-4", "English Level 4"),
        (r"^/begin5/b5/", "english-level-5", "English Level 5"),
        (r"^/begin6/b6/", "english-level-6", "English Level 6"),
        (r"^/gradedread1/gr/", "graded-reading-1", "Graded Reading 1"),
        (r"^/gradedread2/gr2/", "graded-reading-2", "Graded Reading 2"),
        (r"^/gradedread3/gr3/", "graded-reading-3", "Graded Reading 3"),
        (r"^/gradedread4/gr4/", "graded-reading-4", "Graded Reading 4"),
        (r"^/gradedread5/gr5/", "graded-reading-5", "Graded Reading 5"),
        (r"^/eslread/ss/", "365-essays", "365 Essays for English Learners"),
        (r"^/people/p/", "100-american-people", "100 American People"),
        (r"^/essays/e/", "100-essays-america", "100 Essays: America Is Great"),
    )
    for pattern, key, name in mappings:
        if re.search(pattern, path):
            return key, name
    return "other", "Other"


def eslfast_title(label: str, url: str) -> str:
    label = html.unescape(label or "")
    label = re.sub(r"(?is)<[^>]+>", " ", label)
    label = clean_space(label)
    label = re.sub(r"^(?:Conversations|Reading|Story):\s*", "", label, flags=re.I)
    for _ in range(3):
        label = re.sub(r"^\d+\s*[.)-]?\s*", "", label)
    return label or title_from_url(url)


def eslfast_urls(max_pages: int) -> list[dict]:
    queue = ["https://www.eslfast.com/sitemap.html", *(seed_url for _, seed_url in ESLFAST_CATEGORY_SEEDS)]
    seen_pages: set[str] = set()
    rows: dict[str, dict] = {}
    while queue and len(seen_pages) < max_pages:
        page_url = queue.pop(0)
        if page_url in seen_pages:
            continue
        seen_pages.add(page_url)
        try:
            raw_html = request_html(page_url)
        except Exception:
            continue
        _, links, _ = parse_page(raw_html)
        for href in links:
            url = normalize_url(page_url, href)
            if urlparse(url).netloc != "www.eslfast.com":
                continue
            if eslfast_lesson_link(url):
                category_key, category_name = eslfast_category(url)
                if url not in rows:
                    rows[url] = {
                        "url": url,
                        "category_key": category_key,
                        "category_name": category_name,
                        "title": title_from_url(url),
                    }
            elif eslfast_index_link(url) and url not in seen_pages and url not in queue:
                queue.append(url)
        for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", raw_html):
            href, label = match.groups()
            url = normalize_url(page_url, html.unescape(href))
            if urlparse(url).netloc != "www.eslfast.com" or not eslfast_lesson_link(url):
                continue
            category_key, category_name = eslfast_category(url)
            rows[url] = {
                "url": url,
                "category_key": category_key,
                "category_name": category_name,
                "title": eslfast_title(label, url),
            }
    return list(rows.values())


DAILYESL_CATEGORY_SEEDS = (
    ("In the Community", "https://www.dailyesl.com/community/"),
    ("Around the House", "https://www.dailyesl.com/at-home/"),
    ("Education and Work", "https://www.dailyesl.com/education/"),
    ("Hobbies", "https://www.dailyesl.com/hobbies/"),
    ("Holidays", "https://www.dailyesl.com/holidays/"),
    ("Relationships and Family", "https://www.dailyesl.com/relationships/"),
    ("Vacations", "https://www.dailyesl.com/vacations/"),
)


def dailyesl_public_url(url: str) -> str:
    parsed = urlparse(url)
    return parsed._replace(scheme="https", netloc="www.dailyesl.com").geturl()


def dailyesl_category(url: str) -> tuple[str, str]:
    path = urlparse(url).path.lower()
    mappings = (
        ("/community/", "dailyesl-in-the-community", "In the Community"),
        ("/at-home/", "dailyesl-around-the-house", "Around the House"),
        ("/education/", "dailyesl-education-and-work", "Education and Work"),
        ("/hobbies/", "dailyesl-hobbies", "Hobbies"),
        ("/holidays/", "dailyesl-holidays", "Holidays"),
        ("/relationships/", "dailyesl-relationships-and-family", "Relationships and Family"),
        ("/vacations/", "dailyesl-vacations", "Vacations"),
    )
    for token, key, name in mappings:
        if token in path:
            return key, name
    return "dailyesl-other", "DailyESL Other"


def dailyesl_lesson_link(url: str) -> bool:
    path = urlparse(url).path.lower()
    excluded = {
        "/",
        "/about-this-site/",
        "/grammar-test-page/",
        "/community/",
        "/at-home/",
        "/education/",
        "/hobbies/",
        "/holidays/",
        "/relationships/",
        "/vacations/",
    }
    if path in excluded:
        return False
    if not path.endswith("/"):
        return False
    return any(token in path for token in ("/community/", "/at-home/", "/education/", "/hobbies/", "/holidays/", "/relationships/", "/vacations/"))


def dailyesl_title_from_li(li_html: str, url: str) -> str:
    before_link = re.split(r"(?is)<a\s+", li_html, maxsplit=1)[0]
    before_link = re.sub(r"(?is)<[^>]+>", " ", before_link)
    before_link = clean_space(before_link)
    before_link = re.sub(r"\s*[-–|]\s*$", "", before_link)
    return before_link or title_from_url(url)


def dailyesl_urls() -> list[dict]:
    rows: dict[str, dict] = {}
    for category_name, page_url in DAILYESL_CATEGORY_SEEDS:
        category_key = f"dailyesl-{slugify(category_name)}"
        try:
            raw_html = request_html(page_url)
        except Exception:
            continue
        for li_match in re.finditer(r"(?is)<li\b[^>]*>(.*?)</li>", raw_html):
            li_html = li_match.group(1)
            title = ""
            for link_match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", li_html):
                href, label = link_match.groups()
                url = dailyesl_public_url(normalize_url(page_url, html.unescape(href)))
                if not dailyesl_lesson_link(url):
                    continue
                link_label = clean_space(re.sub(r"<[^>]+>", " ", label))
                base_title = title or dailyesl_title_from_li(li_html, url)
                if "video" in link_label.lower() and "video" not in base_title.lower():
                    item_title = f"{base_title} Video Lesson"
                else:
                    item_title = base_title
                rows[url] = {
                    "url": url,
                    "category_key": category_key,
                    "category_name": category_name,
                    "title": item_title,
                }
        for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", raw_html):
            href, label = match.groups()
            url = dailyesl_public_url(normalize_url(page_url, html.unescape(href)))
            if url in rows or not dailyesl_lesson_link(url):
                continue
            rows[url] = {
                "url": url,
                "category_key": category_key,
                "category_name": category_name,
                "title": title_from_url(url),
            }
    try:
        sitemap_xml = request_html("https://www.dailyesl.com/page-sitemap.xml")
    except Exception:
        sitemap_xml = ""
    for url in re.findall(r"<loc>(https://www\.dailyesl\.com/[^<]+)</loc>", sitemap_xml):
        url = dailyesl_public_url(url)
        if url in rows or not dailyesl_lesson_link(url):
            continue
        category_key, category_name = dailyesl_category(url)
        rows[url] = {
            "url": url,
            "category_key": category_key,
            "category_name": category_name,
            "title": title_from_url(url),
        }
    return list(rows.values())


def listenaminute_urls() -> list[dict]:
    page_url = "https://www.listenaminute.com/"
    try:
        raw_html = request_html(page_url)
    except Exception:
        return []
    rows: dict[str, dict] = {}
    for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", raw_html):
        href, label = match.groups()
        url = normalize_url(page_url, html.unescape(href))
        path = urlparse(url).path.lower()
        if not re.fullmatch(r"/[a-z]/[^/]+\.html", path):
            continue
        letter = path.strip("/").split("/", 1)[0].upper()
        title = clean_space(re.sub(r"<[^>]+>", " ", label)) or title_from_url(url)
        rows[url] = {
            "url": url,
            "category_key": f"listenaminute-{letter.lower()}",
            "category_name": f"Listen A Minute {letter}",
            "title": title,
        }
    return list(rows.values())


def listeninenglish_category(label: str) -> tuple[str, str]:
    label = clean_space(re.sub(r"<[^>]+>", " ", html.unescape(label or "")))
    label = re.split(r"[\u3130-\uD7AF\u0400-\u04FF]", label, maxsplit=1)[0]
    label = re.split(r"\s+(?:\d+\+|Levels?\s+\d|Level\s+\d)", label, maxsplit=1, flags=re.I)[0]
    label = re.sub(r"\s*\([^)]*$", "", label)
    label = clean_space(label).strip("[] ")
    if not label or label.lower() in {"listen in english", "isten in english"}:
        label = "Activity List"
    return f"listeninenglish-{slugify(label)}", label


def listeninenglish_title(label: str, url: str) -> str:
    label = html.unescape(label or "")
    label = re.sub(r"(?is)<[^>]+>", " ", label)
    label = clean_space(label)
    label = re.sub(r"\s*\[PDF\]\s*$", "", label, flags=re.I)
    label = re.sub(r"^UPDATED\s+[A-Z]{3}\s+\d{4}\s+", "", label, flags=re.I)
    label = re.split(r"\s+Level\s+\d\b", label, maxsplit=1, flags=re.I)[0]
    label = re.split(r"\s+\|\s*Time\b", label, maxsplit=1, flags=re.I)[0]
    label = re.sub(r"\s+\d{1,2}\.\d{1,2}\.\d{4}.*$", "", label)
    label = re.sub(r"\s+[A-Za-z0-9&.'’:+ -]{2,60}\s+\d{1,2}\.\d{1,2}\.\d{4}$", "", label)
    label = re.sub(r"\s*-->\s*.*$", "", label)
    label = re.sub(r"^#?\d+\.?\s*", "", label)
    label = clean_space(label)
    if re.fullmatch(r"#?\d+\.?", label):
        stem = title_from_url(url)
        stem = re.sub(r"^(?:Ve|Av|Nv|Nl|Tf|Rd|Hi|Him|Aef|Tn)\s*\d+[A-Za-z]?\s*", "", stem)
        return stem or label
    return label or title_from_url(url)


def listeninenglish_level(label: str) -> str:
    label = clean_space(re.sub(r"<[^>]+>", " ", html.unescape(label or "")))
    match = re.search(r"\bLevel\s*([1-6])\b|\bL([1-6])\b|\(L([1-6])\)", label, re.I)
    if match:
        return match.group(1) or match.group(2) or match.group(3)
    range_match = re.search(r"\bLevels?\s*([1-6])\s*[-–]\s*([1-6])\b", label, re.I)
    if range_match:
        return f"{range_match.group(1)}-{range_match.group(2)}"
    return ""


def listeninenglish_title_score(title: str) -> int:
    if re.fullmatch(r"#?\d+\.?", title or ""):
        return 0
    return min(len(title or ""), 80)


def listeninenglish_urls() -> list[dict]:
    page_url = "https://www.listeninenglish.com/"
    try:
        raw_html = request_html(page_url)
    except Exception:
        return []
    rows: dict[str, dict] = {}
    category_key, category_name = "listeninenglish-activity-list", "Activity List"
    for match in re.finditer(r"""(?is)<a\s+[^>]*href=["']([^"']*)["'][^>]*>(.*?)</a>""", raw_html):
        href, label = match.groups()
        url = normalize_url(page_url, html.unescape(href))
        parsed = urlparse(url)
        if parsed.netloc != "www.listeninenglish.com":
            continue
        path = parsed.path.lower()
        if path in {"/", "/index.php"}:
            key, name = listeninenglish_category(label)
            if name:
                category_key, category_name = key, name
            continue
        if not path.endswith(".php") or path in {"/index.php", "/iprivacy.php", "/iterms.php"}:
            continue
        title = listeninenglish_title(label, url)
        level = listeninenglish_level(label) or listeninenglish_level(category_name)
        item_category_key = category_key
        item_category_name = category_name
        if level:
            item_category_key = f"listeninenglish-level-{level}"
            item_category_name = f"Listen in English Level {level}"
        previous = rows.get(url)
        if previous and listeninenglish_title_score(previous["title"]) > listeninenglish_title_score(title):
            title = previous["title"]
        if previous and previous["category_name"].startswith("Listen in English Level ") and not level:
            item_category_key = previous["category_key"]
            item_category_name = previous["category_name"]
        elif previous and previous["category_name"] != "Activity List" and item_category_name == "Activity List":
            item_category_key = previous["category_key"]
            item_category_name = previous["category_name"]
        rows[url] = {
            "url": url,
            "category_key": item_category_key,
            "category_name": item_category_name,
            "title": title,
        }
    return list(rows.values())


def randall_candidate_urls(limit: int, max_pages: int) -> list[str]:
    urls: list[str] = []
    for sitemap_url in ("https://www.esl-lab.com/page-sitemap.xml", "https://www.esl-lab.com/page-sitemap2.xml"):
        try:
            raw_xml = request_html(sitemap_url)
        except Exception:
            continue
        for url in re.findall(r"<loc>(https://www\.esl-lab\.com/[^<]+)</loc>", raw_xml):
            path = urlparse(url).path
            if not (
                (path.rstrip("/").endswith("-script") and any(level in path for level in ("/easy/", "/intermediate/", "/difficult/", "/academic-english/")))
                or "/basic-english/" in path
                or "video-transcript" in path
                or "/english-culture-videos/" in path
                or "/interviews/" in path
                or "/vocabulary-lessons/" in path
                or "/idioms/" in path
                or "/grammar/" in path
                or "/stories/" in path
                or "/broadcasts/" in path
                or "/games" in path
                or "/esl-vocabulary-quizzes" in path
            ):
                continue
            if path in {
                "/basic-english/",
                "/easy/",
                "/intermediate/",
                "/difficult/",
                "/academic-english/",
                "/english-culture-videos/",
                "/interviews/",
                "/vocabulary-lessons/",
                "/idioms/",
                "/grammar/",
                "/stories/",
            }:
                continue
            urls.append(url)
    seen = []
    for url in urls:
        if url not in seen:
            seen.append(url)
    def sort_key(url: str) -> tuple[int, str]:
        path = urlparse(url).path
        if path.rstrip("/").endswith("-script"):
            return (0, url)
        if "/basic-english/" in path:
            return (1, url)
        if "/academic-english/" in path:
            return (2, url)
        if "/interviews/" in path:
            return (3, url)
        if "/english-culture-videos/" in path or "video-transcript" in path:
            return (4, url)
        if "/stories/" in path:
            return (5, url)
        if "/grammar/" in path:
            return (6, url)
        if "/vocabulary-lessons/" in path:
            return (7, url)
        if "/idioms/" in path:
            return (8, url)
        if "/broadcasts/" in path:
            return (9, url)
        if "/games" in path:
            return (10, url)
        return (5, url)
    seen.sort(key=sort_key)
    return seen[: min(max(limit * 3, limit), max_pages)]


def crawl_source(source: Source, limit: int, delay: float, max_pages: int, download_media_enabled: bool) -> list[dict]:
    queue = randall_candidate_urls(limit, max_pages) if source.key == "randall" else list(source.seeds)
    seen: set[str] = set()
    items: list[dict] = []
    while queue and len(items) < limit and len(seen) < max_pages:
        url = queue.pop(0)
        if url in seen or not same_site(source, url) or not allowed(source, url):
            continue
        seen.add(url)
        try:
            raw_html = request_html(url)
        except Exception as exc:
            print(f"{source.name}: atlandı {url} ({exc})")
            continue
        title, links, media = parse_page(raw_html)
        media_html = raw_html
        media_url = url
        if source.key == "randall" and not candidate_page(source, url):
            generated = url.rstrip("/") + "-script/"
            if generated not in seen:
                queue.insert(0, generated)
        transcript_lines = extract_transcript(source, url, raw_html) if candidate_page(source, url) else []
        if len(transcript_lines) >= 4 and sum(len(line) for line in transcript_lines) >= 120:
            items.append(
                {
                    "id": item_id(source.key, url),
                    "source_key": source.key,
                    "source_name": source.name,
                    "source_priority": source.priority,
                    "title": title or title_from_url(url),
                    "url": url,
                    "media_urls": download_media(source.key, extract_media_urls(media_url, media_html, media)[:8], download_media_enabled),
                    "line_count": len(transcript_lines),
                    "transcript": "\n".join(transcript_lines),
                    "lines": transcript_lines,
                }
            )
            print(f"{source.name}: {len(items)}/{limit} eklendi - {title or title_from_url(url)}")
        for href in links:
            next_url = normalize_url(url, href)
            if next_url not in seen and same_site(source, next_url) and allowed(source, next_url):
                queue.append(next_url)
        if delay:
            time.sleep(delay)
    return items


def link_only_source(source: Source, limit: int, max_pages: int) -> list[dict]:
    if source.key == "randall":
        urls = randall_candidate_urls(limit, max_pages)
        rows = [
            {
                "url": randall_public_url(url),
                "category": randall_category(url),
                "title": title_from_url(randall_public_url(url)),
            }
            for url in urls[:limit]
        ]
    elif source.key == "talkenglish":
        rows = [
            {
                "url": row["url"],
                "category": (row["category_key"], row["category_name"]),
                "title": row["title"],
            }
            for row in talkenglish_urls()[:limit]
        ]
    elif source.key == "eslfast":
        rows = [
            {
                "url": row["url"],
                "category": (row["category_key"], row["category_name"]),
                "title": row["title"],
            }
            for row in eslfast_urls(max_pages)[:limit]
        ]
    elif source.key == "dailyesl":
        rows = [
            {
                "url": row["url"],
                "category": (row["category_key"], row["category_name"]),
                "title": row["title"],
            }
            for row in dailyesl_urls()[:limit]
        ]
    elif source.key == "listenaminute":
        rows = [
            {
                "url": row["url"],
                "category": (row["category_key"], row["category_name"]),
                "title": row["title"],
            }
            for row in listenaminute_urls()[:limit]
        ]
    elif source.key == "listeninenglish":
        rows = [
            {
                "url": row["url"],
                "category": (row["category_key"], row["category_name"]),
                "title": row["title"],
            }
            for row in listeninenglish_urls()[:limit]
        ]
    else:
        rows = [
            {
                "url": url,
                "category": (source.key, source.name),
                "title": title_from_url(url),
            }
            for url in list(source.seeds)[:limit]
        ]
    items = []
    for row in rows:
        public_url = row["url"]
        category_key, category_name = row["category"]
        items.append(
            {
                "id": item_id(source.key, public_url),
                "source_key": source.key,
                "source_name": source.name,
                "source_priority": source.priority,
                "category_key": category_key,
                "category_name": category_name,
                "title": row["title"],
                "url": public_url,
                "media_urls": [],
                "line_count": 0,
                "transcript": "",
                "lines": [],
            }
        )
    return items


def write_catalog(items: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    source_rows = []
    for source in SOURCES:
        count = sum(1 for item in items if item["source_key"] == source.key)
        source_rows.append(
            {
                "key": source.key,
                "name": source.name,
                "base": source.base,
                "count": count,
                "priority": source.priority,
            }
        )
    CATALOG_PATH.write_text(
        json.dumps(
            {
                "generated_at": datetime.now().replace(microsecond=0).isoformat(),
                "sources": source_rows,
                "items": items,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="6 ESL kaynagindan transcript odakli katalog olustur.")
    parser.add_argument("--source", choices=[source.key for source in SOURCES], action="append")
    parser.add_argument("--limit-per-source", type=int, default=10)
    parser.add_argument("--max-pages-per-source", type=int, default=300)
    parser.add_argument("--delay", type=float, default=0.2)
    parser.add_argument("--download-media", action="store_true", help="MP3/M4A sesleri media/ altına indirip lokal oynat.")
    parser.add_argument("--link-only", action="store_true", help="Sayfaları indirmeden sadece kaynak link katalogu üret.")
    args = parser.parse_args()

    selected = [source for source in SOURCES if not args.source or source.key in args.source]
    all_items: list[dict] = []
    for source in selected:
        if args.link_only:
            all_items.extend(link_only_source(source, args.limit_per_source, args.max_pages_per_source))
        else:
            all_items.extend(crawl_source(source, args.limit_per_source, args.delay, args.max_pages_per_source, args.download_media))
    all_items.sort(key=lambda item: (item["source_priority"], item["title"].lower()))
    write_catalog(all_items)
    print(f"Tamam: {len(all_items)} link yazıldı -> {CATALOG_PATH}")


if __name__ == "__main__":
    main()

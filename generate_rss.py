#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, time
from email.utils import format_datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo


ATOM_NS = "http://www.w3.org/2005/Atom"
CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
DEFAULT_SITE_URL = "https://tunguz.github.io/DailyNewsBriefing/"
DEFAULT_SOURCE = Path("daily_briefing.txt")
DEFAULT_RSS_OUTPUT = Path("daily_briefing.rss")
DEFAULT_FEED_OUTPUT = Path("feed.xml")
DEFAULT_HTML_OUTPUT = Path("index.html")


@dataclass(frozen=True)
class Story:
    index: int
    title: str
    body: str
    slug: str


@dataclass(frozen=True)
class Briefing:
    title: str
    date_label: str
    published_at: datetime
    intro: str
    closing: str
    stories: list[Story]


def normalize_block(block: str) -> str:
    return re.sub(r"\s+", " ", block).strip()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:80].strip("-") or "story"


def parse_briefing(source: Path) -> Briefing:
    text = source.read_text(encoding="utf-8").replace("\r\n", "\n")
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text.strip()) if block.strip()]
    if len(blocks) < 4:
        raise ValueError(f"{source} does not contain enough sections to build a feed")

    match = re.fullmatch(r"Daily briefing for (.+)", normalize_block(blocks[0]), flags=re.IGNORECASE)
    if not match:
        raise ValueError(f"{source} must start with a line like 'Daily briefing for June 7, 2026'")

    date_label = match.group(1)
    published_date = datetime.strptime(date_label, "%B %d, %Y").date()
    published_at = datetime.combine(
        published_date,
        time(hour=7),
        tzinfo=ZoneInfo("America/New_York"),
    )

    closing_index = next(
        (index for index, block in enumerate(blocks) if normalize_block(block).startswith("That's your briefing")),
        len(blocks),
    )
    intro = normalize_block(blocks[1])
    closing = normalize_block(blocks[closing_index]) if closing_index < len(blocks) else ""
    story_blocks = blocks[2:closing_index]

    if len(story_blocks) % 2 != 0:
        raise ValueError(
            f"{source} should contain story title/body pairs between the intro and closing"
        )

    used_slugs: dict[str, int] = {}
    stories: list[Story] = []
    for offset in range(0, len(story_blocks), 2):
        title = normalize_block(story_blocks[offset])
        body = normalize_block(story_blocks[offset + 1])
        base_slug = slugify(title)
        used_slugs[base_slug] = used_slugs.get(base_slug, 0) + 1
        slug = base_slug if used_slugs[base_slug] == 1 else f"{base_slug}-{used_slugs[base_slug]}"
        stories.append(Story(index=(offset // 2) + 1, title=title, body=body, slug=f"story-{(offset // 2) + 1}-{slug}"))

    return Briefing(
        title=f"Daily briefing for {date_label}",
        date_label=date_label,
        published_at=published_at,
        intro=intro,
        closing=closing,
        stories=stories,
    )


def render_rss(briefing: Briefing, site_url: str, feed_url: str) -> str:
    ET.register_namespace("atom", ATOM_NS)
    ET.register_namespace("content", CONTENT_NS)

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    channel_fields = {
        "title": "Daily News Briefing",
        "link": site_url,
        "description": f"{briefing.title}. {briefing.intro}",
        "language": "en-us",
        "lastBuildDate": format_datetime(briefing.published_at),
        "pubDate": format_datetime(briefing.published_at),
        "generator": "DailyNewsBriefing generate_rss.py",
    }
    for name, value in channel_fields.items():
        ET.SubElement(channel, name).text = value

    ET.SubElement(
        channel,
        f"{{{ATOM_NS}}}link",
        {"href": feed_url, "rel": "self", "type": "application/rss+xml"},
    )

    for story in briefing.stories:
        item_url = f"{site_url}#{story.slug}"
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = story.title
        ET.SubElement(item, "link").text = item_url
        ET.SubElement(item, "description").text = story.body
        ET.SubElement(item, "pubDate").text = format_datetime(briefing.published_at)
        ET.SubElement(item, "guid", {"isPermaLink": "true"}).text = item_url
        ET.SubElement(item, f"{{{CONTENT_NS}}}encoded").text = f"<p>{html.escape(story.body, quote=False)}</p>"

    tree = ET.ElementTree(rss)
    ET.indent(tree, space="  ")
    buffer = BytesIO()
    tree.write(buffer, encoding="utf-8", xml_declaration=True, short_empty_elements=True)
    return buffer.getvalue().decode("utf-8")


def render_index(briefing: Briefing, site_url: str, feed_name: str) -> str:
    story_markup = "\n".join(
        f"""    <article id="{html.escape(story.slug)}">
      <h2>{html.escape(story.title)}</h2>
      <p>{html.escape(story.body)}</p>
    </article>"""
        for story in briefing.stories
    )
    closing = f"<p>{html.escape(briefing.closing)}</p>" if briefing.closing else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(briefing.title)}</title>
  <link rel="canonical" href="{html.escape(site_url)}">
  <link rel="alternate" type="application/rss+xml" title="Daily News Briefing RSS" href="{html.escape(feed_name)}">
  <style>
    :root {{
      color-scheme: light dark;
      --page: #f7f7f4;
      --text: #202124;
      --muted: #5f6368;
      --line: #d8d9d2;
      --accent: #0b57d0;
      --panel: #ffffff;
    }}

    @media (prefers-color-scheme: dark) {{
      :root {{
        --page: #17181a;
        --text: #f0f1f2;
        --muted: #b8bcc2;
        --line: #373a40;
        --accent: #8ab4f8;
        --panel: #202124;
      }}
    }}

    * {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      background: var(--page);
      color: var(--text);
      font-family: Charter, Georgia, "Times New Roman", serif;
      line-height: 1.65;
    }}

    main {{
      width: min(760px, calc(100% - 32px));
      margin: 0 auto;
      padding: 48px 0 64px;
    }}

    header {{
      border-bottom: 1px solid var(--line);
      margin-bottom: 32px;
      padding-bottom: 24px;
    }}

    h1,
    h2 {{
      line-height: 1.2;
      letter-spacing: 0;
    }}

    h1 {{
      font-size: 3rem;
      margin: 0 0 12px;
    }}

    h2 {{
      font-size: 1.65rem;
      margin: 0 0 12px;
    }}

    p {{
      font-size: 1.08rem;
      margin: 0 0 20px;
    }}

    .dek {{
      color: var(--muted);
      font-size: 1.15rem;
      margin-bottom: 20px;
    }}

    .feed-link {{
      color: var(--accent);
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-weight: 700;
      text-decoration-thickness: 0.08em;
      text-underline-offset: 0.18em;
    }}

    article {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      margin: 0 0 20px;
      padding: 24px;
    }}

    footer {{
      border-top: 1px solid var(--line);
      color: var(--muted);
      margin-top: 32px;
      padding-top: 24px;
    }}

    @media (max-width: 640px) {{
      main {{
        width: min(100% - 24px, 760px);
        padding-top: 28px;
      }}

      h1 {{
        font-size: 2.2rem;
      }}

      h2 {{
        font-size: 1.35rem;
      }}

      article {{
        padding: 18px;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>Daily News Briefing</h1>
      <p class="dek">{html.escape(briefing.title)}. {html.escape(briefing.intro)}</p>
      <a class="feed-link" href="{html.escape(feed_name)}">Subscribe via RSS</a>
    </header>
{story_markup}
    <footer>
      {closing}
    </footer>
  </main>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate RSS and HTML from daily_briefing.txt")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--site-url", default=DEFAULT_SITE_URL)
    parser.add_argument("--rss-output", type=Path, default=DEFAULT_RSS_OUTPUT)
    parser.add_argument("--feed-output", type=Path, default=DEFAULT_FEED_OUTPUT)
    parser.add_argument("--html-output", type=Path, default=DEFAULT_HTML_OUTPUT)
    args = parser.parse_args()

    site_url = args.site_url.rstrip("/") + "/"
    briefing = parse_briefing(args.source)

    outputs = [
        (args.rss_output, f"{site_url}{args.rss_output.name}"),
        (args.feed_output, f"{site_url}{args.feed_output.name}"),
    ]
    for output_path, feed_url in outputs:
        output_path.write_text(render_rss(briefing, site_url, feed_url), encoding="utf-8")

    args.html_output.write_text(
        render_index(briefing, site_url, args.rss_output.name),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()

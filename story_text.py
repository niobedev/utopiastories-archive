"""Turns a story's HTML into Markdown that renders exactly like the original.

The source pages have stray and invented tags, and use characters Markdown
gives a meaning to, so everything is escaped and written out explicitly.
"""

import re

from bs4 import BeautifulSoup, Comment, NavigableString

TAGS = "a|b|blockquote|br|center|div|em|font|h[1-6]|hr|i|iframe|img|li|ol|p|script|span|strong|sub|sup|table|tbody|td|th|tr|u|ul"
VOID = ["br", "hr", "img"]
BLOCKS = {"blockquote", "center", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ol", "p", "table", "td", "tr", "ul"}
STYLES = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u"}
BREAK, PARAGRAPH = object(), object()


def decode(raw):
    raw = raw.replace(b"\0", b"")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # Bytes that don't exist in cp1252 are leftovers of broken quotes; drop them
        return raw.decode("cp1252", errors="ignore")


def modern_layout(text):
    """Pages saved before the site became a plain archive also have forms and
    reader comments around the story; drops those."""
    end = re.search(r'<a name="comments">|<table[^>]*>\s*<form action="/code/process_comment', text)
    if not end:
        return text
    head = text.index("</table>", text.index("Post Date")) + len("</table>")
    start = text.index('<p align="justify">', head)
    signup = re.compile(r'<center>\s*(?:<strong>)?\s*<a href="/code/show_signup.*', re.S)
    story = signup.sub("", text[start:end.start()])
    story = re.sub(r"<div[^>]*>(?:(?!</?div).)*link opens in new window.*?</div>", "", story, flags=re.S)
    return f'{text[:head]}<div style="margin: 10px 15px 10px 15px;">{story}</div>'


def story_element(text):
    """The element holding the story, without the header, menus and ads."""
    text = modern_layout(text)
    text = re.sub(r"<stron(?:g\?|>)", "<strong>", text)
    text = re.sub(r"<i<(\w+)</i\b", r"<i>\1</i", text)
    # Authors write <giggle> or <thud!>; only real tags are markup
    text = clean_story_html(text)
    soup = BeautifulSoup(text, "html.parser")
    story = soup.find_all("div", style=re.compile(r"margin:\s*10px 15px 10px 15px;"))[-1]
    for tag in story.find_all(["script", "iframe"]):
        tag.decompose()
    # Text sometimes ends up inside tags that can't have any
    for tag in reversed(story.find_all(VOID)):
        for child in reversed(list(tag.contents)):
            tag.insert_after(child.extract())
    for table in story.find_all("table"):
        if not table.decomposed and ("Story Codes" in table.get_text() or "footmenu" in table.get("class", [])):
            table.decompose()
    return story


def clean_story_html(text):
    start = text.find("Post Date")
    end = text.find("start HTML footer code", start)
    end = len(text) if end < 0 else end
    body = re.sub(rf"<(?!/?(?:{TAGS})(?:[\s/>])|!--)", "&lt;", text[start:end], flags=re.I)
    return text[:start] + balance_styles(body) + text[end:]


def balance_styles(html):
    """Rewrites bold and italic tags so each one is closed where it was meant to be.

    Common slips: "<em>word<em>", and an <em> that is never closed.
    """
    parts = re.split(r"(<!--.*?-->|</?[a-zA-Z][^>]*>)", html, flags=re.S)
    kinds = []
    for part in parts:
        tag = re.match(r"<(/?)(\w+)", part)
        name = tag[2].lower() if tag else ""
        kinds.append((name, STYLES.get(name) if name in ("b", "strong", "i", "em") else None, bool(tag and tag[1])))

    def closes_later(at, style):
        return next((closing for _, s, closing in kinds[at + 1:] if s == style), False)

    out, is_open, breaks = [], {"b": False, "i": False}, 0
    for at, (part, (name, style, closing)) in enumerate(zip(parts, kinds)):
        if style:
            if closing or not is_open[style]:
                is_open[style] = not closing
            else:
                before = "".join(parts[max(0, at - 1):at])[-1:]
                after = "".join(parts[at + 1:at + 2])[:1]
                if before.strip() and before != ">" and not after.isalnum():
                    is_open[style] = False
            continue
        if name == "br" or name in BLOCKS:
            breaks += 1 if name == "br" else 2
            if breaks >= 2:
                for s in is_open:
                    is_open[s] = is_open[s] and closes_later(at, s)
        elif not name and part.strip() and not part.startswith("<!--"):
            breaks = 0
            for s in is_open:
                part = f"<{s}>{part}</{s}>" if is_open[s] else part
        out.append(part)
    return "".join(out)


def tokens(node, styles=frozenset(), href=None, quote=0):
    """Flattens the tree into text runs, line breaks and paragraph ends."""
    for child in node.children:
        if isinstance(child, Comment):
            continue
        if isinstance(child, NavigableString):
            yield re.sub(r"[ \t\r\n\f]+", " ", str(child)), styles, href, quote
            continue
        name = child.name
        if name == "br":
            yield BREAK
        elif name == "hr":
            yield PARAGRAPH
            yield "---", frozenset({"rule"}), None, quote
            yield PARAGRAPH
        elif name in BLOCKS:
            yield PARAGRAPH
            if name == "li":
                yield "• ", styles, None, quote
            heading = {"b"} if re.fullmatch(r"h\d", name) else set()
            yield from tokens(child, styles | heading, href, quote + (name == "blockquote"))
            yield PARAGRAPH
        else:
            style = {STYLES[name]} if name in STYLES else set()
            link = child.get("href", "").strip() if name == "a" else ""
            yield from tokens(child, styles | style, link or href, quote)


def paragraphs(story):
    """Lists of lines; a line is a list of text runs."""
    lines, breaks = [[]], 0
    for token in tokens(story):
        if token is BREAK or token is PARAGRAPH:
            breaks = 2 if token is PARAGRAPH else breaks + 1
            continue
        if not token[0].strip():
            if not breaks and token[0]:
                lines[-1].append(token)
            continue
        if breaks >= 2:
            yield lines
            lines = [[]]
        elif breaks:
            lines.append([])
        breaks = 0
        lines[-1].append(token)
    yield lines


def escape(text):
    text = re.sub(r"([\\`*_\[\]<>~|])", r"\\\1", text)
    return re.sub(r"&(?=#?\w+;)", "&amp;", text)


def escape_start(line):
    """Stops a line from becoming a list, heading or rule."""
    line = re.sub(r"^([#+=-])", r"\\\1", line)
    return re.sub(r"^(\d+)([.)])", r"\1\\\2", line)


def mark(text, styles, before, after):
    """Emphasis marks if Markdown would accept them here, HTML tags otherwise."""
    if "u" in styles:
        text = f"<u>{text}</u>"
    if not styles & {"b", "i"}:
        return text
    word = re.compile(r"\w")
    fits = (not before or before.isspace() or (word.match(text) and not word.match(before) and before != "*")) and \
           (not after or after.isspace() or (word.match(text[-1]) and not word.match(after) and after != "*"))
    if fits:
        if "b" in styles:
            text = f"**{text}**"
        return f"_{text}_" if "i" in styles else text
    for style, tag in (("i", "em"), ("b", "strong")):
        if style in styles:
            text = f"<{tag}>{text}</{tag}>"
    return text


def render_line(line):
    runs = []
    for text, styles, href, _ in line:
        # Spaces go outside the emphasis, where Markdown needs them
        core = text.strip()
        plain = frozenset()
        parts = [(text, plain, href)] if not core else [
            (text[:len(text) - len(text.lstrip())], plain, href),
            (core, styles, href),
            (text[len(text.rstrip()):], plain, href),
        ]
        for part in parts:
            if not part[0]:
                continue
            if runs and runs[-1][1:] == part[1:]:
                runs[-1] = (runs[-1][0] + part[0], *part[1:])
            elif len(runs) > 1 and runs[-1][0].isspace() and runs[-2][1:] == part[1:]:
                space = runs.pop()[0]
                runs[-1] = (runs[-1][0] + space + part[0], *part[1:])
            else:
                runs.append(part)
    while runs and runs[0][0].isspace():
        runs.pop(0)
    while runs and runs[-1][0].isspace():
        runs.pop()
    out = ""
    for i, (text, styles, href) in enumerate(runs):
        if i == 0:
            text = text.lstrip()
        if i == len(runs) - 1:
            text = text.rstrip()
        if "rule" in styles:
            return "---"
        before = runs[i - 1][0][-1] if i else ""
        after = runs[i + 1][0][0] if i + 1 < len(runs) else ""
        # Two emphasised runs touching each other would merge their marks
        if i and runs[i - 1][1]:
            before = "*"
        if i + 1 < len(runs) and runs[i + 1][1]:
            after = "*"
        text = re.sub(r" {2,}", " ", text)
        body = escape(text)
        if i == 0 and not styles and not href:
            body = escape_start(body)
        body = mark(body, styles, before, after)
        if href:
            body = f"[{body}](<{href}>)"
        out += body
    return out


def story_markdown(raw):
    out = []
    for lines in paragraphs(story_element(decode(raw))):
        rendered = [r for r in map(render_line, lines) if r]
        if not rendered:
            continue
        quote = "> " * min(run[3] for line in lines for run in line)
        block = "\\\n".join(rendered)
        if quote:
            block = "\n".join(quote + part for part in block.split("\n"))
            if out and out[-1].startswith("> "):
                block = out.pop() + "\n>\n" + block
        out.append(block)
    return "\n\n".join(out)

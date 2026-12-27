import os
import re
import yaml
from datetime import date
from bs4 import BeautifulSoup
import glob

from story_text import decode, story_markdown

# Abbreviations the site used before it spelled its story codes out
OLD_TAGS = {'con': 'consensual', 'noncon': 'non-consensual', 'self': 'self-bondage', 'hum': 'humiliation', 'breath': 'breathplay',
            'reluct': 'reluctant', 'susp': 'suspension', 'slave': 'slavery', 'nc': 'non-consensual', 'kidnap': 'kidnapping'}


def parse_metadata(html, url):
    soup = BeautifulSoup(html, 'html.parser')

    metadata = {}
    metadata['original_url'] = url

    # Author
    author_elem = soup.find(string=re.compile(r'Author'))
    if author_elem:
        parent = author_elem.parent
        if parent.name in ['b', 'strong']:
             parent = parent.parent
        author_link = parent.find('a')
        if author_link:
            author_name = author_link.get_text(strip=True)
        else:
            author_name = parent.get_text(strip=True).split('-', 1)[-1].strip()
        metadata['authors'] = [author_name]

    # Story Codes
    codes_elem = soup.find(string=re.compile(r'Story Codes'))
    if codes_elem:
        parent = codes_elem.parent
        if parent.name in ['b', 'strong']:
             parent = parent.parent
        codes_text = parent.get_text(strip=True).split('-', 1)[-1].strip()
        tags = [c.strip().replace('/', '-') for c in codes_text.split(',')]
        metadata['tags'] = [OLD_TAGS.get(t, t) for t in tags if t and not re.fullmatch(r'X+|bdsm', t)]

    # Post Date
    date_elem = soup.find(string=re.compile(r'Post Date'))
    if date_elem:
        parent = date_elem.parent
        if parent.name in ['b', 'strong']:
             parent = parent.parent
        metadata['post_date'] = parent.get_text(strip=True).split('-', 1)[-1].strip()
        # Derive an ISO date (YYYY-MM-DD) that Hugo can parse and sort on,
        # from the source M/D/YYYY post date.
        m = re.match(r'^\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*$', metadata['post_date'])
        if m:
            month, day, year = (int(g) for g in m.groups())
            try:
                metadata['date'] = date(year, month, day)
            except ValueError:
                pass

    # Title
    title = soup.title.string.split('::')[0].strip() if soup.title else "Untitled"
    title = title.removeprefix("GaggedUtopia's Story Archive :").strip()
    metadata['title'] = title

    return metadata

def convert_all_stories():
    source_dir = "stories"
    target_dir = "website/content/stories"
    os.makedirs(target_dir, exist_ok=True)

    # Load mapping of recid to URL if available, or just use placeholders
    import json
    url_map = {}
    if os.path.exists("story_urls.json"):
        with open("story_urls.json", "r") as f:
            urls = json.load(f)
            for u in urls:
                recid = u.split('/')[-1].replace('.html', '')
                url_map[recid] = u

    html_files = glob.glob(os.path.join(source_dir, "*.html"))
    print(f"Converting {len(html_files)} HTML stories to Markdown...")

    for i, filepath in enumerate(html_files, 1):
        filename = os.path.basename(filepath)
        recid = filename.replace(".html", "")
        target_path = os.path.join(target_dir, recid + ".md")

        print(f"[{i}/{len(html_files)}] Converting {filename}...", end="\r", flush=True)

        try:
            with open(filepath, "rb") as f:
                raw_html = f.read()

            url = url_map.get(recid, f"https://utopiastories.com/story/{recid}.html")
            metadata = parse_metadata(decode(raw_html), url)
            content = story_markdown(raw_html)

            yaml_header = yaml.dump(metadata, sort_keys=False, allow_unicode=True)

            with open(target_path, "w", encoding="utf-8") as f:
                f.write("---\n")
                f.write(yaml_header)
                f.write("---\n\n")
                f.write(content)
                f.write("\n") # Ensure trailing newline

        except Exception as e:
            print(f"\nError converting {filename}: {e}")

    print(f"\nFinished converting {len(html_files)} stories.")

if __name__ == "__main__":
    convert_all_stories()

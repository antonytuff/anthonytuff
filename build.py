#!/usr/bin/env python3
"""Static site builder for anthonytuff - converts markdown to themed HTML."""

import os
import re
import shutil
from html import escape
import markdown
from pathlib import Path
from http.server import HTTPServer, SimpleHTTPRequestHandler
import sys
import json
import hashlib


def asset_version(path: 'Path') -> str:
    """Return a short content-hash for cache busting; empty if missing."""
    if not path.exists():
        return ''
    h = hashlib.md5()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()[:8]

ROOT = Path(__file__).parent
CONTENT = ROOT / "content"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"
OUTPUT = ROOT / "output"

SITE_NAME = "anthonytuff"

ASCII_BANNER = r"""
    ___    _   ____________  ____  _   ____  __________  ____________
   /   |  / | / /_  __/ / / / __ \/ | / /\ \/ /_  __/ / / / ____/ __/
  / /| | /  |/ / / / / /_/ / / / /  |/ /  \  / / / / / / / /_  / /_
 / ___ |/ /|  / / / / __  / /_/ / /|  /   / / / / / /_/ / __/ / __/
/_/  |_/_/ |_/ /_/ /_/ /_/\____/_/ |_/   /_/ /_/  \____/_/   /_/
"""

# All available tag categories for filter UI
ALL_TAGS = [
    "all", "recon", "tools", "web", "exploit", "privesc",
    "htb", "ctf", "linux", "windows", "osint",
    "forensics", "crypto", "reverse", "red-team",
    "networking", "malware", "scripting", "cloud"
]

SOCIAL_ICONS_HTML = """
<div class="social-icons">
  <a href="https://github.com/antonytuff" target="_blank" title="GitHub">
    <svg viewBox="0 0 24 24"><path d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0 0 24 12c0-6.63-5.37-12-12-12z"/></svg>
  </a>
  <a href="https://linkedin.com/in/anthony-mabi-9bb18b174" target="_blank" title="LinkedIn">
    <svg viewBox="0 0 24 24"><path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>
  </a>
  <a href="mailto:inert.fingers-0m@icloud.com" title="Email">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>
  </a>
</div>
"""


def parse_frontmatter(text):
    """Extract YAML-like frontmatter and body from markdown."""
    meta = {}
    body = text
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n(.*)$', text, re.DOTALL)
    if match:
        for line in match.group(1).strip().split('\n'):
            if ':' in line:
                key, val = line.split(':', 1)
                meta[key.strip()] = val.strip().strip('"\'')
        body = match.group(2)
    return meta, body


def normalize_cve(meta):
    """Prefix the title with the CVE ID and derive severity from the CVSS score."""
    cve = meta.get("cve", "")
    title = meta.get("title", "")
    if cve and cve.lower() not in title.lower():
        meta["title"] = f"{cve}: {title}" if title else cve

    if meta.get("severity"):
        meta["severity"] = meta["severity"].lower()
    elif meta.get("cvss"):
        try:
            score = float(meta["cvss"])
        except ValueError:
            return meta
        meta["severity"] = ("critical" if score >= 9 else "high" if score >= 7
                            else "medium" if score >= 4 else "low" if score > 0 else "none")
    return meta


def build_severity_html(meta):
    """Build the severity badge for a CVE; empty for other content."""
    sev = meta.get("severity", "")
    if not sev:
        return ""
    label = escape(f"{sev.upper()} {meta.get('cvss', '')}".strip())
    return f'<span class="severity {escape(sev)}">{label}</span>'


def build_research_badge_html(meta):
    """Badge marking a CVE as my own original research; empty otherwise."""
    if meta.get("cve"):
        return f'<span class="research-badge">{escape(meta["cve"])}</span>'
    return ""


def build_cve_facts_html(meta):
    """Build the details table at the top of a CVE page, skipping blank fields."""
    def link(url, label):
        return f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>'

    rows = []
    cve = meta.get("cve", "")
    if re.fullmatch(r'CVE-\d{4}-\d{4,}', cve):
        rows.append(("CVE ID", link(f"https://nvd.nist.gov/vuln/detail/{cve}", cve)))
    elif cve:
        rows.append(("CVE ID", escape(cve)))
    if meta.get("severity"):
        rows.append(("Severity", build_severity_html(meta)))
    for key, label in [("vector", "CVSS Vector"), ("product", "Product"),
                       ("affected", "Affected"), ("fixed", "Fixed in"), ("cwe", "Weakness")]:
        if meta.get(key):
            rows.append((label, escape(meta[key])))
    for key, label in [("advisory", "Advisory"), ("poc", "PoC")]:
        if meta.get(key):
            rows.append((label, link(meta[key], meta[key])))
    if not rows:
        return ""
    body = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows)
    return f'<dl class="cve-facts">{body}</dl>'


def render_template(template_name, **kwargs):
    """Render an HTML template with variable substitution."""
    tmpl = (TEMPLATES / template_name).read_text(encoding='utf-8')
    for key, val in kwargs.items():
        tmpl = tmpl.replace('{{' + key + '}}', str(val))
    tmpl = re.sub(r'\{\{[^}]+\}\}', '', tmpl)
    return tmpl


def md_to_html(text):
    """Convert markdown to HTML with extensions."""
    return markdown.markdown(text, extensions=[
        'tables', 'fenced_code', 'toc',
        'codehilite',
    ], extension_configs={
        'codehilite': {'guess_lang': False},
    })


def get_tag_class(tag):
    """Return CSS class for a given tag."""
    tag = tag.strip().lower()
    colored = ['htb', 'ctf', 'red-team', 'exploit', 'linux', 'windows',
               'web', 'osint', 'forensics', 'crypto', 'privesc', 'reverse']
    return tag if tag in colored else ''


def build_tag_html(tags_str, limit=5):
    """Build tag span HTML from comma-separated tags string, limited to 5 tags."""
    if not tags_str:
        return ""
    html = ""
    tags_list = [t.strip() for t in tags_str.split(",") if t.strip()]
    for tag in tags_list[:limit]:
        cls = get_tag_class(tag)
        html += f'<span class="tag {cls}">{tag}</span>'
    return html


def build_sidebar_html(all_posts, current_tags, root):
    """Build sidebar with categories and tags for blog/writeup post pages."""
    # Collect categories (sections)
    blog_count = sum(1 for p in all_posts if 'blog/' in p.get('url', ''))
    writeup_count = sum(1 for p in all_posts if 'writeups/' in p.get('url', ''))
    cve_count = sum(1 for p in all_posts if 'cves/' in p.get('url', ''))

    # Collect all tags with counts
    tag_counts = {}
    for p in all_posts:
        if p.get("tags"):
            for t in p["tags"].split(","):
                t = t.strip().lower()
                tag_counts[t] = tag_counts.get(t, 0) + 1

    # Recent posts
    recent = sorted(all_posts, key=lambda p: p.get("date", ""), reverse=True)[:5]
    recent_html = ""
    for p in recent:
        recent_html += f'<a href="{root}{p["url"]}" class="sidebar-post">{p.get("title", "Untitled")}</a>\n'

    # Tags cloud
    tags_html = ""
    for tag in sorted(tag_counts.keys()):
        cls = get_tag_class(tag)
        active = "active" if tag in current_tags else ""
        tags_html += f'<span class="sidebar-tag {cls} {active}">{tag} <span class="tag-count">{tag_counts[tag]}</span></span>\n'

    return f"""
    <aside class="sidebar">
      <div class="sidebar-section">
        <div class="sidebar-title">categories</div>
        <a href="{root}blog.html" class="sidebar-cat">
          <span>Blog</span><span class="cat-count">{blog_count}</span>
        </a>
        <a href="{root}writeups.html" class="sidebar-cat">
          <span>Writeups</span><span class="cat-count">{writeup_count}</span>
        </a>
        <a href="{root}cves.html" class="sidebar-cat">
          <span>CVEs</span><span class="cat-count">{cve_count}</span>
        </a>
      </div>
      <div class="sidebar-section">
        <div class="sidebar-title">tags</div>
        <div class="sidebar-tags">{tags_html}</div>
      </div>
      <div class="sidebar-section">
        <div class="sidebar-title">recent posts</div>
        <div class="sidebar-recent">{recent_html}</div>
      </div>
    </aside>
    """


def extract_toc(html_body):
    """Extract headings from HTML and build a table of contents + add IDs."""
    toc_items = []

    def collect_heading(match):
        level = match.group(1)
        attrs = match.group(2)
        content = match.group(3)
        clean = re.sub(r'<[^>]+>', '', content)
        # Get existing id or generate one
        id_match = re.search(r'id="([^"]+)"', attrs)
        slug = id_match.group(1) if id_match else re.sub(r'[^a-z0-9]+', '-', clean.lower()).strip('-')
        toc_items.append((int(level), clean, slug))
        # Ensure id is present
        if not id_match:
            return f'<h{level} id="{slug}"{attrs}>{content}</h{level}>'
        return match.group(0)

    modified_html = re.sub(r'<h([1-4])(\s[^>]*)?>(.+?)</h[1-4]>', collect_heading, html_body)
    return modified_html, toc_items


def build_toc_html(toc_items):
    """Build clickable table of contents HTML."""
    if not toc_items:
        return ""
    html = '<div class="toc">\n'
    html += '  <div class="toc-title">Table of Contents</div>\n'
    html += '  <nav class="toc-nav">\n'
    for level, text, slug in toc_items:
        indent_class = f"toc-h{level}"
        html += f'    <a href="#{slug}" class="toc-link {indent_class}">{text}</a>\n'
    html += '  </nav>\n</div>\n'
    return html


def build_post(md_path, section, all_posts, root=""):
    """Build a single post page and return its metadata."""
    text = md_path.read_text(encoding='utf-8')
    meta, body = parse_frontmatter(text)
    facts_html = ""
    research_badge = ""
    if section == "cves":
        normalize_cve(meta)
        facts_html = build_cve_facts_html(meta)
        research_badge = " " + build_research_badge_html(meta)
    html_body = md_to_html(body)
    if section == "cves":
        # Open external links in a new tab (e.g. the References list)
        html_body = re.sub(r'<a href="(https?://[^"]+)"(?![^>]*target=)',
                           r'<a href="\1" target="_blank" rel="noopener"', html_body)

    # Add IDs to headings and extract TOC
    html_body, toc_items = extract_toc(html_body)
    toc_html = build_toc_html(toc_items)

    back_url = f"{root}{section}.html"
    back_label = "CVEs" if section == "cves" else section

    difficulty_badge = ""
    if meta.get("difficulty"):
        d = meta["difficulty"]
        difficulty_badge = f' <span class="difficulty {d}">{d.upper()}</span>'

    tags_html = build_tag_html(meta.get("tags", ""))
    current_tags = [t.strip().lower() for t in meta.get("tags", "").split(",") if t.strip()]

    sidebar = build_sidebar_html(all_posts, current_tags, root) if all_posts else ""

    # Reading time estimate
    word_count = len(body.split())
    read_time = max(1, round(word_count / 200))

    article = f"""
    <a href="{back_url}" class="back-link">back to {back_label}</a>
    <article class="article-content" id="article-body">
      <h1>{meta.get('title', 'Untitled')}{difficulty_badge}{research_badge}</h1>
      <div class="article-meta">
        <span class="date">{meta.get('date', '')}</span>
        <span class="read-time">{read_time} min read</span>
        {tags_html}
      </div>
      {facts_html}
      <div class="post-search-bar">
        <input type="text" id="post-search" placeholder="Search in this post..." autocomplete="off">
      </div>
      <div class="article-body-wrap">
        {toc_html}
        <div id="article-text">
        {html_body}
        </div>
      </div>
    </article>
    """

    nav_active = {f"nav_{section}": "active"}
    page = render_template("base.html",
        title=meta.get("title", "Untitled"),
        site_name=SITE_NAME,
        description=meta.get("description", ""),
        root=root,
        content=article,
        container_class="container-wide",
        **nav_active
    )

    slug = md_path.stem
    out_dir = OUTPUT / section
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{slug}.html").write_text(page, encoding='utf-8')

    meta["slug"] = slug
    meta["url"] = f"{section}/{slug}.html"
    return meta


def collect_used_tags(posts):
    """Get sorted list of unique tags used across posts."""
    tags = set()
    for p in posts:
        if p.get("tags"):
            for t in p["tags"].split(","):
                tags.add(t.strip().lower())
    return sorted(tags)


def build_search_filter_html(posts, show_tag_filters=True):
    """Build the search bar and, optionally, the tag filter buttons."""
    tag_filters_html = ""
    if show_tag_filters:
        used_tags = collect_used_tags(posts)
        tag_buttons = '<button class="tag-filter active" data-tag="all">all</button>\n'
        for tag in used_tags:
            cls = get_tag_class(tag)
            tag_buttons += f'          <button class="tag-filter {cls}" data-tag="{tag}">{tag}</button>\n'
        tag_filters_html = f"""
      <div class="tag-filters">
        {tag_buttons}
      </div>"""

    return f"""
    <div class="search-filter-bar">
      <div class="search-box">
        <input type="text" id="search-input" placeholder="grep -i 'search posts...'" autocomplete="off">
      </div>{tag_filters_html}
    </div>
    """


def build_listing(posts, section, title, description):
    """Build a listing page for blog or writeups."""
    posts_sorted = sorted(posts, key=lambda p: p.get("date", ""), reverse=True)

    search_html = build_search_filter_html(posts_sorted, show_tag_filters=False)
    intro_html = ""
    if section == "cves":
        intro_html = """
    <div class="section-intro">
      <p>I am quite interested in security research, and this is where you will find unique things I have worked on and what I have found along the way.</p>
    </div>"""

    cards = []
    for p in posts_sorted:
        tags_str = p.get("tags", "")
        tags_html = build_tag_html(tags_str)

        diff_html = ""
        if p.get("difficulty"):
            d = p["difficulty"]
            diff_html = f'<span class="difficulty {d}">{d.upper()}</span>'

        cards.append(f"""
        <a href="{p['url']}" class="post-card" data-tags="{tags_str}">
          <div class="meta">
            <span class="date">{p.get('date', '')}</span>
            {tags_html} {diff_html} {build_severity_html(p)} {build_research_badge_html(p) if section == "cves" else ""}
          </div>
          <h2>{p.get('title', 'Untitled')}</h2>
          <p>{p.get('description', '')}</p>
        </a>
        """)

    content = f"""
    <div class="section-header">
      <h1>{title}</h1>
      <p>{description}</p>
    </div>
    {intro_html}
    {search_html}
    <div class="post-list">
      {''.join(cards) if cards else '<p style="color:var(--text-dim)">No posts yet. Add .md files to content/' + section + '/ and rebuild.</p>'}
    </div>
    <div class="no-results">
      <p>root@blog:~# No matching posts found.</p>
    </div>
    """

    nav_active = {f"nav_{section}": "active"}
    page = render_template("base.html",
        title=title,
        site_name=SITE_NAME,
        description=description,
        root="",
        content=content,
        **nav_active
    )
    (OUTPUT / f"{section}.html").write_text(page, encoding='utf-8')


def build_resume():
    """Build the resume page with creative layout, badges, links, and CV download."""
    resume_path = CONTENT / "resume.md"
    if not resume_path.exists():
        return

    text = resume_path.read_text(encoding='utf-8')
    meta, body = parse_frontmatter(text)

    # Parse sections from markdown
    sections = {}
    current_section = None
    current_content = []

    for line in body.strip().split('\n'):
        if line.startswith('## '):
            if current_section:
                sections[current_section] = '\n'.join(current_content)
            current_section = line[3:].strip().lower()
            current_content = []
        else:
            current_content.append(line)
    if current_section:
        sections[current_section] = '\n'.join(current_content)

    # CV download button
    cv_path = meta.get("cv_download", "")
    cv_button = ""
    if cv_path:
        cv_button = f"""
        <a href="{cv_path}" class="cv-download" download>
          <svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
          Download CV
        </a>
        """

    # Resume header
    header_html = f"""
    <div class="resume-header">
      <div>
        <h1>Anthony Tuff</h1>
        <p>{meta.get('description', '')}</p>
      </div>
      {cv_button}
    </div>
    """

    # whoami / about
    whoami_html = ""
    if 'whoami' in sections:
        whoami_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">~$</span> whoami</div>
      <div class="article-content">{md_to_html(sections['whoami'])}</div>
    </div>
    """

    # Skills as styled grid
    skills_html = ""
    if 'skills' in sections:
        # Small glyph per skill category (matched by case-insensitive substring on the label)
        skill_icons = [
            ('offensive', '⚔'),
            ('web', '🜸'),
            ('api', '🜸'),
            ('network', '⌬'),
            ('cloud', '☁'),
            ('mobile', '⌘'),
            ('devsecops', '∞'),
            ('programming', '{}'),
            ('dfir', '◉'),
            ('framework', '▦'),
            ('tools', '⚙'),
        ]

        def glyph_for(label_text):
            ll = label_text.lower()
            for key, g in skill_icons:
                if key in ll:
                    return g
            return '›'

        cards = []
        for line in sections['skills'].strip().split('\n'):
            line = line.strip()
            if not line.startswith('- '):
                continue
            line = line[2:]
            label = ''
            desc = ''
            if '**' in line:
                parts = line.split('**')
                label = parts[1].strip() if len(parts) > 1 else ''
                desc = parts[2].lstrip(':').strip() if len(parts) > 2 else ''
            else:
                label = line.strip()
            chips_html = ''
            if desc:
                for chip in (c.strip() for c in desc.split(',')):
                    if chip:
                        chips_html += f'<span class="skill-chip">{chip}</span>'
            icon = glyph_for(label)
            cards.append(
                f'<div class="skill-card">'
                f'  <div class="skill-card-head">'
                f'    <span class="skill-card-icon">{icon}</span>'
                f'    <span class="skill-card-label">{label}</span>'
                f'    <span class="skill-card-count">{chips_html.count("skill-chip") or ""}</span>'
                f'  </div>'
                f'  <div class="skill-chips">{chips_html}</div>'
                f'</div>'
            )
        skills_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">&gt;_</span> skills</div>
      <div class="skill-grid">{''.join(cards)}</div>
    </div>
    """

    # Certifications as terminal-style cards
    certs_html = ""
    if 'certifications' in sections:
        # Order matters — most-specific keys first. "practical" must precede plain "ceh".
        badge_map = [
            ('ceh practical', ('CEH Master', 'EC-Council', 'ceh', 'static/badge-ceh-practical.png')),
            ('ceh master', ('CEH Master', 'EC-Council', 'ceh', 'static/badge-ceh-practical.png')),
            ('ceh', ('CEH', 'EC-Council', 'ceh', 'static/badge-ceh.jpg')),
            ('ewptx', ('eWPTX', 'INE (eLearnSecurity)', 'ewptx', 'static/badge-ewptx.svg')),
            ('crte', ('CRTE', 'Altered Security', 'crte', 'static/badge-crte.jpg')),
            ('crto', ('CRTO', 'Zero Point Security', 'crto', 'static/badge-crto.png')),
            ('ctia', ('CTIA', 'EC-Council', 'ctia', 'static/badge-ctia.png')),
            ('csa', ('CSA', 'EC-Council', 'csa', 'static/badge-csa.jpg')),
            ('mcrta', ('MCRTA', 'Cyberwarfare Labs', 'mcrta', 'static/badge-mcrta.png')),
            ('mail service', ('MAIL', 'Extreme Red Team Laboratories', 'mail', 'static/badge-extreme-mail.png')),
            ('htb', ('HTB', 'Hack The Box', 'htb', 'static/htb-badge-rastalabs.png')),
            ('iso 22301', ('CLI', 'Datasec', 'cli', '')),
            ('cscu', ('CSCU', 'EC-Council', 'cscu', 'static/badge-cscu.png')),
            ('cei', ('CEI', 'EC-Council', 'cei', 'static/badge-cei.png')),
            ('ccna', ('CCNA', 'Cisco', 'ccna', 'static/badge-ccna.png')),
        ]
        cards = []
        for line in sections['certifications'].strip().split('\n'):
            line = line.strip()
            if not line.startswith('- '):
                continue
            cert_text = line[2:].strip()
            verify_url = ''
            if ' | ' in cert_text:
                cert_text, verify_url = cert_text.rsplit(' | ', 1)
                verify_url = verify_url.strip()

            # Optional issue year embedded as [YYYY]
            issued = ''
            year_match = re.search(r'\[(\d{4})\]', cert_text)
            if year_match:
                issued = year_match.group(1)
                cert_text = re.sub(r'\s*\[\d{4}\]\s*', ' ', cert_text).strip()

            # Split into title and issuer on " - "
            title = cert_text
            issuer = ''
            if ' - ' in cert_text:
                title, issuer = cert_text.split(' - ', 1)
                title = title.strip()
                issuer = issuer.strip()

            icon_cls = 'default'
            # Derive a short acronym from the leading token (strip parens/version markers)
            lead = re.split(r'[\s\(]', title, maxsplit=1)[0]
            short = re.sub(r'[^A-Za-z0-9+]', '', lead)[:5] or title[:4].strip()
            badge_img = ''
            for key, (abbr, iss, cls, img) in badge_map:
                if key in cert_text.lower():
                    short = abbr
                    if not issuer:
                        issuer = iss
                    icon_cls = cls
                    badge_img = img
                    break

            if badge_img and (ROOT / badge_img).exists():
                v = asset_version(ROOT / badge_img)
                src = f'{badge_img}?v={v}' if v else badge_img
                icon_html = f'<img src="{src}" alt="{short}" class="cert-icon-img" loading="lazy">'
            else:
                long_cls = ' long' if len(short) >= 4 else ''
                icon_html = f'<div class="cert-icon-fallback {icon_cls}{long_cls}">{short}</div>'

            verified_html = '<span class="cert-verified">[VERIFIED]</span>' if verify_url else ''
            issued_html = f'<span class="cert-meta-item"><span class="cert-meta-key">Issued:</span> {issued}</span>' if issued else ''
            issuer_html = f'<span class="cert-meta-item"><span class="cert-meta-key">Provider:</span> {issuer}</span>' if issuer else ''
            verify_html = f'<a href="{verify_url}" target="_blank" class="cert-verify-link">$ view-credential --verify</a>' if verify_url else ''

            cards.append(f"""
            <div class="cert-card">
              <div class="cert-icon-wrap">{icon_html}</div>
              <div class="cert-body">
                <div class="cert-head">
                  <h3 class="cert-title">{title}</h3>
                  {verified_html}
                </div>
                <div class="cert-meta">
                  <span class="cert-status"><span class="cert-status-dot"></span>Status: Active</span>
                  {issued_html}
                  {issuer_html}
                </div>
                {verify_html}
              </div>
            </div>""")

        certs_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">[*]</span> certifications</div>
      <div class="cert-grid">{''.join(cards)}</div>
    </div>
    """

    # Experience as timeline
    exp_html = ""
    if 'experience' in sections:
        items = []
        current_title = ""
        current_date = ""
        current_bullets = []

        for line in sections['experience'].strip().split('\n'):
            line = line.strip()
            if line.startswith('### '):
                if current_title:
                    bullets = ''.join(f'<li>{b}</li>' for b in current_bullets)
                    items.append(f"""
                    <div class="timeline-item">
                      <h3>{current_title}</h3>
                      <div class="timeline-date">{current_date}</div>
                      <ul>{bullets}</ul>
                    </div>""")
                current_title = line[4:].strip()
                current_date = ""
                current_bullets = []
            elif line.startswith('*') and line.endswith('*'):
                current_date = line.strip('*')
            elif line.startswith('- '):
                current_bullets.append(line[2:])

        if current_title:
            bullets = ''.join(f'<li>{b}</li>' for b in current_bullets)
            items.append(f"""
            <div class="timeline-item">
              <h3>{current_title}</h3>
              <div class="timeline-date">{current_date}</div>
              <ul>{bullets}</ul>
            </div>""")

        exp_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">#!/</span> experience</div>
      <div class="timeline">{''.join(items)}</div>
    </div>
    """

    # Achievements
    ach_html = ""
    if 'achievements' in sections:
        ach_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">[+]</span> achievements</div>
      <div class="article-content">{md_to_html(sections['achievements'])}</div>
    </div>
    """

    # Education
    edu_html = ""
    if 'education' in sections:
        edu_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">0x</span> education</div>
      <div class="article-content">{md_to_html(sections['education'])}</div>
    </div>
    """

    # Links as styled buttons
    links_html = ""
    if 'links' in sections:
        link_items = []
        for line in sections['links'].strip().split('\n'):
            line = line.strip()
            if line.startswith('- '):
                line = line[2:]
                # Parse markdown links
                match = re.search(r'\[([^\]]+)\]\(([^)]+)\)', line)
                if match:
                    label_text = line.split(':')[0].strip() if ':' in line else match.group(1)
                    url = match.group(2)
                    icon_svg = ''
                    ll = label_text.lower()
                    if 'github' in ll:
                        icon_svg = '<svg viewBox="0 0 24 24"><path d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0 0 24 12c0-6.63-5.37-12-12-12z"/></svg>'
                    elif 'linkedin' in ll:
                        icon_svg = '<svg viewBox="0 0 24 24"><path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>'
                    link_items.append(f'<a href="{url}" target="_blank" class="resume-link">{icon_svg} {label_text}</a>')
                elif 'email' in line.lower() or '@' in line:
                    email = line.split(':')[-1].strip() if ':' in line else line
                    link_items.append(f'<a href="mailto:{email}" class="resume-link"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg> {email}</a>')

        links_html = f"""
    <div class="resume-block reveal">
      <div class="resume-block-title"><span class="section-icon">@</span> links</div>
      <div class="resume-links">{''.join(link_items)}</div>
    </div>
    """

    content = f"""
    <div class="resume-page">
      {header_html}
      {whoami_html}
      {certs_html}
      {skills_html}
      {exp_html}
      {ach_html}
      {edu_html}
      {links_html}
    </div>
    """

    page = render_template("base.html",
        title="Resume",
        site_name=SITE_NAME,
        description=meta.get("description", ""),
        root="",
        content=content,
        nav_resume="active"
    )
    (OUTPUT / "resume.html").write_text(page, encoding='utf-8')


def build_index(blog_posts, writeup_posts):
    """Build the homepage."""
    all_posts = blog_posts + writeup_posts
    posts_sorted = sorted(all_posts, key=lambda p: p.get("date", ""), reverse=True)

    search_html = build_search_filter_html(all_posts, show_tag_filters=False)

    cards = []
    for p in posts_sorted:
        tags_str = p.get("tags", "")
        tags_html = build_tag_html(tags_str)

        diff_html = ""
        if p.get("difficulty"):
            d = p["difficulty"]
            diff_html = f'<span class="difficulty {d}">{d.upper()}</span>'

        cards.append(f"""
        <a href="{p['url']}" class="post-card" data-tags="{tags_str}">
          <div class="meta">
            <span class="date">{p.get('date', '')}</span>
            {tags_html} {diff_html}
          </div>
          <h2>{p.get('title', 'Untitled')}</h2>
          <p>{p.get('description', '')}</p>
        </a>
        """)

    content = f"""
    <div class="hero">
      <pre class="ascii-banner">{ASCII_BANNER}</pre>
      <p class="subtitle"><span class="typing-text"></span></p>
      <div class="links">
        <a href="blog.html">Blog</a>
        <a href="writeups.html">Writeups</a>
        <a href="resume.html">Resume</a>
      </div>
      <div class="hero-socials">
        <a href="https://github.com/antonytuff" target="_blank" title="GitHub">
          <svg viewBox="0 0 24 24"><path fill="currentColor" d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0 0 24 12c0-6.63-5.37-12-12-12z"/></svg>
        </a>
        <a href="https://linkedin.com/in/anthony-mabi-9bb18b174" target="_blank" title="LinkedIn">
          <svg viewBox="0 0 24 24"><path fill="currentColor" d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>
        </a>
        <a href="mailto:inert.fingers-0m@icloud.com" title="Email">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>
        </a>
      </div>
    </div>

    <div class="about-section reveal">
      <p>Cybersecurity Engineer with 7+ years of experience across offensive security, DevSecOps, cloud security, and security automation. Specialized in red teaming,intiala access, and building automated security tooling - with a growing focus on AI-driven security solutions and LLM security research. 200+ engagements delivered across enterprise, government, and financial sectors.</p>
      <div class="about-stats">
        <div class="stat-box">
          <span class="stat-num">{len(writeup_posts)}</span>
          <span class="stat-label">Writeups</span>
        </div>
        <div class="stat-box">
          <span class="stat-num">{len(blog_posts)}</span>
          <span class="stat-label">Articles</span>
        </div>
        <div class="stat-box">
          <span class="stat-num">{len(collect_used_tags(all_posts))}</span>
          <span class="stat-label">Topics</span>
        </div>
        <div class="stat-box">
          <span class="stat-num">{len(all_posts)}</span>
          <span class="stat-label">Total Posts</span>
        </div>
      </div>
    </div>

    <div class="section-header reveal">
      <h1>latest</h1>
      <p>Browse all posts and writeups</p>
    </div>
    {search_html}
    <div class="post-list">
      {''.join(cards) if cards else '<p style="color:var(--text-dim)">No posts yet.</p>'}
    </div>
    <div class="pagination" data-per-page="6"></div>
    <div class="no-results">
      <p>root@blog:~# No matching posts found.</p>
    </div>
    """

    page = render_template("base.html",
        title="Home",
        site_name=SITE_NAME,
        description="Cybersecurity blog and HTB writeups",
        root="",
        content=content,
        nav_home="active"
    )
    (OUTPUT / "index.html").write_text(page, encoding='utf-8')


def build_contact():
    """Build the contact page with a form that sends emails via Formspree."""
    content = """
    <div class="contact-page">
      <div class="contact-header">
        <h1 class="contact-title">Get in Touch</h1>
        <p class="contact-subtitle">Have a question, want to collaborate, or just want to say hello? Drop me a message.</p>
      </div>

      <div class="contact-grid">
        <div class="contact-form-wrap">
          <div class="contact-form-terminal">
            <div class="terminal-bar">
              <span class="terminal-dot red"></span>
              <span class="terminal-dot yellow"></span>
              <span class="terminal-dot green"></span>
              <span class="terminal-title">root@anthonytuff:~/contact</span>
            </div>
            <form class="contact-form" id="contact-form" action="https://formspree.io/f/YOUR_FORM_ID" method="POST">
              <div class="form-group">
                <label for="name">$ echo $NAME</label>
                <input type="text" id="name" name="name" placeholder="Your name" required>
              </div>
              <div class="form-group">
                <label for="email">$ echo $EMAIL</label>
                <input type="email" id="email" name="email" placeholder="your@email.com" required>
              </div>
              <div class="form-group">
                <label for="subject">$ echo $SUBJECT</label>
                <input type="text" id="subject" name="subject" placeholder="What's this about?">
              </div>
              <div class="form-group">
                <label for="message">$ cat << EOF</label>
                <textarea id="message" name="message" rows="6" placeholder="Your message..." required></textarea>
              </div>
              <button type="submit" class="form-submit">
                <span class="submit-text">$ send_message --to anthonytuff</span>
                <span class="submit-sending" style="display:none">Sending...</span>
                <span class="submit-done" style="display:none">Message sent!</span>
              </button>
            </form>
          </div>
        </div>

        <div class="contact-info">
          <div class="contact-card">
            <div class="contact-card-title">Other ways to reach me</div>
            <a href="https://github.com/antonytuff" target="_blank" class="contact-method">
              <svg viewBox="0 0 24 24" width="20" height="20"><path fill="currentColor" d="M12 0C5.37 0 0 5.37 0 12c0 5.31 3.435 9.795 8.205 11.385.6.105.825-.255.825-.57 0-.285-.015-1.23-.015-2.235-3.015.555-3.795-.735-4.035-1.41-.135-.345-.72-1.41-1.23-1.695-.42-.225-1.02-.78-.015-.795.945-.015 1.62.87 1.845 1.23 1.08 1.815 2.805 1.305 3.495.99.105-.78.42-1.305.765-1.605-2.67-.3-5.46-1.335-5.46-5.925 0-1.305.465-2.385 1.23-3.225-.12-.3-.54-1.53.12-3.18 0 0 1.005-.315 3.3 1.23.96-.27 1.98-.405 3-.405s2.04.135 3 .405c2.295-1.56 3.3-1.23 3.3-1.23.66 1.65.24 2.88.12 3.18.765.84 1.23 1.905 1.23 3.225 0 4.605-2.805 5.625-5.475 5.925.435.375.81 1.095.81 2.22 0 1.605-.015 2.895-.015 3.3 0 .315.225.69.825.57A12.02 12.02 0 0 0 24 12c0-6.63-5.37-12-12-12z"/></svg>
              <div>
                <span class="method-label">GitHub</span>
                <span class="method-value">antonytuff</span>
              </div>
            </a>
            <a href="https://linkedin.com/in/anthony-mabi-9bb18b174" target="_blank" class="contact-method">
              <svg viewBox="0 0 24 24" width="20" height="20"><path fill="currentColor" d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>
              <div>
                <span class="method-label">LinkedIn</span>
                <span class="method-value">anthony-mabi</span>
              </div>
            </a>
            <a href="mailto:inert.fingers-0m@icloud.com" class="contact-method">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>
              <div>
                <span class="method-label">Email</span>
                <span class="method-value">inert.fingers-0m@icloud.com</span>
              </div>
            </a>
          </div>

          <div class="contact-card">
            <div class="contact-card-title">Response time</div>
            <p style="color:var(--text-dim);font-size:0.85rem;line-height:1.6;">
              I typically respond within 24-48 hours. For urgent matters, reach out via LinkedIn or Twitter DM.
            </p>
          </div>
        </div>
      </div>
    </div>
    """

    page = render_template("base.html",
        title="Contact",
        site_name=SITE_NAME,
        description="Get in touch with Anthony Tuff",
        root="",
        content=content,
        nav_contact="active"
    )
    (OUTPUT / "contact.html").write_text(page, encoding='utf-8')


def build():
    """Main build function - two-pass: collect metadata, then build with sidebar."""
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir()

    if STATIC.exists():
        shutil.copytree(STATIC, OUTPUT / "static")

    # Copy CNAME to output root for GitHub Pages custom domain
    cname = STATIC / "CNAME"
    if cname.exists():
        shutil.copy(cname, OUTPUT / "CNAME")

    # Pass 1: collect metadata from all posts (no sidebar yet)
    blog_posts = []
    blog_dir = CONTENT / "blog"
    if blog_dir.exists():
        for md in blog_dir.glob("*.md"):
            text = md.read_text(encoding='utf-8')
            meta, _ = parse_frontmatter(text)
            meta["slug"] = md.stem
            meta["url"] = f"blog/{md.stem}.html"
            meta["_path"] = md
            blog_posts.append(meta)

    writeup_posts = []
    writeup_dir = CONTENT / "writeups"
    if writeup_dir.exists():
        for md in writeup_dir.glob("*.md"):
            text = md.read_text(encoding='utf-8')
            meta, _ = parse_frontmatter(text)
            meta["slug"] = md.stem
            meta["url"] = f"writeups/{md.stem}.html"
            meta["_path"] = md
            writeup_posts.append(meta)

    project_posts = []
    project_dir = CONTENT / "projects"
    if project_dir.exists():
        for md in project_dir.glob("*.md"):
            text = md.read_text(encoding='utf-8')
            meta, _ = parse_frontmatter(text)
            meta["slug"] = md.stem
            meta["url"] = f"projects/{md.stem}.html"
            meta["_path"] = md
            project_posts.append(meta)

    cve_posts = []
    cve_dir = CONTENT / "cves"
    if cve_dir.exists():
        for md in cve_dir.glob("*.md"):
            # _template.md and any other _-prefixed draft stay unpublished
            if md.name.startswith("_"):
                continue
            text = md.read_text(encoding='utf-8')
            meta, _ = parse_frontmatter(text)
            normalize_cve(meta)
            meta["slug"] = md.stem
            meta["url"] = f"cves/{md.stem}.html"
            meta["_path"] = md
            cve_posts.append(meta)

    all_posts = blog_posts + writeup_posts + project_posts + cve_posts

    # Pass 2: build posts with sidebar using all_posts for context
    for p in blog_posts:
        build_post(p["_path"], "blog", all_posts, root="../")

    for p in writeup_posts:
        build_post(p["_path"], "writeups", all_posts, root="../")

    for p in project_posts:
        build_post(p["_path"], "projects", all_posts, root="../")

    for p in cve_posts:
        build_post(p["_path"], "cves", all_posts, root="../")

    build_listing(blog_posts, "blog", "cat /blog/*", "Cybersecurity articles, tutorials, and research")
    build_listing(writeup_posts, "writeups", "cat /writeups/*", "HackTheBox and CTF writeups")
    build_listing(project_posts, "projects", "ls /projects/", "Tools, research, and open-source security projects")
    build_listing(cve_posts, "cves", "cat /cves/*", "Root cause, exploitation, and remediation for CVEs I have researched")
    build_resume()
    build_contact()
    build_index(blog_posts, writeup_posts)

    # Generate search index JSON
    search_data = []
    for p in all_posts:
        url = p.get("url", "")
        if "blog/" in url:
            section = "blog"
        elif "projects/" in url:
            section = "projects"
        elif "cves/" in url:
            section = "cves"
        else:
            section = "writeups"
        search_data.append({
            "title": p.get("title", "Untitled"),
            "url": url,
            "date": p.get("date", ""),
            "tags": p.get("tags", ""),
            "description": p.get("description", ""),
            "section": section,
            "difficulty": p.get("difficulty", "")
        })
    (OUTPUT / "search-index.json").write_text(json.dumps(search_data, indent=2), encoding='utf-8')

    print(f"[+] Built {len(blog_posts)} blog posts")
    print(f"[+] Built {len(writeup_posts)} writeups")
    print(f"[+] Built {len(project_posts)} projects")
    print(f"[+] Built {len(cve_posts)} CVEs")
    print(f"[+] Search index: {len(search_data)} entries")
    print(f"[+] Output: {OUTPUT}")


def serve(port=8000):
    """Serve the output directory for local preview, with no-cache headers."""
    os.chdir(OUTPUT)

    class NoCacheHandler(SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
            self.send_header('Pragma', 'no-cache')
            self.send_header('Expires', '0')
            super().end_headers()

    server = HTTPServer(("0.0.0.0", port), NoCacheHandler)
    print(f"[*] Serving at http://localhost:{port}")
    print("[*] Press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Stopped")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        build()
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
    else:
        build()

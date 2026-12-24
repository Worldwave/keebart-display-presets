"""Static search and sharing metadata for the public site built by gallery.py."""

from html import escape
import json
from pathlib import Path
import shutil
from xml.etree import ElementTree as ET

BASE = "https://displays.keebart.com/"
SITE = "Keebart Displays"
PAGES = {
    "simulator": (
        "Keyboard Display Simulator for OLED & Sharp MiP | Keebart",
        "Preview Keebart Horizon on both halves of a split keyboard. Try typing, switch layers "
        "and see how OLED and Sharp MiP screens respond in your browser.",
        "Keebart Horizon showing a moonlit mountain on OLED and a lighthouse on Sharp MiP.",
    ),
    "designer": (
        "Keyboard Display Designer for OLED & Sharp MiP | Keebart",
        "Design OLED and Sharp MiP screens for your split keyboard. Place layer labels and battery "
        "indicators, then export code or share a PNG, WebP or GIF.",
        "Keebart display designer with a selected key label beside a Sharp MiP lighthouse.",
    ),
    "contest": (
        "Winter Display Contest · Sharp MiP & OLED | Keebart",
        "Design an open-source Sharp MiP or OLED preset by 23 January 2027. "
        "Community votes decide who wins €700 in Keebart coupons, €350 per category.",
        "Keebart Winter Display Contest. Snowy peaks on Sharp MiP and a moonlit cabin on OLED. "
        "€700 in Keebart coupons.",
    ),
    "guide": (
        "How to Create a Keyboard Display Preset | Keebart",
        "Create and submit a display preset for a Keebart Corne, Sofle or Piantor. "
        "Follow the steps to fork the kit, test your design and open a pull request.",
        "Keebart creator guide with a C drawing example and a moonlit OLED display.",
    ),
}


def with_metadata(html, tool, path, preset=None):
    """Use a single canonical address per design, including the homepage alias."""
    title, description, alt = PAGES[tool]
    if preset is not None:
        title = f"{preset['name']} | Keebart Display Simulator"
        description = preset["description"]
    url = BASE + path
    image = BASE + f"og-{tool}.jpg"
    publisher = {"@type": "Organization", "name": "Keebart", "url": "https://www.keebart.com/"}
    website = {"@type": "WebSite", "@id": BASE + "#website", "name": SITE, "url": BASE}
    entity = {
        "name": title,
        "url": url,
        "description": description,
        "inLanguage": "en",
        "image": image,
        "publisher": publisher,
    }
    if tool == "contest":
        entity["@type"] = "WebPage"
    elif tool == "guide":
        entity.update({"@type": "TechArticle", "headline": title, "author": publisher})
    else:
        entity.update(
            {
                "@type": "WebApplication",
                "applicationCategory": (
                    "DesignApplication" if tool == "designer" else "UtilitiesApplication"
                ),
                "operatingSystem": "Any",
                "browserRequirements": (
                    "JavaScript" if tool == "designer" else "JavaScript and WebAssembly"
                ),
            }
        )
    data = {"@context": "https://schema.org", "@graph": [website, entity]}
    # Contributor strings also appear in a raw-text script element.
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    fields = {
        "description": description,
        "robots": "max-image-preview:large",
        "og:type": "article" if tool == "guide" else "website",
        "og:site_name": SITE,
        "og:locale": "en_US",
        "og:url": url,
        "og:title": title,
        "og:description": description,
        "og:image": image,
        "og:image:type": "image/jpeg",
        "og:image:width": "1200",
        "og:image:height": "630",
        "og:image:alt": alt,
        "twitter:card": "summary_large_image",
        "twitter:title": title,
        "twitter:description": description,
        "twitter:image": image,
        "twitter:image:alt": alt,
    }
    tags = [f"<title>{escape(title)}</title>", f'<link rel="canonical" href="{escape(url)}">']
    for key, value in fields.items():
        attr = "property" if key.startswith("og:") else "name"
        tags.append(f'<meta {attr}="{key}" content="{escape(value)}">')
    tags.append(f'<script type="application/ld+json">{encoded}</script>')
    start = html.index("<title>")
    end = html.index("</title>", start) + len("</title>")
    return html[:start] + "\n  ".join(tags) + html[end:]


def write_assets(folder, paths):
    for tool in PAGES:
        file = f"og-{tool}.jpg"
        shutil.copyfile(Path(__file__).parent / "preview/social" / file, folder / file)
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in paths:
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = BASE + path
    ET.indent(sitemap)
    ET.ElementTree(sitemap).write(folder / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    (folder / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {BASE}sitemap.xml\n", encoding="utf-8"
    )

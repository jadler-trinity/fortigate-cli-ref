#!/usr/bin/env python3
"""Fetch and parse Fortinet FortiOS CLI Reference documentation into structured JSON.

Usage:
    python fortios_parse_docs.py --version 7.6 --output-dir ~/.claude/fortios-data/
    python fortios_parse_docs.py --version 7.4 --output-dir ~/.claude/fortios-data/ --delay 1.0
"""
import argparse, json, re, sys, time
from datetime import datetime, timezone
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Install with: pip install requests beautifulsoup4 lxml")
    sys.exit(1)

BASE_URL = "https://docs.fortinet.com"
INDEX_URL_TEMPLATE = "/document/fortigate/{version}.0/cli-reference/"
SUPPORTED_VERSIONS = ["7.4", "7.6"]


def get_session():
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; FortiOS-CLI-Parser/1.0)"
    return s


def get_all_command_links(session, version):
    url = BASE_URL + INDEX_URL_TEMPLATE.format(version=version)
    print(f"Fetching index: {url}")
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    resolved_base = resp.url.rstrip("/").rsplit("/cli-reference", 1)[0] + "/cli-reference"
    soup = BeautifulSoup(resp.text, "lxml")
    pattern = re.compile(r"/document/fortigate/[\d.]+/cli-reference/(\d+)/(.+)")
    seen = {}
    for a in soup.find_all("a", href=True):
        m = pattern.match(a["href"])
        if m:
            slug = m.group(2)
            if slug not in seen:
                seen[slug] = BASE_URL + a["href"]
    print(f"Found {len(seen)} command pages")
    return seen, resolved_base


def parse_options_table(table):
    options = {}
    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if cells:
            opt = cells[0].get_text(strip=True)
            desc = cells[1].get_text(strip=True) if len(cells) > 1 else ""
            if opt:
                options[opt] = desc
    return options


def parse_main_param_table(table):
    params = {}
    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td", recursive=False) or row.find_all("td")
        if len(cells) < 2:
            continue
        param_name = cells[0].get_text(separator=" ", strip=True)
        if not param_name or param_name.lower() in ("parameter", "variable"):
            continue
        desc_cell = cells[1] if len(cells) > 1 else None
        param_type = cells[2].get_text(strip=True) if len(cells) > 2 else ""
        size = cells[3].get_text(strip=True) if len(cells) > 3 else ""
        default = cells[4].get_text(strip=True) if len(cells) > 4 else ""
        description = ""
        if desc_cell:
            direct = desc_cell.find(string=True, recursive=False)
            if direct is None:
                for child in desc_cell.children:
                    if getattr(child, "name", None) != "table":
                        ct = child.get_text(strip=True) if hasattr(child, "get_text") else str(child).strip()
                        if ct:
                            description = ct
                            break
            else:
                description = str(direct).strip()
        options = {}
        if desc_cell:
            for tbl in desc_cell.find_all("table"):
                if "Option" in [th.get_text(strip=True) for th in tbl.find_all("th")]:
                    options.update(parse_options_table(tbl))
        if len(cells) > 4:
            for tbl in cells[4].find_all("table"):
                if "Option" in [th.get_text(strip=True) for th in tbl.find_all("th")]:
                    options.update(parse_options_table(tbl))
        entry = {"description": description, "type": param_type}
        if size:
            entry["size"] = size
        if default:
            entry["default"] = default
        if options:
            entry["options"] = options
        params[param_name] = entry
    return params


def parse_command_page(session, url):
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    command_name = ""
    for tag in soup.find_all(["h1", "h2"]):
        text = tag.get_text(strip=True)
        if re.match(r"^(config|show|get|diagnose|execute|tree|alias)\b", text, re.IGNORECASE):
            command_name = text
            break
    if not command_name:
        title = soup.find("title")
        if title:
            command_name = title.get_text(strip=True).split("|")[0].strip()
    description = ""
    heading = soup.find(["h1", "h2"], string=re.compile(
        r"^(config|show|get|diagnose|execute|tree|alias)\b", re.IGNORECASE))
    if heading:
        nxt = heading.find_next_sibling()
        while nxt and nxt.name not in ("p", "table"):
            nxt = nxt.find_next_sibling()
        if nxt and nxt.name == "p":
            description = nxt.get_text(strip=True)
    parameters = {}
    for table in soup.find_all("table", class_=re.compile(r"FortinetTable")):
        hdrs = [th.get_text(strip=True) for th in table.find_all("th")]
        if "Parameter" in hdrs and "Type" in hdrs and "Default" in hdrs:
            parameters = parse_main_param_table(table)
            break
    return {"command": command_name, "description": description, "url": url, "parameters": parameters}


def main():
    parser = argparse.ArgumentParser(description="Parse Fortinet FortiOS CLI Reference docs into structured JSON")
    parser.add_argument("--version", required=True, choices=SUPPORTED_VERSIONS)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--delay", type=float, default=0.5)
    parser.add_argument("--limit", type=int, default=0, help="Parse only first N pages (for testing)")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).expanduser()
    output_dir.mkdir(parents=True, exist_ok=True)
    session = get_session()
    links, resolved_source = get_all_command_links(session, args.version)

    if args.limit:
        links = dict(list(links.items())[:args.limit])
        print(f"[test mode] Limiting to {args.limit} pages")

    commands, failed = {}, []
    total = len(links)
    for i, (slug, url) in enumerate(links.items(), 1):
        try:
            data = parse_command_page(session, url)
            commands[slug] = data
            print(f"[{i}/{total}] {slug} -- {len(data['parameters'])} params")
        except Exception as e:
            print(f"[{i}/{total}] {slug} -- ERROR: {e}")
            failed.append({"slug": slug, "url": url, "error": str(e)})
        if args.delay and i < total:
            time.sleep(args.delay)

    output = {
        "version": args.version,
        "source": resolved_source,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "total_commands": len(commands),
        "failed_count": len(failed),
        "commands": commands,
    }
    if failed:
        output["failed_pages"] = failed

    filename = f"fortios_commands_{args.version.replace('.', '_')}.json"
    output_file = output_dir / filename
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"\n{'='*60}")
    print(f"FortiOS {args.version} CLI Reference parse complete")
    print(f"  Commands parsed : {len(commands)}")
    print(f"  Failed pages    : {len(failed)}")
    print(f"  Output file     : {output_file}")
    print(f"  File size       : {output_file.stat().st_size / 1024:.1f} KB")
    if failed:
        print(f"\nFailed: {', '.join(f['slug'] for f in failed[:10])}")


if __name__ == "__main__":
    main()

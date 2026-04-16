#!/usr/bin/env python3
"""Retry failed pages from a fortios_commands_*.json and patch them in-place.

Usage:
    python fortios_retry_failed.py --input ~/.claude/fortios-data/fortios_commands_7_4.json
"""
import argparse, json, re, time
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Install with: pip install requests beautifulsoup4 lxml")
    raise SystemExit(1)


def get_session():
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; FortiOS-CLI-Parser/1.0)"
    return s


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
    resp = session.get(url, timeout=45)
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
    parser = argparse.ArgumentParser(description="Retry failed pages and patch into existing JSON")
    parser.add_argument("--input", required=True, help="Path to existing fortios_commands_*.json")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between retries in seconds (default: 2.0)")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser()
    print(f"Loading: {input_path}")
    with open(input_path, encoding="utf-8") as f:
        data = json.load(f)

    failed = data.get("failed_pages", [])
    if not failed:
        print("No failed pages found in this file.")
        return

    print(f"Found {len(failed)} failed pages to retry:")
    for p in failed:
        print(f"  {p['slug']} ({p['error'][:60]}...)")

    session = get_session()
    still_failed = []
    recovered = 0

    for p in failed:
        slug, url = p["slug"], p["url"]
        print(f"\nRetrying: {slug}")
        try:
            result = parse_command_page(session, url)
            data["commands"][slug] = result
            print(f"  OK -- {len(result['parameters'])} params")
            recovered += 1
        except Exception as e:
            print(f"  FAILED again: {e}")
            still_failed.append({"slug": slug, "url": url, "error": str(e)})
        time.sleep(args.delay)

    # Update the JSON in-place
    data["total_commands"] = len(data["commands"])
    data["failed_count"] = len(still_failed)
    if still_failed:
        data["failed_pages"] = still_failed
    else:
        data.pop("failed_pages", None)

    with open(input_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\n{'='*60}")
    print(f"Retry complete")
    print(f"  Recovered : {recovered}")
    print(f"  Still failed : {len(still_failed)}")
    print(f"  Total commands now : {data['total_commands']}")
    print(f"  File size : {input_path.stat().st_size / 1024:.1f} KB")
    if still_failed:
        print(f"  Still failing: {', '.join(f['slug'] for f in still_failed)}")


if __name__ == "__main__":
    main()

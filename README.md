# FortiGate CLI Reference

Authoritative FortiOS CLI command data for use with the `fortios-cli` Claude skill.
Data is sourced from Fortinet's official CLI Reference documentation (docs.fortinet.com).

## Contents

### data/
Structured JSON files containing every CLI command, parameter, type, default value,
and valid options for each FortiOS version.

| File | Version | Commands | Source |
|---|---|---|---|
| `fortios_commands_7_6.json` | FortiOS 7.6 | 631 | docs.fortinet.com |
| `fortios_commands_7_4.json` | FortiOS 7.4 | 598 | docs.fortinet.com |

### scripts/
Python scripts for maintaining the data files.

| Script | Purpose |
|---|---|
| `fortios_parse_docs.py` | Fetch and parse Fortinet CLI Reference docs into JSON |
| `fortios_retry_failed.py` | Retry failed pages and patch them into existing JSON |

## Usage with Claude

The `fortios-cli` Claude skill reads from this repo at query time. No local files needed.

## Refreshing the data

When Fortinet releases a new FortiOS minor version, refresh with:

```
python scripts/fortios_parse_docs.py --version 7.6 --output-dir data/
python scripts/fortios_retry_failed.py --input data/fortios_commands_7_6.json
```

Then commit and push:
```
git add data/fortios_commands_7_6.json
git commit -m "Refresh FortiOS 7.6 CLI reference data"
git push
```

## JSON Schema

Each file has the structure:
```json
{
  "version": "7.6",
  "source": "https://docs.fortinet.com/...",
  "fetched_at": "2026-04-15T...",
  "total_commands": 631,
  "commands": {
    "config-system-ntp": {
      "command": "config system ntp",
      "description": "...",
      "parameters": {
        "ntpsync": {
          "type": "option",
          "default": "disable",
          "options": {"enable": "...", "disable": "..."}
        }
      }
    }
  }
}
```

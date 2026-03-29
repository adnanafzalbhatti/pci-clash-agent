# PCI Clash Agent

An AI-powered LTE/5G network analysis tool that detects **PCI collisions** and **PCI confusion** across neighboring sectors, generates interactive maps, and suggests clean PCI replacements.

Built on [Claude](https://www.anthropic.com/claude) via the Anthropic API using a tool-calling agent loop.

---

## What It Does

| Feature | Description |
|---|---|
| **PCI Collision Detection** | Finds neighbor pairs sharing the same PCI on the same EARFCN |
| **PCI Confusion Detection** | Finds serving cells with multiple neighbors sharing the same PCI |
| **Interactive Map** | Generates a Folium HTML map with sector wedges, clickable highlights, and cell search |
| **Excel Export** | Exports all conflicts to `.xlsx` with one row per issue |
| **Vendor Breakdown** | Summarizes conflicts by vendor pair (e.g. Ericsson ↔ Nokia) |
| **PCI Fix Suggestions** | Recommends clean PCIs using a mod-3 + max-spread algorithm, then auto-verifies |
| **Fix Export** | Exports suggestions + remaining issues to a two-sheet Excel file |

---

## How It Works

The agent uses Claude as its reasoning engine. When you type a prompt, Claude decides which tools to call, in what order, and how to interpret the results. The tools are plain Python functions — no LangChain, no orchestration framework.

```
User prompt
    │
    ▼
Claude (claude-opus-4-5)
    │  decides which tool to call
    ▼
Tool (Python function)
    │  returns JSON result
    ▼
Claude
    │  interprets result, may call next tool
    ▼
Final response to user
```

Two interfaces are available:
- **`main.py`** — CLI loop, useful for scripting and testing
- **`api.py`** — FastAPI server with a browser UI and streaming responses

---

## Input File Formats

### `networkcsv.csv` — Cell inventory

| Column | Required | Description |
|---|---|---|
| `CellID` | ✅ | Unique cell identifier (e.g. `SITE001_A_1`) |
| `Latitude` | ✅ | Decimal degrees |
| `Longitude` | ✅ | Decimal degrees |
| `PCI` | ✅ | Physical Cell Identity (0–503) |
| `EARFCN` | ✅ | Downlink frequency channel number |
| `Azimuth` | ✅ | Sector pointing direction in degrees (0–359) |
| `Vendor` | optional | Equipment vendor (e.g. `Ericsson`, `Nokia`) |
| `Market` | optional | Region or market label |

Column names are case-insensitive and common aliases are auto-mapped (e.g. `lat`, `latitude`, `Lat` all work for `Latitude`).

### `cellrel.csv` — Neighbor relations

| Column | Required | Description |
|---|---|---|
| `SiteId` | ✅ | Source site identifier |
| `FunctionId` | ✅ | Network function ID |
| `SourceCellId` | ✅ | Source cell ID (must match `CellID` in networkcsv) |
| `EARFCN` | ✅ | Downlink frequency of the relation |
| `RelationId` | ✅ | Relation ID or target cell ID |
| `HandoverAllowed` | optional | Handover allowed flag |
| `Vendor` | optional | Source vendor |
| `Target_Cell` | optional | Direct target cell ID (preferred over resolving from relation ID) |
| `PCI` | optional | PCI of the target cell |

### `enbid.xlsx` — Basestation ID mapping (optional)

Used to resolve `RelationId` entries in the `310410-BASESTATIONID-CELLID` format.

| Column | Description |
|---|---|
| `SiteId` | Site name |
| `FunctionId` | Network function ID |
| `BasestationId` | Numeric basestation ID |

---

## Quickstart

### 1. Clone the repo

```bash
git clone https://github.com/YOUR_USERNAME/pci-clash-agent.git
cd pci-clash-agent
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set your API key

```bash
cp .env.example .env
# Edit .env and paste your Anthropic API key
```

Get an API key at [console.anthropic.com](https://console.anthropic.com).

### 4. Add your data

Drop your files into the `data/` folder:
```
data/
  networkcsv.csv   ← cell inventory
  cellrel.csv      ← neighbor relations
  enbid.xlsx       ← optional eNB ID map
```

Sample data is included so you can run the tool immediately without your own files.

### 5. Run

**CLI mode:**
```bash
python main.py
```

**Web UI mode:**
```bash
python api.py
# Opens http://localhost:8000 automatically
```

---

## Example Prompts

```
Analyze networkcsv.csv for PCI issues using cellrel.csv
Generate a collision map
Export an Excel report
Break down conflicts by vendor
Suggest PCI fixes
Export the fix suggestions to Excel
```

---

## Project Structure

```
pci-clash-agent/
├── main.py                   # CLI entry point
├── api.py                    # FastAPI web server
├── agent.py                  # Agent loop (tool-calling logic)
├── requirements.txt
├── .env.example
│
├── data/
│   ├── networkcsv.csv        # Cell inventory (sample data included)
│   ├── cellrel.csv           # Neighbor relations (sample data included)
│   └── enbid.xlsx            # eNB ID map (sample data included)
│
├── tools/
│   ├── __init__.py           # Tool dispatcher
│   ├── definitions.py        # Tool schemas (what Claude sees)
│   └── pci_analysis.py       # Tool implementations
│
├── static/
│   └── index.html            # Browser UI
│
└── outputs/                  # Generated maps and reports (gitignored)
```

---

## PCI Fix Algorithm

The `suggest_pci_fixes` tool uses a three-step approach:

1. **Build forbidden set** — for each colliding sector, collect all PCIs used by its neighbors on the same EARFCN. Any of these would create a new collision if assigned.

2. **Mod-3 filter** — prefer candidates whose `PCI % 3` value differs from all neighbors' mod-3 values. This avoids PSS (Primary Synchronization Signal) sequence reuse, which can cause detection issues even without a strict collision.

3. **Max-spread selection** — from the filtered candidates, pick the PCI that is furthest (in numeric distance) from all currently deployed PCIs on that EARFCN. This spreads assignments across the full 0–503 range.

After suggestions are generated, the tool applies them to a working copy of the data and re-runs full collision detection to verify the result. The original session data is never modified.

---

## Requirements

- Python 3.9+
- Anthropic API key ([console.anthropic.com](https://console.anthropic.com))

See `requirements.txt` for full dependency list.

---

## License

MIT

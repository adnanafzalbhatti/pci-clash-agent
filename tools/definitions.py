# tools/definitions.py
# This is your "skill file" — it describes your tools to Claude in plain language.
# Claude reads these descriptions and decides which tool to call based on the user's request.

TOOL_DEFINITIONS = [
    {
        "name": "analyze_lte_pci",
        "description": (
            "Analyzes an LTE network CSV file for PCI collisions and PCI confusion. "
            "A collision is when two neighboring sectors share the same PCI on the same frequency. "
            "A confusion is when a serving cell has multiple neighbors sharing the same PCI. "
            "Returns a summary of all issues found, including counts and the first few examples. "
            "Use this when the user asks about PCI problems, clashes, collisions, or confusion in LTE or 4G data."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "network_file": {
                    "type": "string",
                    "description": "Filename of the network CSV inside the data/ folder, e.g. 'networkcsv.csv'"
                },
                "relations_file": {
                    "type": "string",
                    "description": "Filename of the cell relations CSV inside the data/ folder, e.g. 'cellrel.csv'"
                },
                "enbid_file": {
                    "type": "string",
                    "description": "Optional. Filename of the eNB ID mapping CSV inside the data/ folder, e.g. 'enbid.csv'"
                }
            },
            "required": ["network_file", "relations_file"]
        }
    },
    {
        "name": "generate_map",
        "description": (
            "Generates an interactive HTML map visualizing PCI collisions or confusion. "
            "The map shows sector wedges colored by vendor, with lines connecting conflicting sectors. "
            "Must be called after analyze_lte_pci has already been run in the same session. "
            "Use this when the user asks to see a map, visualize the issues, or generate a visual output."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "map_type": {
                    "type": "string",
                    "enum": ["Collision", "Confusion"],
                    "description": "Which type of map to generate."
                },
                "output_filename": {
                    "type": "string",
                    "description": "Filename for the output HTML map, e.g. 'collision_map.html'. Saved in outputs/ folder."
                }
            },
            "required": ["map_type", "output_filename"]
        }
    },
    {
        "name": "export_excel_report",
        "description": (
            "Exports all found PCI issues to an Excel file (.xlsx) with one row per conflict. "
            "Columns include: Issue type, PCI value, EARFCN, distance in km, source cells, target cells, vendors. "
            "Must be called after analyze_lte_pci has already been run. "
            "Use this when the user asks for a report, Excel file, or wants to download/save the results."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "output_filename": {
                    "type": "string",
                    "description": "Filename for the Excel report, e.g. 'pci_report.xlsx'. Saved in outputs/ folder."
                }
            },
            "required": ["output_filename"]
        }
    },
    {
        "name": "summarize_by_vendor",
        "description": (
            "Breaks down PCI conflicts by vendor (e.g. Ericsson vs Nokia). "
            "Returns counts of collisions and confusion per vendor pair. "
            "Must be called after analyze_lte_pci has already been run."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": []
        }
    },
    {
        "name": "suggest_pci_fixes",
        "description": (
            "Analyzes all LTE PCI collisions found in the previous analysis and suggests "
            "clean replacement PCIs for the offending sectors. "
            "A suggested PCI is guaranteed not to be used by any of that sector's neighbors "
            "on the same EARFCN, so it will not introduce new collisions. "
            "After generating suggestions, automatically applies them and re-runs collision "
            "detection to verify the result — showing how many collisions were resolved "
            "and confirming no new ones were introduced. "
            "Must be called after analyze_lte_pci has already been run. "
            "Use this when the user asks for PCI recommendations, fix suggestions, "
            "remediation, or wants to resolve collisions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "max_fixes": {
                    "type": "integer",
                    "description": (
                        "Maximum number of sectors to suggest fixes for. "
                        "Defaults to all colliding sectors. "
                        "Set lower (e.g. 5) to preview a subset first."
                    )
                }
            },
            "required": []
        }
    },
    {
        "name": "export_pci_suggestions",
        "description": (
            "Exports the PCI fix suggestions to an Excel file with two sheets: "
            "Sheet 1 lists every sector with its current PCI and the suggested new PCI. "
            "Sheet 2 lists any collisions that remain after the fixes are applied. "
            "Must be called after suggest_pci_fixes has already been run. "
            "Use this when the user wants to download the fix recommendations, "
            "export suggestions to Excel, or save the remediation plan."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "output_filename": {
                    "type": "string",
                    "description": "Filename for the Excel report, e.g. 'pci_fix_suggestions.xlsx'. Saved in outputs/ folder."
                }
            },
            "required": ["output_filename"]
        }
    }
]

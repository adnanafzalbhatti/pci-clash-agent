# tools/__init__.py
import json
from tools.pci_analysis import (
    analyze_lte_pci,
    generate_map,
    export_excel_report,
    summarize_by_vendor,
    suggest_pci_fixes,
    export_pci_suggestions,
)

def execute_tool(tool_name: str, tool_input: dict) -> str:
    """
    Receives a tool name and its arguments from the agent loop.
    Calls the right function and returns the result as a JSON string.
    Claude reads this string and summarizes it for the user.
    """
    print(f"\n  ▶ Executing tool: {tool_name}")
    print(f"    Arguments: {tool_input}")

    if tool_name == "analyze_lte_pci":
        result = analyze_lte_pci(
            network_file=tool_input["network_file"],
            relations_file=tool_input["relations_file"],
            enbid_file=tool_input.get("enbid_file")
        )

    elif tool_name == "generate_map":
        result = generate_map(
            map_type=tool_input["map_type"],
            output_filename=tool_input["output_filename"]
        )

    elif tool_name == "export_excel_report":
        result = export_excel_report(
            output_filename=tool_input["output_filename"]
        )

    elif tool_name == "summarize_by_vendor":
        result = summarize_by_vendor()

    elif tool_name == "suggest_pci_fixes":
        result = suggest_pci_fixes(
            max_fixes=tool_input.get("max_fixes")
        )

    elif tool_name == "export_pci_suggestions":
        result = export_pci_suggestions(
            output_filename=tool_input["output_filename"]
        )

    else:
        result = {"error": f"Unknown tool: {tool_name}"}

    print(f"    Result: {result}")
    return json.dumps(result)

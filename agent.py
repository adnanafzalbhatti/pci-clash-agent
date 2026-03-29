# agent.py
import os
from dotenv import load_dotenv
load_dotenv()

import anthropic
from tools import execute_tool
from tools.definitions import TOOL_DEFINITIONS

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

SYSTEM_PROMPT = """You are a telecom network analysis assistant specializing in LTE and 5G PCI (Physical Cell Identity) management.

You help RF engineers identify PCI collisions (two neighboring sectors with the same PCI on the same frequency) 
and PCI confusion (a serving cell sees multiple neighbors with the same PCI).

When analyzing network data:
- Always confirm the files you are using before running analysis
- After analysis, proactively offer to generate a map and export an Excel report
- Explain results in plain English alongside the technical details
- If an error occurs, explain what likely went wrong and how to fix it

Data files are in the data/ folder. Output files go to the outputs/ folder.
"""

def run_agent(user_message: str):
    print(f"\n{'='*60}")
    print(f" You: {user_message}")
    print(f"{'='*60}")

    messages = [{"role": "user", "content": user_message}]

    while True:
        response = client.messages.create(
            model="claude-opus-4-5",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOL_DEFINITIONS,
            messages=messages
        )

        # Claude is done — print its final answer
        if response.stop_reason == "end_turn":
            print("\n Agent:")
            for block in response.content:
                if hasattr(block, "text"):
                    print(block.text)
            break

        # Claude wants to call one or more tools
        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})

            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result_str = execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_str
                    })

            messages.append({"role": "user", "content": tool_results})

        else:
            print(f"\n [Stopped: {response.stop_reason}]")
            for block in response.content:
                if hasattr(block, "text"):
                    print(block.text)
            break

# api.py
# Run with: python api.py
# Then open: http://localhost:8000

import os
from dotenv import load_dotenv
load_dotenv()

import json
import asyncio
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware

import anthropic
from tools import execute_tool
from tools.definitions import TOOL_DEFINITIONS

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")

client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

SYSTEM_PROMPT = """You are a telecom network analysis assistant specializing in LTE and 5G PCI (Physical Cell Identity) management.

You help RF engineers identify PCI collisions (two neighboring sectors with the same PCI on the same frequency)
and PCI confusion (a serving cell sees multiple neighbors with the same PCI).

When analyzing network data:
- Always confirm the files you are using before running analysis
- After analysis, proactively offer to generate a map and export an Excel report
- Explain results in plain English alongside the technical details
- If a map or Excel file is generated, mention the filename so the user can find it in the outputs/ folder
- If an error occurs, explain what likely went wrong and how to fix it

Data files are in the data/ folder. Output files go to the outputs/ folder.
Keep responses concise and clear."""


@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.get("/files")
def list_files():
    """Returns list of CSV files in the data/ folder."""
    try:
        files = [f for f in os.listdir("data") if f.endswith(".csv")]
        return {"files": files}
    except Exception:
        return {"files": []}


@app.post("/chat")
async def chat(request: Request):
    """
    Receives the full message history, runs the agent loop,
    and streams the response back token by token.
    """
    body = await request.json()
    messages = body.get("messages", [])

    async def run_agent_stream():
        agent_messages = messages.copy()

        while True:
            response = client.messages.create(
                model="claude-opus-4-5",
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOL_DEFINITIONS,
                messages=agent_messages
            )

            if response.stop_reason == "end_turn":
                # Stream the final text response word by word
                for block in response.content:
                    if hasattr(block, "text"):
                        words = block.text.split(" ")
                        for word in words:
                            chunk = {"type": "text", "content": word + " "}
                            yield f"data: {json.dumps(chunk)}\n\n"
                            await asyncio.sleep(0.02)  # creates typing effect
                yield "data: {\"type\": \"done\"}\n\n"
                break

            if response.stop_reason == "tool_use":
                agent_messages.append({"role": "assistant", "content": response.content})

                tool_results = []
                for block in response.content:
                    if block.type == "tool_use":
                        # Tell the UI which tool is being called
                        tool_event = {"type": "tool_call", "tool": block.name}
                        yield f"data: {json.dumps(tool_event)}\n\n"

                        result_str = execute_tool(block.name, block.input)
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result_str
                        })

                agent_messages.append({"role": "user", "content": tool_results})
            else:
                yield "data: {\"type\": \"done\"}\n\n"
                break

    return StreamingResponse(run_agent_stream(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading

    def open_browser():
        import time
        time.sleep(1)
        webbrowser.open("http://localhost:8000")

    threading.Thread(target=open_browser).start()
    print("\n PCI Agent is running!")
    print(" Opening browser at http://localhost:8000")
    print(" Press Ctrl+C to stop\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)

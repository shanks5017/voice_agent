import asyncio
from contextlib import asynccontextmanager
import json
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import VoiceDocumentAssistant
from .tools.functions import get_vscode_context, list_directory

# Global agent instance
assistant = VoiceDocumentAssistant()

# Global task reference
agent_task = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup queues before starting the agent
    assistant.web_event_queue = asyncio.Queue()
    assistant.web_text_queue = asyncio.Queue()
    
    # Do NOT auto-start the agent task here anymore
    
    yield
    
    # Clean up on shutdown
    assistant._signal_exit()
    global agent_task
    if agent_task and not agent_task.done():
        agent_task.cancel()

app = FastAPI(lifespan=lifespan)

# Mount static files
static_dir = os.path.join(os.path.dirname(__file__), "static")
if not os.path.exists(static_dir):
    os.makedirs(static_dir)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/", response_class=HTMLResponse)
async def get_index():
    with open(os.path.join(static_dir, "index.html"), "r", encoding="utf-8") as f:
        return f.read()

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            if assistant.web_event_queue:
                event = await assistant.web_event_queue.get()
                
                # Convert event to dict for JSON serialization
                event_data = {"type": event.type_t}
                
                if event.type_t == "audio_received":
                    event_data["message"] = f"Received {len(event.data)} bytes of audio"
                elif event.type_t == "start":
                    event_data["message"] = event.instructions
                elif event.type_t == "stop":
                    event_data["message"] = event.message
                elif event.type_t == "text_received":
                    event_data["message"] = event.text
                elif event.type_t == "tool_call":
                    event_data["message"] = f"Calling tool: {event.tool_name}"
                    event_data["args"] = event.tool_args
                elif event.type_t == "tool_call_result":
                    event_data["message"] = f"Result from {event.tool_name} received."
                    event_data["result"] = str(event.tool_result)[:500] + "..." if len(str(event.tool_result)) > 500 else str(event.tool_result)
                
                await websocket.send_json(event_data)
            else:
                await asyncio.sleep(1)
    except WebSocketDisconnect:
        print("Client disconnected")

class ChatRequest(BaseModel):
    text: str

@app.post("/api/chat")
async def send_chat(request: ChatRequest):
    if assistant.web_text_queue:
        await assistant.web_text_queue.put(request.text)
        return {"status": "success"}
    return {"status": "error", "message": "Queue not initialized"}

@app.post("/api/toggle-mic")
async def toggle_mic():
    # Toggle the boolean
    assistant.interface.mic_muted = not assistant.interface.mic_muted
    return {"muted": assistant.interface.mic_muted}

@app.post("/api/start")
async def start_session():
    global agent_task
    if agent_task and not agent_task.done():
        return {"status": "error", "message": "Session already running"}
    
    assistant._quitflag = False
    agent_task = asyncio.create_task(assistant.start())
    return {"status": "success"}

@app.post("/api/stop")
async def stop_session():
    global agent_task
    assistant._signal_exit()
    if agent_task and not agent_task.done():
        agent_task.cancel()
    return {"status": "success"}


@app.get("/api/context")
async def get_context():
    """Return the VS Code context (active file + all open tabs) for the sidebar."""
    try:
        raw = get_vscode_context()
        lines = raw.split('\n')
        active_file = None
        open_tabs = []
        recent = []
        section = None
        for line in lines:
            if line.startswith('Currently focused file'):
                active_file = line.split(': ', 1)[1].strip() if ': ' in line else None
            elif 'All open VS Code tabs' in line:
                section = 'tabs'
            elif 'Recently opened' in line and 'VS Code' in line:
                section = 'recent'
            elif 'Recently opened files (Windows' in line:
                section = None
            elif line.strip().startswith('- '):
                path = line.strip()[2:]
                if section == 'tabs':
                    open_tabs.append(path)
                elif section == 'recent':
                    recent.append(path)
        return JSONResponse({"active_file": active_file, "open_tabs": open_tabs, "recent": recent})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/browse")
async def browse_directory(path: str = ""):
    """List contents of a directory for the sidebar browser."""
    import os
    if not path:
        # Return drive roots
        drives = []
        for letter in 'CDEFGH':
            d = f"{letter}:\\\\"
            if os.path.exists(d):
                drives.append({"name": f"{letter}:\\", "path": d, "is_dir": True})
        return JSONResponse({"entries": drives, "path": ""})
    try:
        entries = []
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            is_dir = os.path.isdir(full)
            entries.append({"name": name, "path": full, "is_dir": is_dir})
        # Dirs first, then files
        entries.sort(key=lambda e: (not e['is_dir'], e['name'].lower()))
        return JSONResponse({"entries": entries[:200], "path": path})
    except PermissionError:
        return JSONResponse({"error": "Permission denied", "entries": [], "path": path})
    except Exception as e:
        return JSONResponse({"error": str(e), "entries": [], "path": path})


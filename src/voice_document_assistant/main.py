import threading
import uvicorn
import webview
import keyboard
import os
from dotenv import load_dotenv

load_dotenv()

def start_server():
    uvicorn.run("voice_document_assistant.server:app", host="127.0.0.1", port=8000, reload=False)

class WindowAPI:
    def close(self):
        os._exit(0)
            
    def minimize(self):
        if webview.windows:
            webview.windows[0].minimize()

class AppState:
    is_minimized = False

def toggle_minimize():
    if webview.windows:
        window = webview.windows[0]
        if AppState.is_minimized:
            window.restore()
            AppState.is_minimized = False
        else:
            window.minimize()
            AppState.is_minimized = True

def main() -> None:
    print("Starting Desktop App...")
    
    # Global hotkeys
    keyboard.add_hotkey('ctrl+q', lambda: os._exit(0))
    keyboard.add_hotkey('ctrl+m', toggle_minimize)
    
    # Start the server in a daemon thread
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()
    
    # Start the native window pointing to the server (smaller size)
    window = webview.create_window(
        "Voice Document Assistant", 
        "http://127.0.0.1:8000", 
        width=800, 
        height=600,
        transparent=True,
        frameless=True,
        on_top=True,
        js_api=WindowAPI()
    )
    webview.start()



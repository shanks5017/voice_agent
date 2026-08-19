import asyncio
import functools
import os
from typing import Any, Callable, cast

import aioconsole

from google.genai import Client
from google.genai.live import AsyncSession
from google.genai.types import (
    FunctionResponse,
    LiveConnectConfig,
    Modality,
    ThinkingConfig,
    ThinkingLevel,
    Tool,
)
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.pretty import Pretty

from .events import (
    AudioReceivedEvent,
    BaseEvent,
    StartEvent,
    StopEvent,
    TextReceivedEvent,
    ToolCallEvent,
    ToolCallResultEvent,
)
from .interface import AudioInterface
from .tools.definitions import (
    list_directory_function,
    parse_file_function,
    parse_folder_function,
    read_file_function,
    get_open_windows_function,
    search_filesystem_function,
    get_vscode_context_function,
)
from .tools.functions import (
    list_directory,
    parse_file,
    parse_folder,
    read_file,
    get_open_windows,
    search_filesystem,
    get_vscode_context,
)

SYSTEM_PROMPT = """
You are an intelligent OS-level assistant. Your job is to help the user analyze files and folders on their computer. You have deep access to their filesystem and VS Code editor state.

You have these tools:
- **get_vscode_context**: Get the EXACT paths of files currently open in VS Code + recently opened files. ALWAYS call this first when the user says "analyze this", "tell me about this", "what is this file", or anything referring to what they are currently looking at.
- **get_open_windows**: Get all open window titles. Use as a fallback if get_vscode_context doesn't help.
- **search_filesystem**: Search the entire hard drive for a file/folder by name.
- **read_file**: Read any text-based file at a known absolute path.
- **parse_file**: Extract text from PDFs, images, Office documents.
- **parse_folder**: Batch-parse all files in a folder.
- **list_directory**: List the files inside any directory.

## Rules — follow these strictly, no exceptions:
1. **Never hallucinate a file path.** You must only use paths you received from a tool result.
2. **When user says "this", "analyze this", or "tell me about this"** → immediately call `get_vscode_context`. The first file in the "Currently open files" list IS the file they mean. Use `read_file` or `parse_file` on that exact path.
3. **When user asks about a folder** → call `get_vscode_context`, look at the "Recently opened workspaces" list, then call `list_directory` on the relevant folder.
4. **Always confirm what file you are analyzing** at the start of your answer.
5. **Summarize clearly** after reading — do not dump raw content.
"""


@functools.lru_cache(maxsize=1)
def get_console() -> Console:
    return Console()


class VoiceDocumentAssistant:
    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
    ):
        self.model: str = os.getenv("GEMINI_LIVE_MODEL", "")
        if self.model == "":
            raise ValueError(
                "A model is required. Set it in the environment as `GEMINI_LIVE_MODEL`."
            )
        self._client: Client | None = None
        self.session: AsyncSession | None = None
        self._quitflag: bool = False
        self.interface: AudioInterface = AudioInterface()
        self.api_key: str | None = api_key
        self.web_event_queue: asyncio.Queue | None = None
        self.web_text_queue: asyncio.Queue | None = None
        self.fn_dict: dict[str, Callable[..., Any]] = {
            "parse_file": parse_file,
            "parse_folder": parse_folder,
            "read_file": read_file,
            "list_directory": list_directory,
            "get_open_windows": get_open_windows,
            "search_filesystem": search_filesystem,
            "get_vscode_context": get_vscode_context,
        }
        self.tools: list[Tool] = [
            Tool(
                function_declarations=[
                    list_directory_function,
                    parse_file_function,
                    parse_folder_function,
                    read_file_function,
                    get_open_windows_function,
                    search_filesystem_function,
                    get_vscode_context_function,
                ]
            )
        ]

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = Client(
                api_key=self.api_key,
                http_options={
                    "api_version": "v1beta",
                },
                project=os.getenv("GOOGLE_PROJECT"),
            )
        return self._client

    def _signal_exit(self):
        self._quitflag = True

    async def _start(self, session: AsyncSession) -> None:
        """
        Start the voice agent.
        """
        self.interface.start(session=session)

    async def send(self) -> None:
        """
        Send audio to the websocket underlying the voice agent.
        """
        if self.session is None:
            raise RuntimeError("session cannot be None")
        if self.interface.out_queue is None:
            raise RuntimeError("out_queue cannot be None")
        while True:
            msg = await self.interface.out_queue.get()
            await self.session.send_realtime_input(audio=msg)

    async def handle_text_input(self) -> None:
        """
        Handle text input from the user in the terminal.
        """
        if self.session is None:
            raise RuntimeError("session cannot be None")
        while not self._quitflag:
            try:
                # Use aioconsole to read input without blocking the asyncio loop
                text = await aioconsole.ainput("\n> ")
                if text and text.strip():
                    await self.session.send(input=text.strip(), end_of_turn=True)
            except (EOFError, KeyboardInterrupt, asyncio.CancelledError):
                break

    async def handle_web_text_input(self) -> None:
        """
        Handle text input from the web UI.
        """
        if self.session is None:
            return
        if self.web_text_queue is None:
            return
        while not self._quitflag:
            try:
                text = await self.web_text_queue.get()
                if text and text.strip():
                    await self.session.send(input=text.strip(), end_of_turn=True)
            except asyncio.CancelledError:
                break

    async def handle_message(self) -> Any:
        """
        Handle incoming message.

        Args:
            message (Any): incoming message (should be dict, but it is kept open also for other types).
            *args: Can take any positional argument.
            **kwargs: Can take any keyword argument.

        Returns:
            out (Any): This function can return any output.

        """
        if self.session is None:
            raise RuntimeError("session cannot be None")
        while True:
            turn = self.session.receive()
            async for response in turn:
                if response.server_content:
                    if data := response.data:
                        await self.interface.receive(data=data)
                        self.event_callback(
                            AudioReceivedEvent(type_t="audio_received", data=data)
                        )
                        continue
                    if text := response.text:
                        self.event_callback(
                            TextReceivedEvent(type_t="text_received", text=text)
                        )
                elif tool_call := response.tool_call:
                    if tool_call.function_calls is None:
                        raise RuntimeError(
                            "No function calls, but a tool call was returned"
                        )
                    function_responses: list[FunctionResponse] = []
                    for fn_call in tool_call.function_calls:
                        if fn_call.name is None:
                            raise RuntimeError(
                                "Function call does not have a name for the called function"
                            )
                        args = fn_call.args or {}
                        self.event_callback(
                            ToolCallEvent(
                                type_t="tool_call",
                                tool_name=fn_call.name,
                                tool_args=fn_call.args or {},
                            )
                        )
                        result = self.fn_dict[fn_call.name](**args)
                        self.event_callback(
                            ToolCallResultEvent(
                                type_t="tool_call_result",
                                tool_name=fn_call.name,
                                tool_result=result,
                            )
                        )
                        function_responses.append(
                            FunctionResponse(
                                response={"result": result},
                                id=fn_call.id,
                                name=fn_call.name,
                            )
                        )
                    await self.session.send_tool_response(
                        function_responses=function_responses
                    )
            if self.interface.audio_in_queue is None:
                raise RuntimeError("audio_in_queue cannot be None")
            while not self.interface.audio_in_queue.empty():
                await self.interrupt()

    async def start(self):
        try:
            async with (
                self.client.aio.live.connect(
                    model=self.model,
                    config=LiveConnectConfig(
                        response_modalities=[Modality.AUDIO],
                        tools=self.tools,  # type: ignore
                        thinking_config=ThinkingConfig(
                            thinking_level=ThinkingLevel.MEDIUM
                        ),
                        system_instruction=SYSTEM_PROMPT,
                    ),
                ) as session,
                asyncio.TaskGroup() as tg,
            ):
                self.session = session
                await self._start(session=session)

                tg.create_task(self.send())
                tg.create_task(self.handle_text_input())
                tg.create_task(self.handle_web_text_input())
                tg.create_task(self.interface._microphone_callback())
                tg.create_task(self.handle_message())
                tg.create_task(self.interface.output())

                self.event_callback(
                    StartEvent(
                        type_t="start",
                        instructions="The agent is **ready for the conversation**\n\nSpeak naturally or type a message at the prompt.\nPress `CTRL+C` to close the conversation at any time",
                    )
                )

        except asyncio.CancelledError:
            self.event_callback(
                StopEvent(type_t="stop", message="Session has been closed by the user")
            )
            pass
        except ExceptionGroup as e:
            print("Crash Details:", repr(e))
            self.event_callback(
                StopEvent(type_t="stop", message="Session has been closed by the user")
            )
            await self.stop()

    def event_callback(self, event: BaseEvent) -> None:
        if self.web_event_queue:
            self.web_event_queue.put_nowait(event)
            
        console = get_console()
        if event.type_t == "audio_received":
            event = cast(AudioReceivedEvent, event)
            console.print(
                Panel(
                    Markdown(f"Received {len(event.data)} bytes of audio"),
                    title="Audio Received",
                    title_align="left",
                )
            )
        elif event.type_t == "start":
            event = cast(StartEvent, event)
            console.print(
                Panel(
                    Markdown(event.instructions),
                    title="Welcome!",
                    title_align="left",
                    border_style="green",
                )
            )
        elif event.type_t == "stop":
            event = cast(StopEvent, event)
            console.print()
            console.print(
                Panel(
                    Markdown(event.message),
                    title="See you soon!",
                    title_align="left",
                    border_style="magenta",
                )
            )
        elif event.type_t == "text_received":
            event = cast(TextReceivedEvent, event)
            console.print(
                Panel(
                    Markdown(event.text),
                    title="Agent Message",
                    title_align="left",
                    border_style="yellow",
                )
            )
        elif event.type_t == "tool_call":
            event = cast(ToolCallEvent, event)
            console.print(
                Panel(
                    Pretty(event.tool_args),
                    title=f"Calling Tool {event.tool_name}",
                    title_align="left",
                    border_style="red",
                )
            )
        elif event.type_t == "tool_call_result":
            event = cast(ToolCallResultEvent, event)
            if isinstance(event.tool_result, str):
                event.tool_result = event.tool_result[:200] + "\n\nCONTINUES...\n"
            message = (
                f"Result (text might be truncated):\n\n```\n{event.tool_result}\n```\n"
            )
            console.print(
                Panel(
                    Pretty(message),
                    title=f"Result for tool {event.tool_name}",
                    title_align="left",
                    border_style="yellow",
                )
            )

    async def interrupt(self) -> None:
        """
        Interrupt the input/output audio flow.

        Args:
            None
        Returns:
            out (None): This function does not return anything.

        """
        self.interface.interrupt()

    async def stop(self) -> None:
        """
        Stop the conversation with the voice agent.

        Args:
            None
        Returns:
            out (None): This function does not return anything.

        """
        self.interface.stop()

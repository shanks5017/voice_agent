from google.genai.types import FunctionDeclaration, Schema, Type

parse_file_function = FunctionDeclaration(
    description="Parse an unstructured file (PDF, Office documents, image) into text (or a structured JSON representation).",
    name="parse_file",
    parameters=Schema(
        properties={
            "file_path": Schema(
                type=Type.STRING, description="Path of the unstructured file to parse"
            ),
            "return_json": Schema(
                type=Type.BOOLEAN,
                description="Output the result as a JSON array of pages with bounding boxes. Defaults to False.",
            ),
        },
        type=Type.OBJECT,
        required=["file_path"],
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="Either the parsed text of the file (if return_json = False) or the serialized JSON array of pages with bounding boxes (if return_json = True)",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

parse_folder_function = FunctionDeclaration(
    name="parse_folder",
    description="Parse all the unstructured files (PDF, Office documents, image - optionally filtering them by extension) contained within an input folder, and save them as text files to an output folder.",
    parameters=Schema(
        properties={
            "input_folder": Schema(
                type=Type.STRING,
                description="Path to the folder containing the files to be parsed.",
            ),
            "output_folder": Schema(
                type=Type.STRING,
                description="Path to the folder where the parsed text files should be saved.",
            ),
            "extension_filter": Schema(
                type=Type.STRING,
                description="Filter to parse only a specific file extension (e.g. '.pdf' or '.docx'). Optional (all supported files will be parsed).",
            ),
        },
        required=["input_folder", "output_folder"],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="The list of parsed text files.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

read_file_function = FunctionDeclaration(
    name="read_file",
    description="Read a text-based file. Especially useful to read files that were output by the `parse_folder` tool.",
    parameters=Schema(
        properties={
            "file_path": Schema(
                type=Type.STRING, description="Path of the text-based file to read."
            )
        },
        required=["file_path"],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="The content of the file.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

list_directory_function = FunctionDeclaration(
    name="list_directory",
    description="List the files inside a specific directory. Defaults to the current working directory if no path is provided. Searches up to a depth of 2.",
    parameters=Schema(
        properties={
            "folder_path": Schema(
                type=Type.STRING, description="The absolute path of the folder to explore (e.g. 'C:\\Users\\Username\\Desktop'). Optional."
            )
        },
        required=[],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="A list of files contained in the folder.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

get_open_windows_function = FunctionDeclaration(
    name="get_open_windows",
    description="Get a list of the titles of all open windows on the user's computer. Use this to deduce which file or folder the user is currently looking at in their IDE or File Explorer when they say 'Analyze this' or 'What am I looking at'.",
    parameters=Schema(
        properties={},
        required=[],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="A list of window titles.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

search_filesystem_function = FunctionDeclaration(
    name="search_filesystem",
    description="Searches the local filesystem for a file or folder by its exact name. Returns up to 5 absolute paths. This is highly useful for locating a file whose name you extracted from a window title.",
    parameters=Schema(
        properties={
            "name": Schema(
                type=Type.STRING,
                description="The exact name of the file or folder to search for (e.g. 'test_key.py' or 'college_project').",
            ),
        },
        required=["name"],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="A list of matches with their absolute paths.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

get_vscode_context_function = FunctionDeclaration(
    name="get_vscode_context",
    description="Get the EXACT absolute paths of all files currently open as tabs in VS Code, plus recently opened workspaces and Windows recent files. Call this FIRST whenever the user says 'this file', 'analyze this', 'tell me about this', or refers to what they are currently looking at. This is more accurate than get_open_windows.",
    parameters=Schema(
        properties={},
        required=[],
        type=Type.OBJECT,
    ),
    response=Schema(
        properties={
            "result": Schema(
                description="Open and recently opened file paths.",
                type=Type.STRING,
            )
        },
        required=["result"],
        type=Type.OBJECT,
    ),
)

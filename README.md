# Model text editor

A Tkinter text editor that continues your writing with a local GGUF
language model, through `llama-cpp-python`. Press Tab for one completion,
or start a loop that keeps streaming text in until you stop it.

```console
pip install -r requirements.txt
python editor.py path/to/model.gguf
```

With no argument it loads `Ornith-1.5-9B-Q5_K_M.gguf` from the current
folder. On Windows, `start.bat` does the same.

## Documentation

[How the editor works](docs/how-it-works.md) explains the threads, the
Tab and loop autocompletion, and the known issues, with diagrams. It is
also published as a styled page: `docs/how-it-works.html`.

Made 100% by AI.

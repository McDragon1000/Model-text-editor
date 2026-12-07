<!-- eyebrow: Model text editor · Docs · How it works -->
# How the editor works

> [!STATUS]
> - info: one file · `editor.py`, 637 lines
> - info: Tkinter UI · `llama-cpp-python` model
> - info: no tests yet

`editor.py` is a Tkinter text editor that continues your writing with a local GGUF language model. Press Tab once for one completion, or start a loop that keeps streaming text into the page until you stop it.

> [!KEY]
> The UI thread never calls the model. Every model call runs on its own thread, and every result comes back to the UI thread through `root.after(0, …)`.

## Using it

Install the one dependency, then start the editor with the path to a `.gguf` file:

```console title="Run"
pip install -r requirements.txt
python editor.py path/to/model.gguf
```

- If the argument is a **folder**, the editor loads `model.gguf` inside it.
- With **no argument**, it loads `Ornith-1.5-9B-Q5_K_M.gguf` from the current folder.
- On Windows, `start.bat` runs `py editor.py` with no argument.

The window opens at once; the model loads in the background. The label on the right of the toolbar shows "Loading…", then "Model ready (GGUF)" or the error.

| Key or control | What it does |
| --- | --- |
| F2, or Mode menu | Switch between Basic and Edit mode |
| Tab (Edit mode) | Insert one completion at the cursor |
| Autocomplete button | Same as Tab |
| Start Loop / Stop Loop | Keep completing until stopped |
| Tokens slider | Longest completion, 1 to 3000 tokens (default 12) |
| Ctrl+N, O, S, Shift+S | New, open, save, save as (`.txt`) |
| Ctrl+Z, Ctrl+Y | Undo, redo |
| Ctrl+Q | Stop the loop and quit |

In Basic mode, Tab inserts a tab character and the AI controls are disabled. Edit mode tints the page light blue. New text from the model is highlighted green for two seconds.

## Terms

| Term | Meaning |
| --- | --- |
| GGUF | The single-file model format used by llama.cpp. The file holds the weights and the tokenizer. |
| `Llama` | The `llama-cpp-python` class that loads a GGUF file. Calling it with a prompt returns the continuation. |
| UI thread | The thread that runs `root.mainloop()`. Only it may safely touch Tk widgets. |
| `root.after(ms, fn)` | Asks Tk to run `fn` on the UI thread after `ms` milliseconds. With 0, it runs on the next pass of the event loop. This is how other threads hand work to the UI. |
| `root.after_cancel(id)` | Cancels a callback that `after` scheduled and has not run yet. |
| daemon thread | A `threading.Thread(daemon=True)`: it never keeps the program alive. When the window closes, it is killed. |
| stream | With `stream=True`, the model call returns an iterator of chunks, one or a few tokens each, as they are generated. |
| `tk.INSERT` | The text cursor's position in the `Text` widget. |
| mark | A named position in the text that moves as text is inserted, like `stream_start`. |
| tag | A named style over a range of text. `completion` paints the new text green. |
| `max_tokens` | The most tokens one call may generate: the slider value, in `self.amount`. |

## How it works

### The pieces

All the code is one class, `AITextEditor`, plus `main()`. Fig. 1 shows who calls what and the state they share.

![Two entry points into the model, Tab and the loop, share one `Llama` instance and a pair of flags.](figures/code-map.svg)

| Method | What it does |
| --- | --- |
| `main()` | *UI.* Pick the model path, create the window and the editor, run `mainloop()` |
| `setup_ui()` | *UI.* Menus, toolbar, text area, status bar, key bindings |
| `load_model_async()` | *loader.* Build `self.llm`, then enable the loop button |
| `set_mode()` | *UI.* Enable or disable the AI controls, stop the loop in Basic mode |
| `autocomplete()` | *UI, then worker.* One completion for Tab and the button |
| loop methods | *UI, then stream.* The repeating, streamed completion |
| `update_…_status()` | *any.* Change a status label through `root.after(0, …)` |
| `update_counts()` | *UI.* Characters, words and lines in the status bar |

### Startup: the model loads beside the UI

Loading a 9B model takes seconds to minutes, so `__init__` builds the UI first and then starts a loader thread. You can type, open and save files while it runs.

![The window is usable while the model loads; Edit mode only works after `model_loaded` turns `True`.](figures/model-load.svg)

```pseudo title="Loader thread · load()"
load():
    if file missing → raise FileNotFoundError
    self.llm = Llama(model_path, …)
    self.model_loaded = True
    after(0): status "Model ready"
    after(0): enable Start Loop if Edit mode
```

The model settings are fixed in `load_model_async()`:

| Setting | Value | Effect |
| --- | --- | --- |
| `n_ctx` | 16384 | Longest prompt plus completion, in tokens |
| `n_batch` | 512 | Prompt tokens processed per step |
| `n_gpu_layers` | 14 | Layers offloaded to the GPU; the rest run on the CPU |
| `n_threads` | `os.cpu_count()` | CPU threads (4 if unknown) |
| `flash_attn` | `True` | Faster attention, where the build supports it |

If loading fails, `model_loaded` stays `False`, the status shows "Model failed" with the first 30 characters of the error, and the full message goes to the console.

### Modes

`set_mode()` is the only place that changes `self.mode`. Edit mode enables the Autocomplete button, and the Start Loop button once the model is ready. Basic mode disables both and calls `stop_loop_autocomplete()`, so leaving Edit mode always ends the loop.

`on_tab_key()` only takes over Tab in Edit mode, with the model loaded and nothing generating. It then returns `"break"` so Tk doesn't also insert a tab. Otherwise it returns `None` and Tab works normally.

### One completion with Tab

The whole document is the prompt. The answer comes back in one piece and is inserted at the cursor.

![Tab sends the whole buffer to the model on a worker thread; only the final insert runs on the UI thread.](figures/tab-pipeline.svg)

```pseudo title="UI thread · autocomplete()"
autocomplete():
    if not loaded OR generating → return
    text = whole buffer, stripped
    start thread generate()
```

```pseudo title="Worker thread · generate()"
generate():
    is_generating = True
    completion = generate_completion(text)
    after(0): insert_completion(completion)
    finally:
        is_generating = False
        after(0): re-enable the button
        after(3000): clear the status
        if loop on → schedule a loop step
```

`generate_completion()` calls the model with `stream=True` but joins the chunks before returning, so nothing appears until the whole completion is done. It returns `""` on any error. `insert_completion()` inserts at `tk.INSERT`, tags the new text `completion`, and removes the tag 2 seconds later.

The sampling settings are the same for Tab and the loop:

| Parameter | Value |
| --- | --- |
| `max_tokens` | slider value |
| `temperature` | 0.7 |
| `top_p` | 0.9 |
| `top_k` | 20 |
| `repeat_penalty` | 1.05 |
| `stop` | `None`: runs to `max_tokens` |

### The loop: streamed, one cycle after another

The loop repeats a cycle: send the whole buffer, stream the answer into the page token by token, then start again from the new buffer. Each cycle has its own short-lived thread.

![One loop cycle. The stream thread never touches the widget: every token is handed to the UI thread with `root.after(0, …)`, so typing stays responsive.](figures/loop-cycle.svg)

Starting the loop sets `loop_autocomplete_enabled` and schedules the first cycle 100 ms later. A scheduled cycle runs `_run_loop_autocomplete()`:

```pseudo title="UI thread · _run_loop_autocomplete()"
_run_loop_autocomplete():
    if loop off → return
    if not Edit mode OR not loaded:
        stop the loop, return
    if generating → try again in 250 ms
    text = whole buffer
    if text is blank:
        stop the loop, return
    _start_stream_loop_step(text)
```

```pseudo title="UI thread · _start_stream_loop_step()"
_start_stream_loop_step(text):
    is_generating = True
    disable the Autocomplete button
    mark stream_start at the cursor
    start thread _stream_worker(text)
```

`stream_start` has left gravity: text inserted at the mark goes after it, so the mark stays at the start of this cycle's text and the green tag can span from it to the cursor.

```pseudo title="Stream thread · _stream_worker()"
_stream_worker(text):
    for chunk in llm(text, stream=True):
        if loop off → break
        after(0): _append_stream_piece(piece)
    on error: status "Error", print it
    finally:
        after(0): _finish_stream_loop_step
```

```pseudo title="UI thread · _finish_stream_loop_step()"
_finish_stream_loop_step():
    is_generating = False
    re-enable the button (Edit mode only)
    after(2000): clear the green tag
    if loop on → schedule next cycle, 0 ms
```

`_append_stream_piece()` inserts the piece at `tk.INSERT`, extends the `completion` tag from `stream_start` to the cursor, and updates the counts.

## What breaks if you skip a piece

| Design rule | What goes wrong without it |
| --- | --- |
| Load the model on a thread | The window wouldn't appear until the model finished loading. |
| Call the model on a thread, never the UI thread | The window freezes for the whole generation: no typing, no Stop button, no repaint. |
| Touch widgets only through `root.after(0, …)` | Tk isn't thread-safe; widget calls from another thread can corrupt its state or crash. |
| Check `is_generating` before each call | Two calls could use the one `self.llm` at once, which `llama-cpp-python` doesn't support. |
| Check the loop flag inside the token loop | Stop would only take effect after the whole cycle, up to `max_tokens` tokens later. |
| Mark `stream_start` with left gravity | The highlight wouldn't know where this cycle's text began. |
| Keep the `after()` id in `loop_after_id` | Stop couldn't cancel a cycle that was already scheduled, and one more cycle would run. |
| Daemon threads | Closing the window mid-generation would leave the process running. |

## Stopping the loop

Stop Loop, switching to Basic mode, and Ctrl+Q all call `stop_loop_autocomplete()`. It clears the flag, cancels a scheduled cycle if there is one, and resets the button text. It can't interrupt the model call in progress: the stream thread sees the flag only when the next chunk arrives.

![Stop takes effect at the next chunk, not at the click. The finish step still runs, sees the flag off, and schedules nothing.](figures/loop-stop.svg)

The loop also stops by itself when:

- the buffer is empty or only whitespace ("Type some text to start the loop"),
- the mode is no longer Edit, or the model isn't loaded.

A model error during streaming doesn't stop the loop: the cycle ends, and the next one starts at once.

## Reference: files, limits and known issues

### Files

| File | Contents |
| --- | --- |
| `editor.py` | The whole application |
| `requirements.txt` | `llama-cpp-python` |
| `start.bat` | Windows launcher: `py editor.py`, then `pause` |
| `docs/how-it-works.md` | This page; figures in `docs/figures/` |

To rebuild this page after editing it or a figure's `.json`:

```console title="Rebuild the docs"
python3 .claude/skills/blueprint-notes/\
scripts/render_page.py \
docs/how-it-works.md \
-o docs/how-it-works.html
```

### File and edit operations

- Open and Save As use `.txt` by default and read and write UTF-8.
- Save writes the whole buffer and shows a "Saved" dialog every time.
- Undo is unlimited (`maxundo=-1`). Model output goes into the undo history like typing.
- The status bar counts characters, words (split on whitespace) and lines after every key release and every insert.
- The window icon is `icon.ico` if it exists; if not, it is skipped silently.

### Known issues

Found while writing this page; none is fixed yet.

- **Prompt and cursor can disagree.** The prompt is always the whole buffer, but the text is inserted at the cursor. With the cursor mid-document, the model continues the end of the document and its text lands in the middle.
- **Moving the cursor during a stream** sends the remaining tokens to the new cursor position, and the green tag can cover your own text between `stream_start` and there.
- **Tab path sets `is_generating` late.** `autocomplete()` sets the flag inside the worker thread, so two quick Tab presses can start two calls on the same `Llama` before either sets it.
- **Tab path touches a widget off the UI thread.** `generate()` calls `autocomplete_button.config(…)` directly, which breaks the "widgets only through `after`" rule.
- **Unsaved text is lost without warning.** `confirm_save_changes()` always returns `True`, so New, Open and Quit never ask.
- **Long documents fail.** A prompt plus completion over 16384 tokens is an error; the status shows only its first 30 characters.
- **Highlight timers overlap.** Each 2-second clear removes every `completion` tag, including newer text from the next cycle.
- **Closing the window** with the title-bar button skips `exit_app()`; the daemon threads are killed with the process.
- `generate_completion()` keeps an old, commented-out version of the call inside a string literal.

### Not covered here

There are no tests. The page doesn't cover how `llama-cpp-python` itself samples tokens or offloads layers.

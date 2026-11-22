#!/usr/bin/env python3
"""
GUI Paragraph Editor with AI Autocompletion (GGUF Version)
A modern text editor with two modes:
- Basic Mode: Regular text editing
- Edit Mode: AI-powered autocompletion with Tab key (powered by llama-cpp-python)
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from llama_cpp import Llama
import os
import sys
import threading


class AITextEditor:
    def __init__(self, root, model_path=None):
        self.root = root
        self.root.title("AI Paragraph Editor (GGUF)")
        self.root.geometry("900x700")

        # Model variables
        if model_path and os.path.isdir(model_path):
            self.model_path = os.path.join(model_path, "model.gguf")
        else:
            self.model_path = model_path or "model.gguf"
            
        self.llm = None
        self.model_loaded = False
        self.amount = 12  # Number of tokens to generate, updated by slider

        # Editor state
        self.mode = "basic"  # basic or edit
        self.current_file = None
        self.is_generating = False
        self.loop_autocomplete_enabled = False
        self.loop_after_id = None
        
        # Setup UI
        self.setup_ui()

        # Load model in background
        self.load_model_async()
    
    def update_label(self, value):
        self.amount = int(float(value))
    def toggle_loop_autocomplete(self):
        """Start or stop repeated AI autocompletion."""
        if self.loop_autocomplete_enabled:
            self.stop_loop_autocomplete()
            return

        if self.mode != "edit" or not self.model_loaded:
            return

        self.loop_autocomplete_enabled = True
        self.loop_button.config(text="■ Stop Loop")
        self.update_gen_status("Loop autocomplete enabled", "blue")
        self._schedule_loop_autocomplete(100)

    def stop_loop_autocomplete(self):
        """Stop repeated autocompletion and cancel any pending callback."""
        self.loop_autocomplete_enabled = False

        if self.loop_after_id is not None:
            self.root.after_cancel(self.loop_after_id)
            self.loop_after_id = None

        if hasattr(self, "loop_button"):
            self.loop_button.config(text="▶ Start Loop")

    def _schedule_loop_autocomplete(self, delay_ms=500):
        if self.loop_autocomplete_enabled:
            self.loop_after_id = self.root.after(
                delay_ms, self._run_loop_autocomplete
            )

    def _run_loop_autocomplete(self):
        self.loop_after_id = None

        if not self.loop_autocomplete_enabled:
            return

        if self.mode != "edit" or not self.model_loaded:
            self.stop_loop_autocomplete()
            return

        # Wait until the previous generation has finished.
        if self.is_generating:
            self._schedule_loop_autocomplete(250)
            return

        # Stop if the editor contains no text to continue from.
        text = self.text_editor.get("1.0", "end-1c")
        if not text.strip():
            self.stop_loop_autocomplete()
            self.update_gen_status("Type some text to start the loop", "orange")
            return

        self._start_stream_loop_step(text)

    def _start_stream_loop_step(self, text):
        """Start one streamed loop cycle. Tokens appear in the editor as they are generated."""
        self.is_generating = True
        self.autocomplete_button.config(state=tk.DISABLED)
        self.text_editor.mark_set("stream_start", tk.INSERT)
        self.text_editor.mark_gravity("stream_start", tk.LEFT)

        thread = threading.Thread(target=self._stream_worker, args=(text,), daemon=True)
        thread.start()

    def _stream_worker(self, text):
        """Runs in a background thread: forwards each streamed token to the UI thread."""
        self.update_gen_status("🔁 Loop: streaming...", "blue")
        try:
            stream = self.llm(
                text,
                max_tokens=self.amount,
                temperature=0.7,
                top_p=0.9,
                top_k=20,
                repeat_penalty=1.05,
                stop=None,
                stream=True
            )
            for chunk in stream:
                if not self.loop_autocomplete_enabled:
                    break  # User stopped the loop; abandon the stream.
                piece = chunk["choices"][0]["text"]
                if piece:
                    self.root.after(0, lambda p=piece: self._append_stream_piece(p))
        except Exception as e:
            self.update_gen_status(f"✗ Error: {str(e)[:30]}", "red")
            print(f"Loop streaming error: {str(e)}")
        finally:
            self.root.after(0, self._finish_stream_loop_step)

    def _append_stream_piece(self, piece):
        """Runs on the UI thread: insert one streamed token at the cursor."""
        self.text_editor.insert(tk.INSERT, piece)
        self.text_editor.tag_add("completion", "stream_start", tk.INSERT)
        self.text_editor.tag_config("completion", background="#90EE90")
        self.update_counts()

    def _finish_stream_loop_step(self):
        """Runs on the UI thread after a streamed cycle ends; schedules the next one."""
        self.is_generating = False
        self.autocomplete_button.config(state=tk.NORMAL if self.mode == "edit" else tk.DISABLED)
        self.root.after(2000, lambda: self.text_editor.tag_remove("completion", "1.0", tk.END))

        if self.loop_autocomplete_enabled:
            self._schedule_loop_autocomplete(0)

    def setup_ui(self):
        """Setup the user interface"""
        # Menu bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="New", command=self.new_file, accelerator="Ctrl+N")
        file_menu.add_command(label="Open...", command=self.open_file, accelerator="Ctrl+O")
        file_menu.add_command(label="Save", command=self.save_file, accelerator="Ctrl+S")
        file_menu.add_command(label="Save As...", command=self.save_file_as, accelerator="Ctrl+Shift+S")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.exit_app, accelerator="Ctrl+Q")

        # Edit menu
        edit_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Edit", menu=edit_menu)
        edit_menu.add_command(label="Undo", command=self.undo, accelerator="Ctrl+Z")
        edit_menu.add_command(label="Redo", command=self.redo, accelerator="Ctrl+Y")
        edit_menu.add_separator()
        edit_menu.add_command(label="Cut", command=self.cut, accelerator="Ctrl+X")
        edit_menu.add_command(label="Copy", command=self.copy, accelerator="Ctrl+C")
        edit_menu.add_command(label="Paste", command=self.paste, accelerator="Ctrl+V")

        # Mode menu
        mode_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Mode", menu=mode_menu)
        mode_menu.add_command(label="Toggle Mode", command=self.toggle_mode, accelerator="F2")
        mode_menu.add_separator()
        mode_menu.add_command(label="Basic Mode", command=lambda: self.set_mode("basic"))
        mode_menu.add_command(label="Edit Mode (AI)", command=lambda: self.set_mode("edit"))

        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="How to Use", command=self.show_help)
        help_menu.add_command(label="About", command=self.show_about)

        # Toolbar frame
        toolbar = ttk.Frame(self.root, padding="5")
        toolbar.pack(side=tk.TOP, fill=tk.X)

        # Mode toggle button
        self.mode_button = ttk.Button(
            toolbar,
            text="⚡ Switch to Edit Mode",
            command=self.toggle_mode,
            width=20
        )
        self.mode_button.pack(side=tk.LEFT, padx=5)

        # Autocomplete button
        self.autocomplete_button = ttk.Button(
            toolbar,
            text="🤖 Autocomplete (Tab)",
            command=self.manual_autocomplete,
            state=tk.DISABLED
        )
        self.autocomplete_button.pack(side=tk.LEFT, padx=5)
        
        self.loop_button = ttk.Button(
            toolbar,
            text="▶ Start Loop",
            command=self.toggle_loop_autocomplete,
            state=tk.DISABLED
        )
        self.loop_button.pack(side=tk.LEFT, padx=5)
        
        # Length / Amount slider
        slider_frame = ttk.Frame(toolbar)
        slider_frame.pack(side=tk.LEFT, padx=10)
        ttk.Label(slider_frame, text="Tokens:").pack(side=tk.LEFT, padx=2)
        slider = tk.Scale(
            slider_frame,
            from_=1,
            to=3000,
            orient=tk.HORIZONTAL,
            command=self.update_label,
            length=100
        )
        slider.set(self.amount)
        slider.pack(side=tk.LEFT)

        # Status label
        self.status_label = ttk.Label(toolbar, text="Mode: BASIC", font=("Arial", 10, "bold"))
        self.status_label.pack(side=tk.LEFT, padx=10)

        # Model status
        self.model_status_label = ttk.Label(toolbar, text="⏳ Loading model...", foreground="orange")
        self.model_status_label.pack(side=tk.RIGHT, padx=5)

        # Main text editor frame
        editor_frame = ttk.Frame(self.root)
        editor_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Text widget with scrollbar
        self.text_editor = scrolledtext.ScrolledText(
            editor_frame,
            wrap=tk.WORD,
            font=("Consolas", 11),
            undo=True,
            maxundo=-1,
            bg="#ffffff",
            fg="#000000",
            insertbackground="#000000",
            selectbackground="#0078d7",
            selectforeground="#ffffff",
            padx=10,
            pady=10
        )
        self.text_editor.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Bottom status bar
        status_bar = ttk.Frame(self.root)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

        # Character/word count
        self.count_label = ttk.Label(status_bar, text="Characters: 0 | Words: 0 | Lines: 1")
        self.count_label.pack(side=tk.LEFT, padx=10, pady=5)

        # Generation status
        self.gen_status_label = ttk.Label(status_bar, text="")
        self.gen_status_label.pack(side=tk.RIGHT, padx=10, pady=5)

        # Bind keyboard shortcuts
        self.root.bind("<Control-n>", lambda e: self.new_file())
        self.root.bind("<Control-o>", lambda e: self.open_file())
        self.root.bind("<Control-s>", lambda e: self.save_file())
        self.root.bind("<Control-Shift-S>", lambda e: self.save_file_as())
        self.root.bind("<Control-q>", lambda e: self.exit_app())
        self.root.bind("<F2>", lambda e: self.toggle_mode())

        # Bind Tab key for autocompletion
        self.text_editor.bind("<Tab>", self.on_tab_key)

        # Bind text changes for word count
        self.text_editor.bind("<KeyRelease>", self.update_counts)

        # Update initial counts
        self.update_counts()

    def load_model_async(self):
        """Load the GGUF model in a background thread"""
        def load():
            try:
                self.update_model_status(f"⏳ Loading {os.path.basename(self.model_path)}...", "orange")

                if not os.path.exists(self.model_path):
                    raise FileNotFoundError(f"Model file not found at: {self.model_path}")

                # Initialize Llama model from GGUF file
                # n_ctx sets context window size; n_threads can be configured if needed
                self.llm = Llama(
                    model_path=self.model_path,
                    n_ctx=16384,
                    n_batch=512,      
                    n_gpu_layers=14,
                    n_threads=os.cpu_count() or 4,
                    flash_attn=True,
                    verbose=False
                )

                self.model_loaded = True
                self.update_model_status("✓ Model ready (GGUF)", "green")
                
                self.root.after(
                    0,
                    lambda: self.loop_button.config(
                        state=tk.NORMAL if self.mode == "edit" else tk.DISABLED
                    )
                )

            except Exception as e:
                self.model_loaded = False
                self.update_model_status(f"✗ Model failed: {str(e)[:30]}", "red")
                print(f"Error loading model: {str(e)}")

        # Start loading in background thread
        thread = threading.Thread(target=load, daemon=True)
        thread.start()

    def update_model_status(self, text, color):
        """Update model status label (thread-safe)"""
        self.root.after(0, lambda: self.model_status_label.config(text=text, foreground=color))

    def toggle_mode(self):
        """Toggle between basic and edit modes"""
        if self.mode == "basic":
            self.set_mode("edit")
        else:
            self.set_mode("basic")

    def set_mode(self, mode):
        """Set the editor mode"""
        self.mode = mode

        if mode == "edit":
            self.loop_button.config(state=tk.NORMAL if self.model_loaded else tk.DISABLED)
            self.mode_button.config(text="✏ Switch to Basic Mode")
            self.status_label.config(text="Mode: EDIT (AI)", foreground="blue")
            self.autocomplete_button.config(state=tk.NORMAL if self.model_loaded else tk.DISABLED)
            self.text_editor.config(bg="#f0f8ff")  # Light blue background

            if not self.model_loaded:
                messagebox.showinfo(
                    "Model Loading",
                    "AI model is still loading. Autocomplete will be available once loading completes."
                )
        else:
            self.mode_button.config(text="⚡ Switch to Edit Mode")
            self.status_label.config(text="Mode: BASIC", foreground="gray")
            self.autocomplete_button.config(state=tk.DISABLED)
            self.text_editor.config(bg="#ffffff")  # White background
            self.stop_loop_autocomplete()
            self.loop_button.config(state=tk.DISABLED)

    def on_tab_key(self, event):
        """Handle Tab key press"""
        if self.mode == "edit" and self.model_loaded and not self.is_generating:
            self.autocomplete()
            return "break"  # Prevent default tab behavior
        else:
            return None  # Allow default behavior

    def manual_autocomplete(self):
        """Manually trigger autocomplete from button"""
        if self.mode == "edit" and self.model_loaded:
            self.autocomplete()

    def autocomplete(self):
        """Generate and insert AI completion"""
        if not self.model_loaded or self.is_generating:
            return

        text = self.text_editor.get("1.0", tk.END).strip()
        if not text:
            text = ""

        def generate():
            self.is_generating = True
            self.update_gen_status("🤖 Generating completion...", "blue")
            self.autocomplete_button.config(state=tk.DISABLED)

            try:
                completion = self.generate_completion(text)

                if completion:
                    self.root.after(0, lambda: self.insert_completion(completion))
                    self.update_gen_status(f"✓ Inserted: '{completion[:30]}...'", "green")
                else:
                    self.update_gen_status("No completion generated", "orange")

            except Exception as e:
                self.update_gen_status(f"✗ Error: {str(e)[:30]}", "red")
                print(f"Generation error: {str(e)}")

            finally:
                self.is_generating = False
                self.root.after(0, lambda: self.autocomplete_button.config(
                    state=tk.NORMAL if self.mode == "edit" else tk.DISABLED
                ))
                self.root.after(3000, lambda: self.update_gen_status("", "black"))
                if self.loop_autocomplete_enabled:
                    self.root.after(0, lambda: self._schedule_loop_autocomplete(500))

        thread = threading.Thread(target=generate, daemon=True)
        thread.start()

    def generate_completion(self, text):
        """Generate text completion using the GGUF model"""
        try:
            '''put = self.llm(
                text,
                max_tokens=self.amount,
                temperature=0.7,
                top_p=0.9,
                top_k=50,
                stop=None
            )
            
            completion = output["choices"][0]["text"]
            return completion'''
            output = self.llm(
                text,
                max_tokens=self.amount,
                temperature=0.7,
                top_p=0.9,
                top_k=20,
                repeat_penalty=1.05,
                stop=None,
                stream=True
            )
            completion = ""
            for chunk in output:
                completion += chunk["choices"][0]["text"]
            
            return completion


        except Exception as e:
            print(f"Error in generate_completion: {str(e)}")
            return ""

    def insert_completion(self, completion):
        """Insert completion at cursor position"""
        self.text_editor.insert(tk.INSERT, completion)

        insert_pos = self.text_editor.index(tk.INSERT)
        start_pos = f"{insert_pos}-{len(completion)}c"

        self.text_editor.tag_add("completion", start_pos, insert_pos)
        self.text_editor.tag_config("completion", background="#90EE90")  # Light green

        self.root.after(2000, lambda: self.text_editor.tag_remove("completion", "1.0", tk.END))
        self.update_counts()

    def update_gen_status(self, text, color):
        """Update generation status label (thread-safe)"""
        self.root.after(0, lambda: self.gen_status_label.config(text=text, foreground=color))

    def update_counts(self, event=None):
        """Update character, word, and line counts"""
        text = self.text_editor.get("1.0", tk.END)
        chars = len(text) - 1
        words = len(text.split())
        lines = text.count('\n')

        self.count_label.config(text=f"Characters: {chars} | Words: {words} | Lines: {lines}")

    # File operations
    def new_file(self):
        if self.confirm_save_changes():
            self.text_editor.delete("1.0", tk.END)
            self.current_file = None
            self.root.title("AI Paragraph Editor - New File")
            self.update_counts()

    def open_file(self):
        if not self.confirm_save_changes():
            return

        file_path = filedialog.askopenfilename(
            title="Open File",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )

        if file_path:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()

                self.text_editor.delete("1.0", tk.END)
                self.text_editor.insert("1.0", content)
                self.current_file = file_path
                self.root.title(f"AI Paragraph Editor - {os.path.basename(file_path)}")
                self.update_counts()

            except Exception as e:
                messagebox.showerror("Error", f"Failed to open file:\n{str(e)}")

    def save_file(self):
        if self.current_file:
            self.save_to_file(self.current_file)
        else:
            self.save_file_as()

    def save_file_as(self):
        file_path = filedialog.asksaveasfilename(
            title="Save File As",
            defaultextension=".txt",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )

        if file_path:
            self.save_to_file(file_path)
            self.current_file = file_path
            self.root.title(f"AI Paragraph Editor - {os.path.basename(file_path)}")

    def save_to_file(self, file_path):
        try:
            content = self.text_editor.get("1.0", tk.END)
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            messagebox.showinfo("Saved", f"File saved successfully to:\n{file_path}")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{str(e)}")

    def confirm_save_changes(self):
        return True

    # Edit operations
    def undo(self):
        try:
            self.text_editor.edit_undo()
        except tk.TclError:
            pass

    def redo(self):
        try:
            self.text_editor.edit_redo()
        except tk.TclError:
            pass

    def cut(self):
        try:
            self.text_editor.event_generate("<<Cut>>")
        except tk.TclError:
            pass

    def copy(self):
        try:
            self.text_editor.event_generate("<<Copy>>")
        except tk.TclError:
            pass

    def paste(self):
        try:
            self.text_editor.event_generate("<<Paste>>")
        except tk.TclError:
            pass

    def show_help(self):
        help_text = """AI Paragraph Editor - Help

MODES:
- Basic Mode - Regular text editing without AI
- Edit Mode - AI-powered autocompletion

HOW TO USE:
1. Start writing your text
2. Switch to Edit Mode (F2 or Mode menu)
3. Press Tab to autocomplete at any point
4. The AI will suggest text based on context

KEYBOARD SHORTCUTS:
- Tab - Autocomplete (in Edit mode)
- F2 - Toggle between modes
- Ctrl+N - New file
- Ctrl+O - Open file
- Ctrl+S - Save file
- Ctrl+Q - Quit
- Ctrl+Z - Undo
- Ctrl+Y - Redo
"""
        messagebox.showinfo("How to Use", help_text)

    def show_about(self):
        about_text = """AI Paragraph Editor (GGUF Edition)
Version 1.1

A smart text editor with AI autocompletion
powered by llama-cpp-python.
"""
        messagebox.showinfo("About", about_text)

    def exit_app(self):
        if self.confirm_save_changes():
            self.stop_loop_autocomplete()
            self.root.quit()


def main():
    # Pass path to model.gguf as argument, or place model.gguf in script directory
    if len(sys.argv) > 1:
        model_path = sys.argv[1]
    else:
        model_path = "Ornith-1.5-9B-Q5_K_M.gguf"

    root = tk.Tk()

    try:
        root.iconbitmap('icon.ico')
    except:
        pass

    app = AITextEditor(root, model_path)
    root.mainloop()


if __name__ == "__main__":
    main()

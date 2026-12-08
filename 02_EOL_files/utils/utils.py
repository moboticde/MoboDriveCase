# utils.py
import msvcrt
import itertools
import time
import threading

_active_spinner = None

class UserExit(SystemExit):
    """Raised when the operator chooses to abort the test."""


def flush_input_buffer(repeat=3):
    """Flush the keyboard buffer to remove unwanted inputs like from barcode scanners."""
    import time
    for _ in range(repeat):
        while msvcrt.kbhit():
            msvcrt.getch()
        time.sleep(0.01)  # slight delay to catch trailing input

def error_prompt(message):
    """Display an error and wait for [e] to exit, ignoring buffer overflow from barcode scanner."""
    import msvcrt
    global _active_spinner

    # --- NEW: stop any active spinner so the prompt is visible ---
    if _active_spinner is not None:
        try:
            _active_spinner.stop()
        except Exception:
            pass
        _active_spinner = None
    # -------------------------------------------------------------

    print(f"\n\n  Error: {message}")
    flush_input_buffer()

    print("\n\nPress [e] to exit: ", end="", flush=True)

    while True:
        if msvcrt.kbhit():
            key = msvcrt.getch().decode("utf-8").lower()
            if key == 'e':
                print("exit")
                raise UserExit("Program closed by user.")

def safe_execute(func, *args, spinner_text=None, **kwargs):
    global _active_spinner
    spinner = None
    if spinner_text:
        spinner = Spinner(spinner_text)
        _active_spinner = spinner          # remember it as active
        spinner.start()
    try:
        result = func(*args, **kwargs)
        return result
    except Exception as e:
        print("\n")  # Ensure error starts on clean line
        error_prompt(str(e))
        return None
    finally:
        if spinner:
            try:
                spinner.stop()
            finally:
                # clear global if this was the active spinner
                if _active_spinner is spinner:
                    _active_spinner = None




class Spinner:
    def __init__(self, text="Loading..."):
        self.spinner = itertools.cycle(['|', '/', '-', '\\'])  # ← Replaced fancy with ASCII
        self.running = False
        self.thread = None
        self.text = text

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._spin)
        self.thread.start()

    def _spin(self):
        while self.running:
            print(f"\r{self.text} {next(self.spinner)}", end="", flush=True)
            time.sleep(0.1)

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join()
        print("\r" + " " * (len(self.text) + 4) + "\r", end="", flush=True)  # Clear line

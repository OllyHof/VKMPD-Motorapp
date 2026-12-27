"""VKMPD motorbediening voor de AQMD3605BLS-B2: start-up check and start of the interface."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

IMPORT_NAMES = {"pyserial": "serial", "pyside6-essentials": "PySide6"}


def ensure_requirements():
    """Check requirements.txt and offer to install missing packages before startup.

    This uses tkinter, which comes with Python, because PySide6 itself can be missing.
    """
    import tkinter as tk
    from tkinter import messagebox, ttk

    requirements_file = Path(__file__).with_name("requirements.txt")
    if not requirements_file.is_file():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Vereistenbestand ontbreekt", f"Niet gevonden naast de app:\n{requirements_file}\n\nPak de volledige projectmap uit en start motor_app.py opnieuw.")
        root.destroy()
        return False

    missing = []
    for line in requirements_file.read_text(encoding="utf-8-sig").splitlines():
        requirement = line.split("#", 1)[0].strip()
        if not requirement:
            continue
        package = re.split(r"[<>=!~;\[]", requirement, maxsplit=1)[0].strip()
        import_name = IMPORT_NAMES.get(package.lower().replace("_", "-"), package)
        try:
            available = importlib.util.find_spec(import_name) is not None
        except (ImportError, ValueError):
            available = False
        if not available:
            missing.append(package)
    if not missing:
        return True

    root = tk.Tk()
    root.withdraw()
    names = ", ".join(missing)
    if not messagebox.askyesno("Pakketten ontbreken", f"Deze pakketten ontbreken: {names}.\n\nWil je ze met pip installeren voor deze Python-versie?"):
        messagebox.showinfo("App niet gestart", f"Installeer handmatig vanuit PowerShell:\n\n\"{sys.executable}\" -m pip install -r \"{requirements_file}\"")
        root.destroy()
        return False
    progress = None
    try:
        progress = tk.Toplevel(root)
        progress.title("Installeren")
        progress.resizable(False, False)
        ttk.Label(progress, text="Pakketten worden geïnstalleerd…", padding=18).pack()
        progress.update_idletasks()
        result = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements_file)], capture_output=True, text=True, timeout=900)
        progress.destroy()
        if result.returncode:
            details = (result.stderr or result.stdout or "pip gaf geen foutdetails.")[-3500:]
            messagebox.showerror("Installatie mislukt", f"Probeer handmatig:\n\n\"{sys.executable}\" -m pip install -r \"{requirements_file}\"\n\n{details}")
            root.destroy()
            return False
        messagebox.showinfo("Installatie voltooid", f"Geïnstalleerd: {names}")
    except Exception as exc:
        if progress is not None and progress.winfo_exists():
            progress.destroy()
        messagebox.showerror("Installatie mislukt", str(exc))
        root.destroy()
        return False
    root.destroy()
    return True


def main():
    if not getattr(sys, "frozen", False) and not ensure_requirements():
        return 1
    # Imported here, because these need the packages that were just checked.
    if "--tk" in sys.argv:  # the previous interface; not part of the .exe
        import tkinter as tk

        from tk_app import MotorApp
        root = tk.Tk()
        MotorApp(root)
        root.mainloop()
        return 0
    from interface.window import main as start
    return start()


if __name__ == "__main__":
    raise SystemExit(main())

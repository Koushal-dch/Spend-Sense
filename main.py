"""
SpendSense - Personal Space + Shared Circle.
Start the program with:    python3 main.py
"""
import sys

try:
    import tkinter  # noqa: F401
except ImportError:
    print("Tkinter is not installed.\n"
          "  Linux : sudo apt install python3-tk\n"
          "  Windows / Mac : reinstall Python from python.org (Tkinter is included)")
    sys.exit(1)

from app import App


def main():
    App().mainloop()


if __name__ == "__main__":
    main()

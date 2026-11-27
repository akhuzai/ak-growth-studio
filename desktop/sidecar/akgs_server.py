"""Frozen entry point for the backend sidecar (PyInstaller)."""
import multiprocessing
import sys

from akgs.main import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main(sys.argv[1:] or ["serve"])

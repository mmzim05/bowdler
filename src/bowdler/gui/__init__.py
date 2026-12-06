"""Tkinter desktop GUI for bowdler.

This is a thin wrapper around the existing CLI (`bowdler.cli`) and
the project-local WhisperX venv, run as subprocesses — it never imports
or calls pipeline internals directly, so the CLI keeps working exactly as
before regardless of GUI changes.
"""

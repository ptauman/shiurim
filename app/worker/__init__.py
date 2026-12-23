"""Runs lessons in the background.

runner.py         two lanes (media, delivery): picks the next step and starts it as a child process
step_process.py   the child process: runs one step and prints its result as JSON lines
lifetime.py       child processes die with the server
cleanup.py        deletes old lesson files
"""

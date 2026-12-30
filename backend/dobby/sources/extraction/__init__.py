"""Turning files and pages into plain text with an outline.

Formats such as PDF and docx are parsed in a child process with hard limits on memory, time and
output, an empty environment and no way to write files. Two alternatives were rejected:

- The sandbox service. Uploads arrive at the API, which must not join the sandbox's network. And a
  file read by one program at upload and by another in the worker would have two texts, so that a
  quotation located in the first could be missing from the second.
- A thread. Python cannot stop one, and memory that a parser takes is taken from the whole service.

The child is not a wall against a parser that is taken over: it has our user id. All but lxml and
Pillow are pure Python, and neither is given more to do than reading XML and image headers.
"""

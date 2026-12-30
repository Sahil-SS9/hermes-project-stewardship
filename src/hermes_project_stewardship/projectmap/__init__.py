"""The project map: see one of your projects as parts, links and facts, read from its folder.

Two views over the same reading:
- simple: the parts of the project, what leans on each and what each leans on, and what was touched lately.
- technical: the drawings a builder wants -- containers and links, the database, the data flows, the recorded
  sequences, the states and events, the APIs, the build, the libraries and the docs.

Every fact the map shows carries the file and line it was read from. Nothing here runs the project's code; it is
read as text, within bounds, and anything that looks like a secret is never shown.
"""
from __future__ import annotations

from .errors import MapError, NotThere
from .service import ProjectMap

__all__ = ["MapError", "NotThere", "ProjectMap"]
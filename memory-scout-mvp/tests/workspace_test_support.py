"""Temporary workspaces for AppTest: never open the user's real workspace."""
from contextlib import contextmanager
import os
import tempfile
from unittest.mock import patch


@contextmanager
def isolated_workspace():
    with tempfile.TemporaryDirectory(prefix="memory-scout-test-") as directory:
        with patch.dict(os.environ, {"MEMORY_SCOUT_HOME": directory}):
            yield directory

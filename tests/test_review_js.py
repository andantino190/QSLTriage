"""Runs the review page's JavaScript tests when Node.js is available."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_review_page_javascript() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    test_file = Path(__file__).with_name("review.test.cjs")
    result = subprocess.run(
        [node, "--test", str(test_file)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr

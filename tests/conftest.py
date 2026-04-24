"""
Shared pytest configuration.
"""
import os
import sys

# Ensure nui.sdk is importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nui", "sdk"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

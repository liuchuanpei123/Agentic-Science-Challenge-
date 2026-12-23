#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Compatibility shim: the real self-check lives at the package root
(self_check.py) and expects to run from there."""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    sys.exit(subprocess.run([sys.executable, "-X", "utf8",
                             os.path.join(ROOT, "self_check.py")]).returncode)

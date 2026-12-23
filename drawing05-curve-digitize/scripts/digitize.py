#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Compatibility shim: the real implementation lives at the package root
(digitize.py), matching the platform calling convention
`digitize.py <image> <meta.json> <outdir>`. This shim lets the older
`python scripts/digitize.py ...` invocation keep working unchanged."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from digitize import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

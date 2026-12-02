#!/usr/bin/env python
# -*- coding: utf-8 -*-
 
from setuptools import setup, find_packages
 
import cleep

# Keep cleep.libs.tests (app test helpers); exclude only unit-test tree + modules
exclude = [
    "modules",
    "cleep.tests",
    "cleep.tests.*",
]

setup(
    name = 'cleep',
    version = cleep.__version__,
    packages = find_packages(exclude=exclude),
    author = 'Tanguy Bonneau',
    author_email = 'tanguy.bonneau+cleep@gmail.com',
    description = 'Build your own IoT device with a raspberry pi',
    long_description = open('README.md').read(),
    # Skip comments / blank lines / pip options (--no-binary, etc.): setuptools
    # install_requires only accepts requirement specifiers.
    install_requires=[
        line.strip()
        for line in open("requirements.txt")
        if line.strip()
        and not line.strip().startswith("#")
        and not line.strip().startswith("-")
    ],
    include_package_data = True,
    url = 'http://www.github.com/tangb/cleep',
    license = 'GPL-3.0-or-later',
    classifiers=[
        "Programming Language :: Python :: 3",
        "Operating System :: POSIX :: Linux",
    ],
    python_requires='>=3.9',
)


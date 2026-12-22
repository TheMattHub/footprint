"""`python3 <path>/plugins/thirsty-tokens <command>`: runs Thirsty Tokens without bash, for tools other
than Claude Code (and on Windows). Python puts this folder on sys.path, so the package imports."""
from footprint.cli import main

main()

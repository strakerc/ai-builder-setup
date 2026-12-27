import os

# The tests give each step a home folder of their own. These would send it to the developer's real one.
for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
    os.environ.pop(name, None)

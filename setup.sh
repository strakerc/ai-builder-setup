#!/bin/sh
# setup.sh
#
# Step 0 of the setup: works out which OS this is and prints which guide to
# use. It changes nothing.
#
#   sh ./setup.sh
#
# Kept ASCII-only and POSIX sh so it runs in macOS zsh/bash, Linux sh and Git Bash.

os=$(uname -s 2>/dev/null || echo unknown)

case "$os" in
    Darwin)
        echo "This is a Mac. Follow mac/README.md."
        echo ""
        echo "Then, from the repo root, once Python 3.12+ is installed (brew install python@3.13):"
        echo "  python3 machine_setup.py check"
        echo "  python3 machine_setup.py fix --tools"
        echo "  python3 machine_setup.py rules"
        echo "  python3 machine_setup.py permissions   # run this one yourself"
        echo ""
        echo "The Mac guide is untested on a Mac so far."
        ;;
    MINGW*|MSYS*|CYGWIN*)
        echo "Wrong OS for setup.sh: this is Windows ($os)."
        echo "Use PowerShell instead, from the repo root:"
        echo "  pwsh -NoProfile -File .\\setup.ps1"
        echo "and follow windows/README.md."
        exit 1
        ;;
    Linux)
        if [ "${CLAUDE_CODE_REMOTE:-}" = true ]; then
            echo "This is Claude's cloud sandbox, not the person's machine: stop and install nothing here."
            echo "See \"If Claude is running this setup\" in README.md."
            exit 1
        fi
        echo "This is Linux. Follow linux/README.md: check and fix don't work here, the rest does."
        echo "If you are Claude, first make sure this is the person's own machine."
        echo ""
        echo "Then, from the repo root, once Python 3.12+ is installed:"
        echo "  python3 machine_setup.py rules"
        echo "  python3 machine_setup.py permissions   # run this one yourself"
        echo "  python3 machine_setup.py update        # later: see what's new and update"
        ;;
    *)
        echo "Could not tell which OS this is (uname -s said: $os)."
        echo "See Step 0 in README.md."
        exit 1
        ;;
esac

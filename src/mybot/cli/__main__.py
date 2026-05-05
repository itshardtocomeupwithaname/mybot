"""Allow ``python -m mybot.cli`` to launch the REPL."""

from mybot.cli.commands import main

if __name__ == "__main__":
    main()

"""Entry point of the Windows program ``trs398.exe``: the desktop app (``trs398.gui:main``, like ``trs398-gui``).

Built by ``packaging/trs398.spec``. A file given on the command line, or dropped on the program, is opened in the app.
"""

from trs398.gui import main

if __name__ == "__main__":
    raise SystemExit(main())

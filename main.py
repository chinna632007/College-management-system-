"""College Management System — PySide6 entry point."""

from qt_app import CMSWindow, main

# Compatibility alias for external launchers that imported the old app class.
CMSApp = CMSWindow

if __name__ == "__main__":
    main()

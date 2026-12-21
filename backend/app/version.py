"""Single source of truth for the DOWNLY version.

build_windows_exe.ps1 -Version x.y.z rewrites this file (and the Windows
version resource) at packaging time so the installed app, the About page,
the health endpoint and the log all report the real release version.
"""

APP_VERSION = "1.4.0"

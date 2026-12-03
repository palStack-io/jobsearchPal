"""The frozen app's entry point. With no arguments it opens the app (menu bar, dashboard, morning run); with a step
(`jobsearchPal daily`, or the agents' `autoapply` shim) it runs just that step (cli.main decides)."""
from autoapply.cli import main

raise SystemExit(main())

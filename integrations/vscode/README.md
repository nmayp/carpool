# Carpool status in VS Code

Run the extension locally from this checkout:

```bash
code --extensionDevelopmentPath="$PWD/integrations/vscode"
```

Open the command palette and select **Carpool: Choose Session Reports**. Pick a directory
with `baseline.json` and `candidate.json` from the
[measurement workflow](../../docs/guides/session-measurement.md). The editor status bar
shows the token comparison and the candidate's check results. Click the item or use
**Carpool: Refresh Session Status** after regenerating the reports.

Install the checkout's Python package and make `carpool` available on the editor's extension
host. Set **Carpool: Executable** in user settings to the absolute path if using a virtual
environment. The extension runs on demand, reads the reports via the local CLI, and displays
the same output as the terminal. It makes no network requests.

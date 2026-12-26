const { execFile } = require("node:child_process");
const path = require("node:path");
const vscode = require("vscode");

function activate(context) {
    const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left);
    status.name = "Junyir session comparison";
    status.command = "junyir.refreshStatus";
    let refreshId = 0;

    function refresh() {
        const directory = context.workspaceState.get("junyir.reportDirectory");
        if (!directory) {
            vscode.window.showInformationMessage("Use Junyir: Choose Session Reports to select a report directory.");
            return;
        }
        const currentRefresh = ++refreshId;
        const executable = vscode.workspace.getConfiguration("junyir").get("executable", "junyir");
        const args = [
            "session", "status",
            "--baseline", path.join(directory, "baseline.json"),
            "--candidate", path.join(directory, "candidate.json")
        ];
        execFile(executable, args, { timeout: 5000, windowsHide: true }, (error, stdout) => {
            if (currentRefresh !== refreshId) {
                return;
            }
            const summary = error ? "Junyir · status command failed" : stdout.trim();
            status.text = summary;
            status.tooltip = error
                ? "Check that the Junyir executable is installed on the extension host."
                : summary;
            status.show();
        });
    }

    async function selectReports() {
        const selected = await vscode.window.showOpenDialog({
            canSelectFiles: false,
            canSelectFolders: true,
            canSelectMany: false,
            openLabel: "Use Junyir reports"
        });
        if (selected?.length) {
            await context.workspaceState.update("junyir.reportDirectory", selected[0].fsPath);
            refresh();
        }
    }

    context.subscriptions.push(
        status,
        vscode.commands.registerCommand("junyir.selectReports", selectReports),
        vscode.commands.registerCommand("junyir.refreshStatus", refresh)
    );
}

module.exports = { activate };

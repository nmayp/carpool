const { execFile } = require("node:child_process");
const path = require("node:path");
const vscode = require("vscode");

function activate(context) {
    const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left);
    status.name = "Carpool session comparison";
    status.command = "carpool.refreshStatus";
    let refreshId = 0;

    function refresh() {
        const directory = context.workspaceState.get("carpool.reportDirectory");
        if (!directory) {
            vscode.window.showInformationMessage("Use Carpool: Choose Session Reports to select a report directory.");
            return;
        }
        const currentRefresh = ++refreshId;
        const executable = vscode.workspace.getConfiguration("carpool").get("executable", "carpool");
        const args = [
            "session", "status",
            "--baseline", path.join(directory, "baseline.json"),
            "--candidate", path.join(directory, "candidate.json")
        ];
        execFile(executable, args, { timeout: 5000, windowsHide: true }, (error, stdout) => {
            if (currentRefresh !== refreshId) {
                return;
            }
            const summary = error ? "Carpool · status command failed" : stdout.trim();
            status.text = summary;
            status.tooltip = error
                ? "Check that the Carpool executable is installed on the extension host."
                : summary;
            status.show();
        });
    }

    async function selectReports() {
        const selected = await vscode.window.showOpenDialog({
            canSelectFiles: false,
            canSelectFolders: true,
            canSelectMany: false,
            openLabel: "Use Carpool reports"
        });
        if (selected?.length) {
            await context.workspaceState.update("carpool.reportDirectory", selected[0].fsPath);
            refresh();
        }
    }

    context.subscriptions.push(
        status,
        vscode.commands.registerCommand("carpool.selectReports", selectReports),
        vscode.commands.registerCommand("carpool.refreshStatus", refresh)
    );
}

module.exports = { activate };

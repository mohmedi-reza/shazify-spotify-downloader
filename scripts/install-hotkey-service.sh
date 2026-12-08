#!/bin/bash
# Install a reliable ⌘⇧D Quick Action that shells out to download-now-playing.sh
# (Automator's old AppleScript-wrapped service was crashing WorkflowServiceRunner).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="$ROOT/scripts/download-now-playing.sh"
SERVICE_DIR="$HOME/Library/Services/Add Now Playing to Shazify.workflow"
OLD_SERVICE="$HOME/Library/Services/Download Now Playing with Shazify.workflow"

chmod +x "$SCRIPT"
rm -rf "$SERVICE_DIR" "$OLD_SERVICE"
mkdir -p "$SERVICE_DIR/Contents"

cat >"$SERVICE_DIR/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>NSServices</key>
	<array>
		<dict>
			<key>NSMenuItem</key>
			<dict>
				<key>default</key>
				<string>Add Now Playing to Shazify</string>
			</dict>
			<key>NSMessage</key>
			<string>runWorkflowAsService</string>
			<key>NSRequiredContext</key>
			<dict>
				<key>NSAllowsEmptySelection</key>
				<true/>
			</dict>
		</dict>
	</array>
</dict>
</plist>
PLIST

# document.wflow: single "Run Shell Script" action (no AppleScript wrapper)
python3 - "$SCRIPT" "$SERVICE_DIR/Contents/document.wflow" <<'PY'
import plistlib, sys, uuid
script, out = sys.argv[1], sys.argv[2]
action_uuid = str(uuid.uuid4()).upper()
in_uuid = str(uuid.uuid4()).upper()
out_uuid = str(uuid.uuid4()).upper()
doc = {
    "AMApplicationBuild": "523",
    "AMApplicationVersion": "2.10",
    "AMDocumentVersion": "2",
    "actions": [
        {
            "action": {
                "AMAccepts": {
                    "Container": "List",
                    "Optional": True,
                    "Types": ["com.apple.cocoa.string"],
                },
                "AMActionVersion": "2.0.3",
                "AMApplication": ["Terminal"],
                "AMParameterProperties": {
                    "COMMAND_STRING": {},
                    "CheckedForUserDefaultShell": {},
                    "inputMethod": {},
                    "shell": {},
                    "source": {},
                },
                "AMProvides": {
                    "Container": "List",
                    "Types": ["com.apple.cocoa.string"],
                },
                "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
                "ActionName": "Run Shell Script",
                "ActionParameters": {
                    "COMMAND_STRING": f'nohup "{script}" >/dev/null 2>&1 &\nexit 0\n',
                    "CheckedForUserDefaultShell": True,
                    "inputMethod": 1,
                    "shell": "/bin/bash",
                    "source": "",
                },
                "BundleIdentifier": "com.apple.RunShellScript",
                "CFBundleVersion": "2.0.3",
                "CanShowSelectedItemsWhenRun": False,
                "CanShowWhenRun": True,
                "Category": ["AMCategoryUtilities"],
                "Class Name": "RunShellScriptAction",
                "InputUUID": in_uuid,
                "Keywords": ["Shell", "Script", "Command", "Run", "Unix"],
                "OutputUUID": out_uuid,
                "UUID": action_uuid,
                "UnlocalizedApplications": ["Terminal"],
                "isViewVisible": True,
            },
            "isViewVisible": True,
        }
    ],
    "connectors": {},
    "workflowMetaData": {
        "serviceInputTypeIdentifier": "com.apple.Automator.nothing",
        "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
        "serviceProcessesInput": 0,
        "workflowTypeIdentifier": "com.apple.Automator.services.generic",
    },
}
with open(out, "wb") as f:
    plistlib.dump(doc, f)
print("wrote", out)
PY

# Bind ⌘⇧D
python3 - <<'PY'
import plistlib
from pathlib import Path
p = Path.home() / "Library/Preferences/pbs.plist"
data = plistlib.loads(p.read_bytes()) if p.exists() else {}
status = data.setdefault("NSServicesStatus", {})
status["(null) - Add Now Playing to Shazify - runWorkflowAsService"] = {
    "enabled_context_menu": False,
    "enabled_services_menu": True,
    "key_equivalent": "@$d",
}
# drop broken old mapping
status.pop("(null) - Download Now Playing with Shazify - runWorkflowAsService", None)
data["ServicesShortcutsPresent"] = True
p.write_bytes(plistlib.dumps(data))
print("shortcut bound to ⌘⇧D")
PY

/System/Library/CoreServices/pbs -flush >/dev/null 2>&1 || true
echo "Installed: $SERVICE_DIR"
echo "If ⌘⇧D still fails system-wide, use Shazify menu → Add now playing (in-app hotkey)."

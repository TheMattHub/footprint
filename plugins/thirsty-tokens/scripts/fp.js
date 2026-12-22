// Launcher for Gemini CLI, which runs hooks in PowerShell on Windows and bash elsewhere: Node is the one
// program both can start the same way, and Gemini CLI already needs it. Same job as scripts/fp.
const { spawnSync } = require("child_process");
const path = require("path");

// Gemini CLI refuses to load an extension whose files changed since the install, so Python (and the pop-ups
// it starts) must not leave __pycache__ folders here.
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1" };
// Started from here, not from the project folder, where Windows would pick up a stray python.exe.
const cwd = path.dirname(__dirname);
const args = process.argv.slice(2);
for (const py of process.platform === "win32" ? ["py", "python", "python3"] : ["python3", "python"]) {
  const probe = spawnSync(py, ["-c", "import sys; sys.exit(sys.version_info < (3, 8))"], { stdio: "ignore", windowsHide: true, cwd });
  if (probe.status === 0) {
    const run = spawnSync(py, [cwd, ...args], { stdio: "inherit", windowsHide: true, env, cwd });
    process.exit(run.status || 0);
  }
}
if (["hook", "prompt"].includes(args[0])) process.exit(0); // never break a session over a missing Python
console.error("thirsty-tokens: Python 3.8+ not found");
process.exit(1);

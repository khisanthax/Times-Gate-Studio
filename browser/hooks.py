"""One-way event adapter for Codex and Claude Code. Discard input without decoding."""
import sys,subprocess
from pathlib import Path
def main():
    exe,service,state,key=sys.argv[1:5]
    if service not in ('Codex','Claude Code'):raise SystemExit(2)
    # Only pass the user-specified state. Never forward hook payloads.
    subprocess.run([exe,'--signal',service,state,key],stdin=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,check=True,timeout=20)
if __name__=='__main__':main()


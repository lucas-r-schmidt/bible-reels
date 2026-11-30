import subprocess
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ""
res = subprocess.run(["ssh", "-o", "BatchMode=yes", "oracle-social", cmd], capture_output=True, text=True)
print(res.stdout)
if res.stderr:
    print(res.stderr, file=sys.stderr)
sys.exit(res.returncode)

import sys
import subprocess

key = r"C:\Users\Lucas\Documents\Oracle Cloud 2CPU\ssh-key-2026-09-25.key"
host = "ubuntu@157.151.28.236"

query = sys.argv[1] if len(sys.argv) > 1 else "SELECT id, video_path, image_path, status, channel_niche FROM posts WHERE id=240"

remote_code = f"""
import sqlite3
con = sqlite3.connect('/home/ubuntu/bible-reels/data/db/bible_reels.db')
cur = con.cursor()
cur.execute('''{query}''')
rows = cur.fetchall()
for r in rows:
    print(r)
"""

p = subprocess.run(["ssh", "-i", key, host, "/home/ubuntu/bible-reels/.venv/bin/python"], input=remote_code, text=True, capture_output=True)
print(p.stdout)
if p.stderr:
    print("ERR:", p.stderr)

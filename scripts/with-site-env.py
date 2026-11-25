"""Load the trusted systemd EnvironmentFile without shell evaluation or printing values."""
import os,shlex,sys
from pathlib import Path
for raw in Path('.runtime/site.env').read_text().splitlines():
    line=raw.strip()
    if not line or line.startswith('#') or '=' not in line:continue
    key,_,value=line.partition('=');value=value.strip()
    if value[:1] in {'\"',"'"}:
        parts=shlex.split(value);value=' '.join(parts)
    os.environ[key.strip()]=value
os.execv(sys.executable,[sys.executable,*sys.argv[1:]])

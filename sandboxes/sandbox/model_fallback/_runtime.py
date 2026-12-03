"""Install the dependency-free runtime in a live sandbox; T3 stays running."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sandbox.apps._workspace import exec_in_sandbox

ASSETS = Path(__file__).resolve().parents[2] / "shared/model_fallback"
_INSTALL = r'''
import hashlib,json,os,pathlib,subprocess,sys,uuid
cfg=json.load(sys.stdin)
if os.environ.get("MODAL_SANDBOX_ID") != cfg["owner"]:
    raise RuntimeError("Sandbox identity changed; explicitly enroll in the new sandbox")
root=pathlib.Path.home()/".local/share/software-factory/fallback-runtime"
package=root/"model_fallback"
package.mkdir(parents=True,exist_ok=True,mode=0o700)
for name,source in cfg["files"].items():
    if name not in {"__init__.py","policy.py","state.py","worker.py","bridge.mjs"}:
        raise ValueError("Invalid runtime asset")
    target=package/name
    tmp=target.with_name(name+"."+uuid.uuid4().hex+".new")
    tmp.write_text(source)
    tmp.chmod(0o600)
    tmp.replace(target)
state=pathlib.Path.home()/".local/state/software-factory/model-fallback"
state.mkdir(parents=True,exist_ok=True,mode=0o700)
version_file=state/("runtime-version."+uuid.uuid4().hex)
version_file.write_text(cfg["version"])
version_file.replace(state/"runtime-version")
env={**os.environ,"PYTHONPATH":str(root)}
result=subprocess.run([sys.executable,"-m","model_fallback.worker","configure",cfg["owner"]],
    input=json.dumps(cfg["enrollment"]),text=True,capture_output=True,env=env,cwd=root,timeout=30)
if result.returncode: raise RuntimeError("Could not save fallback enrollment")
with (state/"worker.log").open("a") as log:
    os.chmod(state/"worker.log",0o600)
    subprocess.Popen([sys.executable,"-m","model_fallback.worker","supervise",cfg["owner"]],
        stdin=subprocess.DEVNULL,stdout=log,stderr=log,env=env,cwd=root,start_new_session=True)
print(result.stdout)
'''
_READ = r'''
import json,os,pathlib,subprocess,sys
cfg=json.load(sys.stdin)
if os.environ.get("MODAL_SANDBOX_ID") != cfg["owner"]: raise RuntimeError("Sandbox identity changed")
root=pathlib.Path.home()/".local/share/software-factory/fallback-runtime"
if not (root/"model_fallback/worker.py").exists():
    print("null")
else:
    r=subprocess.run([sys.executable,"-m","model_fallback.worker",cfg["action"],cfg["owner"]],
        input=json.dumps({"thread_id":cfg["thread_id"]}),text=True,capture_output=True,cwd=root,
        env={**os.environ,"PYTHONPATH":str(root)},timeout=30)
    if r.returncode: raise RuntimeError("Recovery runtime did not respond")
    print(r.stdout)
'''


def _execute(sb, *command, payload):
    try:
        rc, out, _err = exec_in_sandbox(sb, *command, stdin_text=json.dumps(payload), timeout=65)
        if rc:
            raise RuntimeError("Sandbox operation was not acknowledged")
        return json.loads(out)
    except Exception:
        raise RuntimeError("Sandbox T3/recovery operation failed; refresh and review before retrying") from None


def inspect(sb):
    return _execute(sb, "node", "--input-type=module", "-e", (ASSETS / "bridge.mjs").read_text(),
                    payload={"action": "inspect"})


def apply(sb, owner, enrollment):
    files = {name: (ASSETS / name).read_text() for name in
             ("__init__.py", "policy.py", "state.py", "worker.py", "bridge.mjs")}
    version = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return _execute(sb, "python3", "-c", _INSTALL,
                    payload={"owner": owner, "files": files, "version": version, "enrollment": enrollment})


def state(sb, owner, thread_id, *, pause=False):
    return _execute(sb, "python3", "-c", _READ,
                    payload={"owner": owner, "thread_id": thread_id, "action": "pause" if pause else "status"})

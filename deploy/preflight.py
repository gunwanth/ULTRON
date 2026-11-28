"""Stage and verify the requested local model before enabling service traffic."""
import os
import time
from pathlib import Path
from ultron import MODEL, OLLAMA, rpc, schema

DIGEST = os.getenv("ULTRON_MODEL_DIGEST","2b0496514337a3d5901f1d253d01726c890b721e891335a56d6e08cedf3e2cb0")
ready = Path("/tmp/ready")
def present():
    return any(m["name"] == MODEL and m["digest"] == DIGEST for m in rpc(OLLAMA+"/api/tags")["models"])
if __name__ == "__main__":
    ready.unlink(missing_ok=True)
    for attempt in range(60):
        try:
            rpc(OLLAMA+"/api/version")
            break
        except OSError:
            time.sleep(2)
    if not present():
        from urllib.request import Request, urlopen
        import json
        req = Request(OLLAMA+"/api/pull",json.dumps({"model":MODEL,"stream":False}).encode(),{"Content-Type":"application/json"})
        with urlopen(req,timeout=1200) as result:
            json.load(result)
    if not present():
        raise SystemExit("Model digest mismatch. Stage the approved model manifest and blobs.")
    response = rpc(OLLAMA+"/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Call the clock tool once."}],
        "tools":[schema("clock","Get the time",[])],"options":{"num_ctx":4096,"temperature":0,"num_predict":96},
        "stream":False,"keep_alive":"2m"})
    calls=response["message"].get("tool_calls",[])
    if len(calls)!=1 or (
        calls[0]["function"].get("name")!="clock" or calls[0]["function"].get("arguments")!={}):
        raise SystemExit("Synthetic tool check failed")
    ready.touch()
    while True:
        time.sleep(15)
        if not present():
            ready.unlink(missing_ok=True)
            raise SystemExit("Model inventory changed")


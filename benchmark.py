"""Run a bounded synthetic benchmark against local Ollama on a measured Linux worker."""
import argparse
import os
import statistics
import time
import json
from pathlib import Path
from ultron import rpc, MODEL, OLLAMA, schema


import utils.transport
import utils.session
def cpu():
    ticks=list(map(int,Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(ticks),ticks[3]+ticks[4]


def memory():
    info={s.split(":")[0]:int(s.split()[1]) for s in Path("/proc/meminfo").read_text().splitlines() if len(s.split())>=2}
    return info["MemAvailable"]/info["MemTotal"],info["MemAvailable"]*1024


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--samples",type=int,default=30)
    args=parser.parse_args()
    if not 1<=args.samples<=100:
        parser.error("Use 1 to 100 samples")
    if not Path("/proc/stat").exists():
        parser.error("Run on the Linux inference worker to measure its CPU and memory")
    health=[]
    rows=[]
    cases=[("clock","Call clock once.",[schema("clock","Read current time",[])],["clock"]),
           ("mock_write","Create a mock draft.",[schema("create_draft","Create mock draft",[])],["create_draft"]),
           ("mock_update","Update the mock draft.",[schema("update_draft","Update mock draft",[])],["update_draft"]),
           ("parallel","Read both the time and weather.",[schema("clock","Get time",[]),schema("weather","Get weather",[])],["clock","weather"]),
           ("chat","Say hello in one sentence.",[],[])]
    for i in range(args.samples):
        for name,prompt,tools,expected in cases:
            fraction,available=memory()
            if fraction < .20 or (not rows and available<6*1024**3):
                raise SystemExit("Stopped at available-memory threshold")
            start,idle=cpu()
            t=time.monotonic()
            reply=rpc(OLLAMA+"/api/chat",{"model":MODEL,"messages":[{"role":"user","content":prompt}],
                "tools":tools,"stream":False,"options":{"num_ctx":4096,"num_thread":3,"num_predict":96,"temperature":0}})
            dt=time.monotonic()-t
            end,idle2=cpu()
            busy=100*(1-(idle2-idle)/max(1,end-start))
            health.append((t,busy))
            names=[call["function"]["name"] for call in reply["message"].get("tool_calls",[])]
            row=dict(workload=name,seconds=round(dt,3),correct=sorted(names)==sorted(expected),cpu=round(busy,1),
                available_percent=round(memory()[0]*100,1),load_ms=round(reply.get("load_duration",0)/1e6,1),
                tokens_per_second=round(reply.get("eval_count",0)*1e9/max(1,reply.get("eval_duration",0)),2))
            print(json.dumps(row),flush=True); rows.append(row)
            recent=[x for x in health if x[0]>=time.monotonic()-65]
            if recent and time.monotonic()-recent[0][0]>=60 and all(x[1]>80 for x in recent):
                raise SystemExit("Stopped at CPU threshold")
    for name,*_ in cases:
        group=[r for r in rows if r["workload"]==name]
        lat=sorted(r["seconds"] for r in group)
        print(json.dumps(dict(workload=name,p50=statistics.median(lat),p95=lat[max(0,__import__("math").ceil(len(lat)*.95)-1)],
            accuracy=sum(r["correct"] for r in group)/len(group))))
if __name__=="__main__":
    main()


"""Render a Kubernetes List. Apply to the selected namespace after review."""
import argparse
import json
import re

p = argparse.ArgumentParser()
p.add_argument("--gateway-image", required=True)
p.add_argument("--ollama-image", required=True)
p.add_argument("--replicas", type=int, choices=[1,2], default=1)
args = p.parse_args()
for image in (args.gateway_image, args.ollama_image):
    if not re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}", image):
        p.error("Both images must be pinned by sha256 digest.")
items = []
def add(version, kind, name, spec):
    items.append(dict(apiVersion=version, kind=kind, metadata={"name":name}, spec=spec))
def port(n):
    return [{"name":"http","port":n,"targetPort":n}]
def service(name, selector, n, headless=False):
    spec = {"selector":{"app":selector},"ports":port(n)}
    if headless:
        spec["clusterIP"] = "None"
    add("v1","Service",name,spec)
def probe(path, n):
    return {"httpGet":{"path":path,"port":n},"periodSeconds":10}
def env(values):
    return [{"name":k,"value":str(v)} for k,v in values.items()]
model = "ultron-ollama"
gateway = "ultron-gateway"
service(model, model, 11434)
service(model+"-peers", model, 11434, True)
service(gateway, gateway, 8642)
pod = {"automountServiceAccountToken":False,"containers":[{
    "name":"ollama","image":args.ollama_image,
    "env":env({"OLLAMA_NUM_PARALLEL":1,"OLLAMA_MAX_QUEUE":4,"OLLAMA_MAX_LOADED_MODELS":1,
               "OLLAMA_NO_CLOUD":1,"OLLAMA_KEEP_ALIVE":"2m"}),
    "volumeMounts":[{"name":"models","mountPath":"/root/.ollama"}],
    "resources":{"requests":{"cpu":"2","memory":"6Gi"},"limits":{"cpu":"3","memory":"8Gi"}},
    "livenessProbe":probe("/api/version",11434)
},{
    "name":"preflight","image":args.gateway_image,"command":["python","/app/preflight.py"],
    "env":env({"OLLAMA_URL":"http://127.0.0.1:11434"}),
    "readinessProbe":{"exec":{"command":["python","-c","from pathlib import Path; assert Path('/tmp/ready').exists()"]},"periodSeconds":10}
}]}
if args.replicas == 2:
    pod["affinity"]={"podAntiAffinity":{"requiredDuringSchedulingIgnoredDuringExecution":[{
        "labelSelector":{"matchLabels":{"app":model}},"topologyKey":"kubernetes.io/hostname"}]}}
add("apps/v1","StatefulSet",model,{
    "serviceName":model+"-peers","replicas":args.replicas,"selector":{"matchLabels":{"app":model}},
    "template":{"metadata":{"labels":{"app":model}},"spec":pod},
    "volumeClaimTemplates":[{"metadata":{"name":"models"},"spec":{"accessModes":["ReadWriteOnce"],
        "resources":{"requests":{"storage":"12Gi"}}}}]})
add("apps/v1","Deployment",gateway,{"replicas":1,"strategy":{"type":"Recreate"},
    "selector":{"matchLabels":{"app":gateway}},
    "template":{"metadata":{"labels":{"app":gateway}},"spec":{"automountServiceAccountToken":False,
    "containers":[{"name":"gateway","image":args.gateway_image,"env":env({"OLLAMA_URL":"http://"+model+":11434"})+
        [{"name":key,"valueFrom":{"secretKeyRef":{"name":"ultron-runtime","key":key}}} for key in ("ULTRON_TOKEN","DATABASE_URL")],
        "readinessProbe":probe("/healthz",8642),"resources":{"requests":{"cpu":"100m","memory":"128Mi"},
        "limits":{"cpu":"1","memory":"512Mi"}}}]}}})
add("networking.k8s.io/v1","NetworkPolicy","ultron-inference",{"podSelector":{"matchLabels":{"app":model}},
    "policyTypes":["Ingress"],"ingress":[{"from":[{"podSelector":{"matchLabels":{"app":gateway}}}],
    "ports":[{"port":11434,"protocol":"TCP"}]}]})
print(json.dumps({"apiVersion":"v1","kind":"List","items":items},indent=2))


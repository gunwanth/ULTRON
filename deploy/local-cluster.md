# Local K3s cluster

The k3d cluster is named ultron. Its single server runs in Docker Desktop with a 1 GiB memory limit and two CPU limit.

Use the workspace kubeconfig explicitly.

```powershell
kubectl --kubeconfig D:\ULTRON\.brain\k3d-ultron.yaml get nodes
kubectl --kubeconfig D:\ULTRON\.brain\k3d-ultron.yaml -n ultron-portal get pods
```

The portal has two replicas. Its Service IP is allocated from K3s's service range. The development port forward serves http://127.0.0.1:8088 while its process is running. Restart it after a Windows restart with the following command.

```powershell
kubectl --kubeconfig D:\ULTRON\.brain\k3d-ultron.yaml -n ultron-portal port-forward service/portal 8088:80 --address 127.0.0.1
```

Stop or start the local cluster using the bundled verified executable.

```powershell
.brain\tools\k3d.exe cluster stop ultron
.brain\tools\k3d.exe cluster start ultron
```

The existing Docker Desktop Kubernetes context remains available. This cluster's memory cap is sized for the portal and basic integration work. Increase inference capacity on a suitable worker before deploying the 7.6B model.

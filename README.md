# ULTRON
# Still on testing pod - need contributors

ULTRON is a single-user Windows voice assistant with a Python task gateway and an Ollama inference service. Click the floating microphone or type a command. A time check can complete entirely on the desktop. An open-ended question goes to the configured model. Requests involving email, notes, code, infrastructure or jobs depend on the connectors enabled for that gateway.

[Quick start](#quick-start-on-windows) · [Architecture](#architecture) · [Voice commands](#voice-and-command-reference) · [Cluster operations](#operate-the-local-k3s-installation) · [Containers](#container-deployment-options) · [Connectors](#connectors-and-permissions) · [API](#gateway-api) · [Troubleshooting](#troubleshooting)

## Quick start on Windows

Examples use PowerShell from the project root. The examples use D: as a sample project drive. Substitute your own checkout path. For the existing installation, the first and last lines below are sufficient.

~~~powershell
Set-Location D:\ULTRON
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell.exe -File .\desktop\start.ps1
~~~

Right-click the microphone, type **time**, and press Enter. A dated reply verifies the overlay-to-gateway path. Then click the microphone and say **what time is it** to check speech input and output. To test inference separately, ask **Explain why the sky is blue** and inspect the model runner and task metrics below.

The launcher compiles the WPF overlay when its sources change, creates a current-user DPAPI-protected bearer token, and starts the gateway if its authenticated tools endpoint is unavailable. It prefers the project virtual environment and falls back to Python on PATH. From any PowerShell directory use:

~~~powershell
& 'D:\ULTRON\desktop\start.ps1'
~~~

**Fresh local inference.** Install and start Ollama, then provision the model explicitly. The gateway defaults to Qwen2.5 Coder on port 11434. This example selects the smaller Qwen3.5 model for a new gateway process.

~~~powershell
ollama pull qwen3.5:4b
ollama list
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:ULTRON_MODEL = 'qwen3.5:4b'
.\desktop\start.ps1
~~~

The existing cluster installation selects its own model and endpoint when the cluster marker is present and OLLAMA_URL is unset. Settings are read by each process at startup. Relaunching the overlay can reuse an existing gateway with its previous settings. When changing a gateway setting, restart the gateway process for this project as well.

## Requirements and specifications

| Component | Requirements and purpose |
|---|---|
| Windows overlay | Interactive Windows sign-in, PowerShell, 64-bit .NET Framework compiler and WPF/System.Speech assemblies, a microphone for speech input and a working default audio output for replies. Text input works independently of microphone capture. |
| Gateway | Python 3.11+; CI uses Python 3.13. SQLite is built in. Install [requirements.txt](requirements.txt) for Google, PostgreSQL, MCP and Twilio. Git on the gateway host enables repository operations. |
| Inference | Ollama with the chosen model, reachable from the gateway host. CPU inference works; speed, memory and context capacity depend on the model and hardware. The desktop can also use inference on another machine. |
| Docker / K3s | Linux container engine with Compose for container profiles. The example deployment uses Docker Desktop, WSL 2, kubectl, k3d and a dedicated inference worker. The Windows overlay stays on the interactive desktop. |
| Storage | Gateway state defaults to .brain on Windows and /data in the image. The example D:-backed layout uses D:\Models\Model1 for weights and D:\Models\ultron-k3s-worker\runtime.ext4 for the worker's 24 GiB runtime filesystem. Docker Desktop also uses its own engine disk. |
| Local pod | One Ollama replica, one parallel request, one loaded model, CPU request 100m, memory request 256 MiB, pod limits 8 CPUs and 6 GiB. The worker and physical host can impose lower effective limits. See the [deployment](deploy/ollama-local-k3s.yaml). |

The model files persist on D:. Generating tokens uses RAM for weights, context and runtime buffers. Docker Desktop and WSL 2 share the laptop’s physical resources. An independently hosted inference worker is required to move that memory demand to a different machine.

## Architecture

~~~mermaid
flowchart TD
    User["Voice or typed command"] --> Overlay["Windows WPF overlay"]
    Overlay -->|Bearer token| Gateway["Python gateway on 8642"]
    Gateway --> Direct["Direct command handlers"]
    Gateway --> Store["Tasks, revisions and audit history"]
    Gateway -->|Open-ended request| Forward["Loopback forward on 21434"]
    Forward --> Service["K3s Service: ollama on 11434"]
    Service --> Model["Ollama / Qwen on inference worker"]
    Disk["D: model store, mounted read-only"] --> Model
    Model -->|Tool request| Gateway
    Gateway --> Tools["Enabled connectors and approval checks"]
    Tools -->|Result| Gateway
    Direct --> Overlay
    Gateway -->|Answer or review| Overlay
~~~

1. **Input.** The overlay transcribes speech or accepts text. It handles a small set of desktop and voice controls locally. Supported wake phrases and punctuation are normalized for command matching.
2. **Routing.** The gateway handles greetings, clock queries, several system-status questions and scoped lookups directly. Other commands enter the model path. One gateway process admits one inference task at a time.
3. **Context.** The gateway builds a system message and the current request. With an eligible parent task, it includes up to 800 characters of the previous command and 1,200 of its answer. The parent must be an answered model-routed task. SQLite or PostgreSQL stores the task and audit trail; Obsidian uses a separate SQLite FTS5 Markdown index.
4. **Tools.** The gateway advertises functions according to its environment. It attaches tool definitions to relevant requests, validates names and string arguments, and limits each task to four model rounds and eight tool calls. The planning tool records up to eight steps. The gateway asks the model for concise spoken replies.
5. **Review and output.** A proposed external write can create a review with a revision and five-minute expiry. The desktop shows the proposed action; approval checks the revision before dispatch. The overlay displays the answer and can speak it through the Windows default output device.

### Model and context

The local K3s profile selects **qwen3.5:4b**. Previously inspected model metadata reported 4,205,751,296 parameters, GGUF Q4_K_M, 32 blocks, a hidden width of 2,560, 16 attention heads and 4 key/value heads. Every fourth block uses full attention; the other 24 are recurrent. Persistent task history and model weights have separate lifecycles. ULTRON does not implement training on daily activity.

| Setting | Scope |
|---|---|
| 262,144 tokens | Maximum context advertised by the inspected model |
| 4,096 tokens | Local Ollama pod default and benchmark context |
| **2,048 context tokens, up to 96 generated tokens** | Current gateway request in [ultron.py](ultron.py); four threads, temperature 0.1, thinking off, non-streaming response |
| 10 minutes | Default gateway model keep-alive, configurable with ULTRON_KEEP_ALIVE |
| 180 seconds | Default gateway RPC timeout, configurable with ULTRON_RPC_TIMEOUT |

Use /api/ps on the **same endpoint the gateway uses** for the loaded context, size and processor allocation at runtime. An installed model in /api/tags can be unloaded. A previously measured context or memory footprint can differ from a new request.

## Voice and command reference

Click the microphone or use **Ctrl+Alt+U**. Right-click it for the text box and reviews. Press Enter to submit, Escape to stop. Listening times out after two minutes of inactivity and stops on session lock. The tray menu includes **Test speaker**.

| Try saying or typing | Handler / requirement |
|---|---|
| “Hey Ultron”, “hello”, “are you listening?” | Direct acknowledgement |
| “What time is it?”, “date” | Local date and time |
| “System status”, “what can you do?”, “can you access my files?”, “limitations” | Gateway reports capabilities or scope |
| “How much RAM is free?”, “battery status” | Host telemetry; platform support applies |
| “List apps”, “open Calculator”, “launch Visual Studio Code” | The Windows overlay looks up the signed-in user's registered apps by display name. Confirm the selected app in the desktop prompt. |
| `list folder D:\Projects`, `read file D:\Projects\report.pdf` | On the paired loopback Windows gateway, enable read-only local drive access by creating `.brain/desktop/pc-files.enabled` and restarting the gateway. Uses the signed-in user's permissions. |
| `read file page 2 D:\Projects\report.pdf`, `read bytes D:\Projects\image.png` | Pages contain 3,000 text characters, 60 folder names or 256 raw bytes. Text extraction supports UTF-8, BOM-marked Unicode, PDF text, DOCX, PPTX and XLSX. Binary previews use hexadecimal. |
| “Open this PC”, “visit github.com”, “open website https://example.org” | Confirm to open File Explorer or an HTTPS address in your default browser. Website navigation uses your existing browser profile. Reading pages, entering forms, and accessing app data require their own integrations. |
| “Summarize sample events” | Runs the synthetic three-event fixture through the local n8n workflow. |
| `summarize validated events: [{"event_id":"a","amount":12}]` | Validates up to 50 events per batch. Qwen receives the accepted count and amounts. The gateway returns a spoken summary and per-event validation results in the task's `events` field. |
| “Check the Datax repo” or “check owner/name repo” | Reads the current local Git HEAD for a configured alias, or fetches the latest default-branch commit from public GitHub. Each request performs a fresh read. The desktop launcher accepts a JSON alias-to-path object in .private/repo-status.json or ULTRON_REPO_STATUS. Status access grants no edit capability. |
| “Speak slower”, “speak faster”, “speak softer”, “speak louder” | Adjust speech synthesis rate or volume |
| “Search notes interview” | Searches approved Markdown folders |
| “My calendar”, “next event” | Requires Google Calendar access |
| “Callback messages” | Reads saved phone callback records |
| “Explain recursion in one sentence” | Exercises inference |
| “Draft an email”, “read this file in my configured repo”, “find jobs on my configured board” | Natural-language model requests; inspect /v2/tools for available connectors |

The optional Windows events integration uses n8n 2.23.4, Node.js 22 and the cluster Ollama forward on port 21434. From the repository root run `npm.cmd install --prefix .brain/n8n/runtime --cache .brain/n8n/cache --no-audit --no-fund n8n@2.23.4`, then `.\deploy\n8n\start.ps1 -Configure`. Setup imports the inactive [workflow](deploy/n8n/validated-events.json) into a dedicated SQLite database, binds a private webhook header and publishes the local copy. Subsequent desktop launches start the configured service on 127.0.0.1:15678. Deduplication applies within each batch. An empty accepted set skips inference. This flow has no external write actions.

**Speech engines.** The current overlay selects local Whisper if ULTRON_WHISPER_URL is configured; otherwise it selects Google Voice en-US when a speech key is configured and Windows Speech when it is absent. Google Voice sends captured audio to Google's recognition endpoint and offers en-US, en-IN and en-GB. Supply your own ULTRON_GOOGLE_SPEECH_KEY through the launcher environment to use Google Voice. Windows Speech uses installed desktop recognizers and their acoustic languages. Local Whisper requires a running loopback whisper.cpp server accepting multipart WAV and returning JSON text. Set ULTRON_WHISPER_URL to its inference URL, e.g. http://127.0.0.1:8080/inference. Windows speech synthesis supplies playback independently of the input engine.

## Operate the local K3s installation

The nested cluster is named **ultron**. Its existing kubeconfig and k3d executable are machine-local files under .brain. Docker Desktop's built-in Kubernetes context is a separate cluster. The portal is an Nginx workload; its availability tests the portal route only.

~~~powershell
Set-Location D:\ULTRON
$k = 'D:\ULTRON\.brain\k3d-ultron.yaml'
wsl --list --verbose
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
kubectl config get-contexts
kubectl --kubeconfig $k get nodes -o wide
kubectl --kubeconfig $k -n ultron-inference get deploy,pods,svc,endpointslices -o wide
kubectl --kubeconfig $k -n ultron-inference logs deployment/ollama --tail=30
kubectl --kubeconfig $k -n ultron-inference rollout status deployment/ollama
~~~

The inference worker must expose the Windows model directory at /ultron-models, have the label ultron-model-store=windows-d, and have sufficient memory for the selected model. The manifest tolerates the ultron-inference taint. A fresh checkout supplies the workload manifest; the existing node, disk, kubeconfig and model files are infrastructure prerequisites. Apply after checking the target:

~~~powershell
kubectl --kubeconfig $k apply -f deploy/ollama-local-k3s.yaml
~~~

The desktop launcher starts the reconnecting [port-forward helper](desktop/forward-inference.ps1) when .brain/desktop/cluster-inference.enabled exists and no explicit OLLAMA_URL is set. To opt in on a provisioned workstation:

~~~powershell
New-Item -Type Directory -Force .brain/desktop | Out-Null
New-Item -Type File -Force .brain/desktop/cluster-inference.enabled | Out-Null
.\desktop\start.ps1
~~~

For a manual diagnostic, run the following in a separate terminal **only when 21434 is free**. Leave it running while testing.

~~~powershell
kubectl --kubeconfig $k -n ultron-inference port-forward --address 127.0.0.1 service/ollama 21434:11434
~~~

Test in another PowerShell window. The last command actually generates tokens and can cold-load the model.

~~~powershell
$u = 'http://127.0.0.1:21434'
Invoke-RestMethod "$u/api/version"
(Invoke-RestMethod "$u/api/tags").models | Select-Object name,size,digest
(Invoke-RestMethod "$u/api/ps").models | Select-Object name,size,size_vram,context_length
Invoke-RestMethod "$u/api/show" -Method Post -ContentType application/json -Body '{"model":"qwen3.5:4b"}' | Select-Object details,capabilities
Invoke-RestMethod "$u/api/generate" -Method Post -ContentType application/json -TimeoutSec 180 -Body '{"model":"qwen3.5:4b","prompt":"Reply with the word ready.","think":false,"stream":false,"options":{"num_ctx":2048,"num_predict":12}}' | Select-Object response,load_duration,eval_count,eval_duration
~~~

From Ubuntu WSL, Windows interop can use the same client credentials and Windows loopback forwarding:

~~~bash
kubectl.exe --kubeconfig D:/ULTRON/.brain/k3d-ultron.yaml -n ultron-inference get pods
curl.exe -fsS http://127.0.0.1:21434/api/version
~~~

For the optional portal, use a separate terminal. Its port-forward lasts for the lifetime of the process.

~~~powershell
kubectl --kubeconfig $k apply -f deploy/portal.yaml
kubectl --kubeconfig $k -n ultron-portal port-forward --address 127.0.0.1 service/portal 8088:80
~~~

**Startup and shutdown.** Run the commands below individually for the indicated operation. RegisterStartup installs a user sign-in task or Startup shortcut. Docker Desktop must also start at sign-in for the cluster route. Enable Docker Desktop in its General settings and Windows Startup Apps for automatic recovery. The control plane and dedicated worker use Docker's unless-stopped policy. The standalone inference worker has its own container lifecycle.

~~~powershell
.\desktop\start.ps1 -BuildOnly
.\desktop\start.ps1 -RegisterStartup
Get-ScheduledTask -TaskName 'ULTRON desktop'
docker inspect k3d-ultron-server-0 ultron-inference-agent --format '{{.Name}} {{.HostConfig.RestartPolicy.Name}}'
~~~

To stop this cluster intentionally, stop the worker and control plane. To start again, bring up the control plane before the worker, then check readiness.

~~~powershell
docker stop ultron-inference-agent
.\.brain\tools\k3d.exe cluster stop ultron
~~~

~~~powershell
.\.brain\tools\k3d.exe cluster start ultron
docker start ultron-inference-agent
kubectl --kubeconfig $k get nodes
~~~

## Container deployment options

| Profile | Gateway endpoint | Inference and storage |
|---|---|---|
| Windows desktop | 127.0.0.1:8642 | Windows Ollama at 11434 by default, or cluster forward at 21434. Local files and credentials belong to the signed-in user. |
| [Portable sandbox](compose.sandbox.yaml) | 127.0.0.1:18642 | Uses host.docker.internal:11434 by default; project-specific state volume, 1 CPU and 512 MiB gateway limit. |
| [Performance Compose](compose.performance.yaml) | 127.0.0.1:8642 | Private Ollama service and models volume. Gateway limit 1 CPU/512 MiB; Ollama limit 3 CPUs/8 GiB. Port 8642 conflicts with an active desktop gateway. |
| [Hosted K3s](deploy/k3s.py) | Cluster Service | Gateway plus PostgreSQL connection, StatefulSet, per-replica persistent volumes and digest/tool preflight. |

### Portable sandbox and standalone image

Use Linux containers on Linux, macOS or Docker Desktop with WSL 2. Create the sandbox secret once, reuse the file on subsequent starts, and keep it private.

~~~powershell
python -c "import secrets,pathlib; p=pathlib.Path('.brain'); p.mkdir(exist_ok=True); (p/'sandbox.env').open('x').write('ULTRON_TOKEN='+secrets.token_hex(32)+'\n')"
docker compose --env-file .brain/sandbox.env -f compose.sandbox.yaml up -d --build --wait
docker compose --env-file .brain/sandbox.env -f compose.sandbox.yaml ps
curl.exe -fsS http://127.0.0.1:18642/healthz
docker compose --env-file .brain/sandbox.env -f compose.sandbox.yaml down
~~~

On POSIX shells use curl. SANDBOX_PORT changes the published port. SANDBOX_OLLAMA_URL selects an inference endpoint reachable **from the container**. On native Linux the host gateway address must reach the chosen listener. Mount approved files or credentials explicitly if you enable connectors inside a container.

~~~powershell
docker build -t ultron-gateway:local .
docker run -d --name ultron-gateway-local --restart unless-stopped --env-file .env -e OLLAMA_URL=http://host.docker.internal:11434 -v ultron-gateway-local-state:/data -p 127.0.0.1:28642:8642 ultron-gateway:local
~~~

This standalone example requires a private .env containing ULTRON_TOKEN with at least 32 characters and an unused container name. The image also supports generating a token in /data/gateway.token when the environment variable is absent and ULTRON_AUTO_TOKEN=1. Reuse an existing named container with docker start ultron-gateway-local. Each new Docker Desktop “Run” creates a separate container.

### Performance Compose and hosted K3s

Performance Compose requires ULTRON_TOKEN and OLLAMA_IMAGE set to an actual digest-pinned image reference in your private environment. The offline export supports the approved Qwen2.5 Coder manifest. Allow room for an additional archive and verify the source model is present.

~~~powershell
python deploy/export_model.py --models D:\Models\Model1 .brain/qwen2.5-coder-2b049651.tar
docker compose -f compose.performance.yaml config -q
docker compose -f compose.performance.yaml create
docker compose -f compose.performance.yaml run --rm --no-deps --entrypoint sh -v "D:/ULTRON/.brain:/seed:ro" ollama -c 'tar -xf /seed/qwen2.5-coder-2b049651.tar -C /root/.ollama'
docker compose -f compose.performance.yaml up -d --build
~~~

For hosted K3s, supply a Linux cluster with a default storage class, a gateway image published to your registry, a reachable PostgreSQL database and a namespace-scoped secret named ultron-runtime with ULTRON_TOKEN and DATABASE_URL. Two inference replicas require two eligible hosts. Render with actual digest-pinned image references. Review the rendered resources before applying to your chosen context and namespace.

~~~powershell
python deploy/k3s.py --gateway-image $env:ULTRON_GATEWAY_IMAGE --ollama-image $env:OLLAMA_IMAGE --replicas 1
python deploy/k3s.py --gateway-image $env:ULTRON_GATEWAY_IMAGE --ollama-image $env:OLLAMA_IMAGE --replicas 1 | kubectl --context $env:ULTRON_KUBE_CONTEXT -n $env:ULTRON_NAMESPACE apply -f -
~~~

The preflight checks Qwen2.5 Coder against digest **2b0496514337a3d5901f1d253d01726c890b721e891335a56d6e08cedf3e2cb0** and exercises a synthetic clock tool call. ULTRON_MODEL_DIGEST overrides the expected digest for a deliberately configured preflight. Each replica requests a 12 GiB models claim. Supply TLS ingress and network-policy enforcement as appropriate for the deployment. Only one gateway process should own a given database and its mailbox automation.

### Other Ollama clients and Docker Model Runner

~~~powershell
ollama list
ollama ps
ollama show qwen3.5:4b
ollama stop qwen3.5:4b
.\desktop\launch-agent.ps1 claude
.\desktop\launch-agent.ps1 openclaw
.\desktop\launch-agent.ps1 hermes-desktop
.\desktop\launch-agent.ps1 claude -Model qwen3.5:4b
~~~

These launchers open separate clients. OpenClaw defaults to Qwen3.5 4B; Claude Code and Hermes Desktop default to Qwen2.5 Coder. The OpenClaw wrapper uses the existing project-local Node runtime when available; a fresh machine needs compatible clients and runtimes. CLI inventory commands query the Ollama server selected by that shell. Use the cluster HTTP checks above to inspect the pod.

The optional Docker Model Runner import consumes the offline export and requires the Docker model CLI. It has its own catalog. Confirm registration after running the importer; a successful Ollama installation alone does not register a Docker model.

~~~powershell
.\deploy\import-docker-model.ps1 -ModelName 'ultron/qwen2.5-coder:7b'
docker model list
docker model show ultron/qwen2.5-coder:7b
~~~

## Connectors and permissions

The live capability list is available at GET /v2/tools. clock and plan_steps are the defaults. The model receives only the enabled tools for its request. Files and provider credentials must be accessible to the **gateway**. The codebase supplies scoped operations; it does not currently implement continuous screen capture or a general desktop automation recorder.

| Capability | Configuration and behavior |
|---|---|
| Obsidian | ULTRON_NOTE_FOLDERS lists approved absolute folders separated by the OS path separator. Explicit searches use the Markdown index. ULTRON_SHARE_NOTES=1 makes search_notes available to the model. |
| Gmail / Calendar | Create a Google desktop OAuth client. Run the command below with the scopes needed. ULTRON_GOOGLE_TOKEN points to the resulting file. Windows uses current-user DPAPI; POSIX creates an owner-only file. The gateway can list calendar events, read inbox summaries and stage email for review. Revoke access through the Google account. |
| Template auto-replies | ULTRON_REPLY_RULES points to a JSON array of enabled rules with sender, body, start_hour and end_hour. The worker polls every two minutes, checks sender and DMARC alignment, and reserves each thread/date before sending the fixed reply. Only enable rules for mail you intend to send automatically. |
| Git code editing | ULTRON_REPOS is a JSON object mapping aliases to approved working directories. read_code reads a tracked file; edit_code stages a single-block replacement in a disposable worktree, shows the diff and rechecks the base before approval. Git must exist on the gateway host. ULTRON_REPO_TESTS maps aliases to an image digest and argv array for an optional isolated test with a read-only mount, one CPU, a 90-second timeout and networking disabled. |
| MCP infrastructure | ULTRON_MCP_URL identifies a trusted Streamable HTTP MCP endpoint. ULTRON_MCP_READ_TOOL selects a specific zero-argument read tool. ULTRON_MCP_TOKEN optionally supplies its bearer token. Upstream credentials determine actual resource access. |
| Greenhouse jobs | ULTRON_JOB_BOARDS is a JSON object keyed by approved board name. list_jobs searches a board and prepare_application drafts materials. ULTRON_JOB_BOARD_KEYS and ULTRON_APPLICATION_FIELDS enable reviewed submission for an authorized employer integration when required fields are available. Other applications use the employer link. |
| Twilio phone | Set TWILIO_AUTH_TOKEN and ULTRON_VOICE_PUBLIC_URL to verify signed webhooks against the public HTTPS origin. Configure the number for POST /voice/incoming. The menu can transfer to ULTRON_TRANSFER_NUMBER or collect a spoken callback with keypad consent. The gateway stores callback messages for retrieval. |

~~~powershell
.\.venv\Scripts\python.exe google_connect.py .private/client.json .private/token.secret --calendar --inbox --send
$env:ULTRON_GOOGLE_TOKEN = (Resolve-Path .private/token.secret).Path
$env:ULTRON_NOTE_FOLDERS = 'D:\Notes\Work;D:\Notes\Personal'
$env:ULTRON_REPOS = '{"demo":"D:/Projects/demo"}'
~~~

Create the ignored .private directory and place your OAuth client JSON there before running the example. Keep real reply rules, applicant profiles, resumes and private provider settings in .private as well. Examples refer to paths you provide. Provider secrets, personal task state, kubeconfigs, OAuth grants and token files belong outside version control. Expose only the required signed voice webhooks to a telephony provider.

## Gateway API

All /v2 routes require the gateway bearer token. GET /healthz is a gateway liveness check. A **201** task response means the gateway created a record; inspect its status, answer and evidence to learn the outcome.

| Method and path | Request / result |
|---|---|
| GET /healthz | Returns gateway readiness flag |
| GET /v2/tools | Current function schemas |
| GET /v2/metrics | Audit transition counts and inference-slot activity |
| POST /v2/tasks | JSON command and optional parent task ID; returns task result |
| GET /v2/tasks/{id} | Retrieves a task |
| POST /v2/actions | Stages an email with to, subject and body |
| POST /v2/actions/{id}/approve | Requires the displayed revision; dispatches the reviewed action |
| POST /v2/tasks/{id}/cancel | Dismisses an eligible pending task |
| POST /voice/incoming, /voice/menu, /voice/message | Twilio signature-authenticated voice flow |

**Desktop API smoke test** in PowerShell under the same signed-in Windows user. This reads the paired secret in memory and prints only the task result.

~~~powershell
$protected = (Get-Content .brain/desktop/token.dpapi -Raw).Trim() | ConvertTo-SecureString
$headers = @{Authorization = 'Bearer ' + [Net.NetworkCredential]::new('', $protected).Password}
$g = 'http://127.0.0.1:8642'
Invoke-RestMethod "$g/healthz"
Invoke-RestMethod "$g/v2/tools" -Headers $headers
$task = Invoke-RestMethod "$g/v2/tasks" -Headers $headers -Method Post -ContentType application/json -Body '{"command":"time"}'
Invoke-RestMethod "$g/v2/tasks/$($task.id)" -Headers $headers
Invoke-RestMethod "$g/v2/metrics" -Headers $headers
~~~

Review entries expire after five minutes. If dispatch acknowledgement is lost, inspect the provider before retrying an outcome_unknown action. Restart recovery marks unfinished dispatches unknown and interrupted planning tasks interrupted.

### Gateway configuration reference

| Variable | Meaning |
|---|---|
| ULTRON_GATEWAY, ULTRON_TOKEN | Hosted gateway URL and paired bearer secret. The overlay requires HTTPS for a non-loopback gateway. A standalone gateway requires a token of at least 32 characters. |
| ULTRON_BIND, PORT | Gateway listen address and port. Native defaults are 127.0.0.1 and 8642; the container binds internally to 0.0.0.0. |
| ULTRON_STATE, DATABASE_URL | State directory; optional PostgreSQL connection string for tasks and audit. Default local persistence is SQLite. |
| OLLAMA_URL, ULTRON_MODEL | Ollama base URL and model tag. Read by the gateway process. |
| ULTRON_KEEP_ALIVE, ULTRON_RPC_TIMEOUT | Model residency after requests and upstream RPC timeout in seconds. |
| ULTRON_WSL_INFERENCE | Setting 1 selects the WSL memory-check behavior. The gateway skips the Windows-native cold-load check for the cluster port. Physical host and pod limits still apply. |
| ULTRON_AUTO_TOKEN | Container token generation when ULTRON_TOKEN is absent. |
| ULTRON_WHISPER_URL, ULTRON_GOOGLE_SPEECH_KEY | Whisper loopback transcription endpoint and optional Google Voice credential. |
| OLLAMA_MODELS | Windows Ollama model store / default source for the offline exporter. The local inference manifest sets this to /models inside the pod. |

For a native Python-only gateway, set ULTRON_TOKEN in the process environment and run python ultron.py. Compose reads its .env file; launching a bare Python process does not load that file automatically.

## Testing and troubleshooting

Run regression tests from the project root. CI runs the Python suite on Windows, Ubuntu and macOS. Its Linux deployment job validates performance Compose, renders one- and two-replica K3s variants, builds the sandbox, then exercises health and an authenticated task. Rendering manifests checks their structure; actual scheduling and inference require a live target.

~~~powershell
python -m unittest discover -s tests -v
docker compose --env-file .brain/sandbox.env -f compose.sandbox.yaml config -q
~~~

Run the benchmark on a Linux inference worker with OLLAMA_URL and ULTRON_MODEL set for the target. It reads /proc for CPU and available memory, checks resource thresholds, and exercises clock, mock draft/update, multi-tool and chat cases. Each sample covers five workloads. Start with one sample before a longer run.

~~~bash
OLLAMA_URL=http://127.0.0.1:11434 ULTRON_MODEL=qwen3.5:4b python benchmark.py --samples 1
~~~

For model-backed tasks inspect performance in the response. Ollama reports durations in nanoseconds. Decode tokens per second is eval_count × 1,000,000,000 / eval_duration. Record cold-load time separately from warm latency. Benchmark and gateway request settings differ; use production-shaped requests when measuring voice responsiveness.

### Troubleshooting

| Symptom | How to isolate it |
|---|---|
| Script missing from System32 | Use the absolute launcher path or change to D:\ULTRON first. |
| Token error or 401 | Match the client to its gateway. Desktop uses its DPAPI token; sandbox and standalone instances have separate secrets. Use kubectl with the kubeconfig to authenticate to Kubernetes. |
| Mic hears nothing / wrong language | Type “time” first, then check the selected recognizer, microphone permission and input device. An uncertain Windows transcription can be edited before submission. Use the tray speaker test to isolate output. |
| Port 21434 refuses connections | Check Docker, both K3s nodes, pod readiness and EndpointSlice; inspect .brain/model-forward-error.log. Start the loopback forward and query /api/version. Keep the local model API on loopback for desktop use. |
| Agent logs mention 127.0.0.1:6444 or lease timeouts | This is the K3s agent’s control-plane path. Check API readiness, node heartbeat and Docker resource pressure. A healthy process inside a pod can coexist with a failed desktop forward. |
| Portal works but inference fails | Port 8088 reaches Nginx. Check the inference API at 21434, then model metadata and a generation request. Windows Ollama typically uses 11434. |
| Busy, slow cold start or low memory | Check /api/ps on both host and cluster, free host RAM, pod restarts and worker limits. A native Windows Ollama cold load needs at least 6 GiB free and 20% available under the gateway guard. Model weights on D: still consume RAM when loaded. |
| Tool missing or files inaccessible | Inspect /v2/tools for the gateway you reached, then verify its environment, host paths, OAuth scopes and mounts. Restart that gateway after configuration changes. |
| Provider write returned outcome_unknown | Check the external mailbox, repository or employer system before issuing another request. |

## Source map and license

| Source | Responsibility |
|---|---|
| [Gateway](ultron.py), [connectors](connectors.py), [vault](vault.py) | Routing, API, model calls, approved actions, file scopes and note indexing |
| [Background worker](background.py), [OAuth helper](google_connect.py), [credential store](credentials_store.py) | Template automation and credential lifecycle |
| [Overlay](desktop/Overlay.cs), [microphone](desktop/Microphone.cs), [launcher](desktop/start.ps1) | Windows UI, audio and sign-in integration |
| [Deployment files](deploy), [Dockerfile](Dockerfile) | Local portal, model export/import, Kubernetes rendering, containers and preflight |
| [Tests](tests), [benchmark](benchmark.py), [CI workflow](.github/workflows/deployment.yml) | Regression suite, inference measurements and build checks |

ULTRON source is available under the [MIT license](LICENSE). Model weights, runtimes and external services have their own licenses and terms.


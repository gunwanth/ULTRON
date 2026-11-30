"""Bounded adapters for repository patches, employer listings and phone intake."""
import json
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def setting(name):
    return json.loads(os.getenv(name, "{}"))


def git(root, *args, data=None):
    result = subprocess.run(["git","-c","core.hooksPath="+os.devnull,"-C",str(root),*args],
        input=data, capture_output=True, timeout=30, env=dict(os.environ))
    if result.returncode:
        raise ValueError("Git could not verify the requested operation")
    return result.stdout.decode("utf-8",errors="replace")


def repository(name):
    configured = setting("ULTRON_REPOS")
    if name not in configured:
        raise ValueError("Unapproved repository")
    return Path(configured[name]).resolve(strict=True)


def repo_status(name):
    if re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", name):
        if name.split("/")[1] in (".", ".."):
            raise ValueError("Invalid repository name")
        url = "https://api.github.com/repos/" + name + "/commits?per_page=1"
        request = Request(url, headers={"User-Agent":"ULTRON", "Accept":"application/vnd.github+json"})
        with urlopen(request, timeout=15) as response:
            commits = json.load(response)
        return f"GitHub reports {name}'s default branch at {commits[0]['sha'][:12]}." if commits else "No commits found."
    paths = setting("ULTRON_REPO_STATUS")
    path = next((p for alias, p in paths.items() if alias.casefold() == name.casefold()), None)
    if not path:
        return f"Specify a public GitHub owner/repo or configure {name} as a local status alias."
    return f"The local {name} checkout is at commit {git(path, 'rev-parse', '--short', 'HEAD').strip()}."


def repo_file(repo, path):
    root = repository(repo)
    if Path(path).is_absolute() or Path(path).drive or ".." in Path(path).parts:
        raise ValueError("Use a repository-relative path")
    real = (root/path).resolve(strict=True)
    if real != root/path:
        raise ValueError("Indirect file targets are outside coding scope")
    if not real.is_relative_to(root) or not re.fullmatch(r"[\w./ -]+\.(?:py|cs|ts|js|md|css|html|json|ya?ml|toml)",path,re.I) or any(p.startswith(".") for p in Path(path).parts):
        raise ValueError("File outside coding scope")
    git(root,"ls-files","--error-unmatch","--",path)
    if real.stat().st_size > 64000:
        raise ValueError("File exceeds code context budget")
    return real.read_text(encoding="utf-8")


def stage_code(repo, path, original, replacement):
    root = repository(repo)
    text = repo_file(repo,path)
    if not original or text.count(original)!=1 or original==replacement:
        raise ValueError("Edit must match one unique block")
    if git(root,"status","--porcelain","--",path):
        raise ValueError("Target file already has pending changes")
    base = git(root,"rev-parse","HEAD").strip()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)/"work"
        git(root,"worktree","add","--detach",str(work),base)
        try:
            file = work/path
            file.write_text(text.replace(original,replacement,1),encoding="utf-8")
            diff = git(work,"diff","--no-ext-diff","--",path)
            if path.endswith(".py"):
                compile(file.read_bytes(),path,"exec")
            test_report = run_repo_tests(repo,work)
        finally:
            git(root,"worktree","remove","--force",str(work))
    if not diff:
        raise ValueError("No diff generated")
    return {"kind":"code","repo":repo,"path":path,"base":base,"diff":diff,"tests":test_report}


def run_repo_tests(repo, work):
    suite=setting("ULTRON_REPO_TESTS").get(repo)
    if not suite:
        return "No repository test suite configured."
    image=suite["image"]
    argv=suite["argv"]
    if not re.fullmatch(r"[\w./:-]+@sha256:[a-f0-9]{64}",image) or not isinstance(argv,list) or not argv or not all(isinstance(a,str) for a in argv):
        raise ValueError("Invalid configured test suite")
    name="ultron-test-"+uuid.uuid4().hex
    try:
        result=subprocess.run(["docker","run","--rm","--pull=never","--name",name,"--network","none",
            "--cap-drop=ALL","--security-opt=no-new-privileges","--cpus=1","--memory=512m","--pids-limit=64",
            "--mount","type=bind,source="+str(work)+",target=/project,readonly","--workdir","/project",
            image,*argv],capture_output=True,timeout=90)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker","rm","-f",name],capture_output=True,timeout=15)
        raise ValueError("Repository tests timed out")
    if result.returncode:
        raise ValueError("Configured repository tests failed")
    return "Tests passed. "+result.stdout[-2000:].decode("utf-8",errors="replace")


def apply_code(action):
    root = repository(action["repo"])
    path = action["path"]
    repo_file(action["repo"],path)
    if git(root,"rev-parse","HEAD").strip()!=action["base"] or git(root,"status","--porcelain","--",path):
        raise ValueError("Reviewed base changed")
    patch = action["diff"].encode()
    git(root,"apply","--check","-",data=patch)
    git(root,"apply","-",data=patch)
    actual = git(root,"diff","--no-ext-diff","--",path)
    if actual!=action["diff"]:
        raise RuntimeError("Applied diff needs verification")
    return action["base"]


def listings(board, query):
    if board not in setting("ULTRON_JOB_BOARDS"):
        raise ValueError("Unconfigured employer")
    url = "https://boards-api.greenhouse.io/v1/boards/"+quote(board,safe="")+"/jobs"
    with urlopen(url,timeout=15) as response:
        jobs=json.load(response)["jobs"]
    return [{"id":str(j["id"]), "title":j["title"],"url":j["absolute_url"]}
            for j in jobs if query.lower() in j["title"].lower()][:10]


def application(board, job_id, cover_letter):
    matches = listings_by_id(board,job_id)
    action={"kind":"application","board":board,"job_id":job_id,"role":matches["title"],
            "url":matches["absolute_url"],"cover_letter":cover_letter}
    profile=setting("ULTRON_APPLICATION_FIELDS")
    if board in setting("ULTRON_JOB_BOARD_KEYS") and all(profile.get(k) for k in ("first_name","last_name","email")):
        fields=dict(profile,cover_letter_text=cover_letter)
        questions=matches.get("questions",[])
        if questions and all(not q.get("required") or any(fields.get(f["name"]) for f in q.get("fields",[])) for q in questions):
            action["fields"]=fields
    return action


def submit_application(action):
    import base64
    key=setting("ULTRON_JOB_BOARD_KEYS")[action["board"]]
    endpoint="https://boards-api.greenhouse.io/v1/boards/"+quote(action["board"],safe="")+"/jobs/"+action["job_id"]
    req=Request(endpoint,data=json.dumps(action["fields"]).encode(),headers={
        "Content-Type":"application/json","Authorization":"Basic "+base64.b64encode((key+":").encode()).decode()})
    with urlopen(req,timeout=25) as response:
        return {"status":response.status,"job_id":action["job_id"]}


def listings_by_id(board,job_id):
    if board not in setting("ULTRON_JOB_BOARDS") or not re.fullmatch(r"[0-9]+",job_id):
        raise ValueError("Unknown job")
    with urlopen("https://boards-api.greenhouse.io/v1/boards/"+quote(board,safe="")+"/jobs/"+job_id+"?questions=true",timeout=15) as response:
        return json.load(response)


def phone(path, params, signature, save):
    from twilio.request_validator import RequestValidator
    from twilio.twiml.voice_response import VoiceResponse
    import hmac
    secret = os.environ["TWILIO_AUTH_TOKEN"]
    base = os.environ["ULTRON_VOICE_PUBLIC_URL"].rstrip("/")
    if not RequestValidator(secret).validate(base+path,params,signature):
        raise PermissionError("Invalid signature")
    call_id = params.get("CallSid","")
    if not re.fullmatch(r"CA[0-9a-fA-F]{32}",call_id):
        raise ValueError("Invalid call")
    reply = VoiceResponse()
    if path == "/voice/incoming":
        menu = reply.gather(num_digits=1,action=base+"/voice/menu",timeout=6)
        menu.say("Hello, this is the AI assistant. Press one to have your callback message transcribed and saved. Press two for transfer.")
    elif path == "/voice/menu":
        if params.get("Digits")=="1":
            reply.gather(input="speech",action=base+"/voice/message",speech_timeout="auto").say("Please leave your name and callback message.")
        elif params.get("Digits")=="2" and os.environ.get("ULTRON_TRANSFER_NUMBER"):
            reply.dial(os.environ["ULTRON_TRANSFER_NUMBER"])
    elif path == "/voice/message":
        message = params.get("SpeechResult","")[:1200]
        if message:
            try:
                save({"id":call_id,"callback":params.get("From",""),"message":message},"callback")
            except Exception:
                from ultron import read
                if read(call_id)["status"] != "callback":
                    raise
            reply.say("Your callback message was saved.")
    else:
        raise ValueError("Unknown voice route")
    reply.hangup()
    return str(reply).encode()


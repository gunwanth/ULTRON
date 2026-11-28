"""Explicitly enabled template replies. Rules contain fixed text and exact sender addresses."""
import hashlib
import os
import re
import threading
import time
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path
import json


def tick(api, rules, reserve, send, now):
    ids = api.users().messages().list(userId="me",q="is:unread in:inbox newer_than:1d -category:promotions",maxResults=25).execute().get("messages",[])
    for key in ids:
        msg = api.users().messages().get(userId="me",id=key["id"],format="metadata").execute()
        headers = {}
        for field in msg["payload"]["headers"]:
            headers.setdefault(field["name"].lower(),field["value"])
        sender = parseaddr(headers.get("from",""))[1].lower()
        if not sender or headers.get("auto-submitted","no").lower()!="no" or any(k in headers for k in ("list-id","list-unsubscribe","precedence")):
            continue
        # Gmail's receiving MX must report DMARC alignment for the From domain.
        auth = headers.get("authentication-results","").lower()
        if not auth.startswith("mx.google.com;") or not re.search(r"\bdmarc=pass\b[^;]*\bheader\.from="+re.escape(sender.rpartition("@")[2])+r"(?:[;\s]|$)",auth):
            continue
        for rule in rules:
            if not rule.get("enabled") or rule["sender"].lower()!=sender or not rule["start_hour"]<=now.hour<rule["end_hour"]:
                continue
            identity = hashlib.sha256((msg["threadId"]+" "+now.date().isoformat()).encode()).hexdigest()
            draft={"to":sender,"subject":"Re: "+headers.get("subject",""),"body":rule["body"],
                   "threadId":msg["threadId"],"reply_to":headers.get("message-id","")}
            if reserve(identity,draft):
                send(identity,draft)
            break


def worker(stop):
    from ultron import google, save, read, dispatch_mail
    def reserve(identity,draft):
        try:
            save({"id":identity,"action":draft},"dispatching")
            return True
        except Exception:
            return False
    def send(identity,draft):
        task=read(identity)
        try:
            task["evidence"]=dispatch_mail(draft)
            save(task,"verified")
        except Exception:
            save(task,"outcome_unknown")
    while not stop.is_set():
        try:
            rules=json.loads(Path(os.environ["ULTRON_REPLY_RULES"]).read_text(encoding="utf-8"))
            if any(rule.get("enabled") for rule in rules):
                tick(google("gmail"),rules,reserve,send,datetime.now().astimezone())
        except Exception as exc:
            print("Template worker:",type(exc).__name__,flush=True)
        stop.wait(120)


import json
import os
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch
import subprocess
import sys

import ultron as u
import connectors
from vault import search

class WorkflowTests(unittest.TestCase):
    def test_vault_scope_removal_and_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"vault"
            root.mkdir()
            note=root/"todo.md"
            note.write_text("exam Wednesday")
            state=Path(tmp)/"state"
            with patch.dict(os.environ,{"ULTRON_NOTE_FOLDERS":str(root)}):
                self.assertTrue(search(state,"exam"))
                note.write_text("meeting on Tuesday")
                self.assertFalse(search(state,"exam"))
                self.assertTrue(search(state,"meeting"))
            with patch.dict(os.environ,{"ULTRON_NOTE_FOLDERS":""}):
                self.assertFalse(search(state,"meeting"))

    def test_patch_with_stale_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def git(*args):
                result=subprocess.run(["git","-C",tmp,*args],capture_output=True,text=True,env=dict(os.environ))
                self.assertEqual(result.returncode,0,result.stderr)
            git("init")
            file=root/"demo.py"
            file.write_text("value = 1\n")
            git("add","demo.py")
            git("-c","user.name=Fixture","-c","user.email=fixture@example.org","commit","-m","fixture")
            with patch.dict(os.environ,{"ULTRON_REPOS":json.dumps({"demo":tmp})}):
                draft=connectors.stage_code("demo","demo.py","value = 1","value = 2")
                self.assertEqual(file.read_text(),"value = 1\n")
                connectors.apply_code(draft)
                self.assertEqual(file.read_text(),"value = 2\n")
                with self.assertRaises(ValueError):
                    connectors.apply_code(draft)

    def test_http_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(u,"STATE",Path(tmp)), patch.object(u,"TOKEN","x"*32), patch.dict(os.environ,{"DATABASE_URL":""}):
            u.initialize()
            server=u.ThreadingHTTPServer(("127.0.0.1",0),u.Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                url="http://127.0.0.1:"+str(server.server_port)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(url+"/v2/tools")
                self.assertEqual(err.exception.code,401)
                err.exception.close()
                req=urllib.request.Request(url+"/v2/tasks",b'{"command":"time"}',{"Authorization":"Bearer "+u.TOKEN})
                with urllib.request.urlopen(req) as reply:
                    task=json.load(reply)
                    self.assertEqual(task["status"],"verified")
                u.save({"id":"uncertain"},"dispatching")
                u.initialize()
                self.assertEqual(u.read("uncertain")["status"],"outcome_unknown")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


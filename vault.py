"""An incremental, local-only FTS index of explicitly selected Markdown folders."""
import json
import os
import re
import sqlite3
import threading
from pathlib import Path

lock = threading.Lock()

def search(state, query):
    terms = re.findall(r"\w+", query)[:10]
    if not terms:
        return []
    state.mkdir(parents=True,exist_ok=True)
    roots = [Path(p).resolve(strict=True) for p in os.getenv("ULTRON_NOTE_FOLDERS","").split(os.pathsep) if p]
    with lock:
        conn=sqlite3.connect(state/"notes.sqlite")
        try:
            with conn:
                conn.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY,stamp TEXT)")
                conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(path UNINDEXED,title,text)")
                previous=dict(conn.execute("SELECT path,stamp FROM files"))
                for root in roots:
                    for path in root.rglob("*.md"):
                        real=path.resolve()
                        if not real.is_relative_to(root) or any(p.startswith(".") for p in real.relative_to(root).parts):
                            continue
                        stat=real.stat()
                        if stat.st_size>512000:
                            continue
                        key=str(real)
                        stamp=str(stat.st_mtime_ns)+":"+str(stat.st_size)
                        if previous.pop(key,None)==stamp:
                            continue
                        conn.execute("DELETE FROM passages WHERE path=?",(key,))
                        title=root.name+"/"+str(real.relative_to(root))
                        paragraphs=real.read_text(encoding="utf-8-sig",errors="replace").splitlines()
                        conn.executemany("INSERT INTO passages VALUES(?,?,?)",
                            ((key,title,line[:4000]) for line in paragraphs if line.strip()))
                        conn.execute("INSERT OR REPLACE INTO files VALUES(?,?)",(key,stamp))
                for removed in previous:
                    conn.execute("DELETE FROM passages WHERE path=?",(removed,))
                    conn.execute("DELETE FROM files WHERE path=?",(removed,))
                expr=" OR ".join('"'+t+'"' for t in terms)
                rows=conn.execute("SELECT title, snippet(passages,2,'','','…',36) FROM passages WHERE passages MATCH ? ORDER BY rank LIMIT 5",(expr,)).fetchall()
            return [{"note":title,"excerpt":text[:600]} for title,text in rows]
        finally:
            conn.close()


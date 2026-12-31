"""Discovery v2. Native local SQLite checkpoints, redacted operational traces."""
from contextlib import closing
import os
import sqlite3
import time
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from backend.database import now
from backend import opportunities as db

STEPS = ("load_profile", "reconcile", "queries", "discover", "normalize", "official",
         "qualify", "verify", "rank", "persist", "summary")


def route(state):
    if not state["refs"]:
        return "summary"
    return "official"


def after_qualification(state):
    return "verify" if any(not item.get("excluded") for item in state["rows"]) else "persist"


def instrument(scanner, name):
    def step(state):
        tick = time.monotonic()
        result = "error"
        try:
            updated = getattr(scanner, name)(state)
            result = "ok"
            return updated
        finally:
            duration = int((time.monotonic()-tick)*1000)
            scanner.progress = {"step":name, "status":result, "duration_ms":duration}
            if scanner.models:
                workflow = scanner.models.workflow
                if workflow.settings.trace_enabled and workflow.settings.langsmith_key:
                    try:
                        workflow.trace_sink(dict(run_id=str(uuid4()),mode="discovery."+name,
                                                 status=result,duration_ms=duration))
                    except Exception:
                        pass
    return step


def release(store, run):
    with closing(sqlite3.connect(store.private_dir / "discovery-checkpoints.sqlite3")) as conn:
        saver = SqliteSaver(conn)
        saver.delete_thread(run)


def execute(scanner, fingerprint):
    store = scanner.store
    folder = store.private_dir
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "discovery-checkpoints.sqlite3"
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    pending = store.setting("scan_pending") or {}
    resume = pending.get("fingerprint") == fingerprint
    run = pending["run"] if resume else uuid4().hex
    config = {"configurable":{"thread_id":run}}
    started = pending["started"] if resume else now()
    if not resume:
        if pending:
            release(store,pending["run"])
            with store.engine.begin() as conn:
                db.put(conn,db.runs,pending["run"],{},started=pending["started"],status="superseded",finished=now())
        store.save_setting("scan_pending",dict(run=run,started=started,fingerprint=fingerprint))
        with store.engine.begin() as conn:
            db.put(conn, db.runs, run, {}, started=started, status="running")
    with closing(sqlite3.connect(path,check_same_thread=False)) as conn, tracing_context(enabled=False):
        saver = SqliteSaver(conn)
        builder = StateGraph(dict)
        for name in STEPS:
            builder.add_node(name, instrument(scanner,name))
        builder.add_edge(START, STEPS[0])
        for start, end in zip(STEPS,STEPS[1:]):
            if start == "normalize":
                builder.add_conditional_edges(start,route,["summary","official"])
            elif start == "qualify":
                builder.add_conditional_edges(start,after_qualification,["verify","persist"])
            else:
                builder.add_edge(start,end)
        builder.add_edge(STEPS[-1], END)
        graph = builder.compile(checkpointer=saver)
        snap = graph.get_state(config) if resume else None
        if snap and not snap.next and snap.values and "report" in snap.values:
            result = snap.values
        else:
            initial = None if snap and snap.next else dict(run=run,started=started)
            result = graph.invoke(initial,config,durability="sync")
        return result["report"]

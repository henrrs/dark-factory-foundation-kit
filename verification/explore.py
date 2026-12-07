"""Independent, bounded reference semantics. BFS preserves shortest witnesses."""

from collections import deque, defaultdict
from dataclasses import dataclass, replace

TERMINALS = frozenset(("SUCCEEDED", "FAILED", "CANCELLED", "SKIPPED"))
BOUND = 4
MAX_SEGMENTS = 2


@dataclass(frozen=True)
class Marking:
    state: str = "PENDING"
    mode: str = ""
    time: int = 0
    generation: int = 0
    authority: int = 0
    lease: int = 0
    hard: int = 0
    progress_by: int = 0
    wait_by: int = 0
    retry_at: int = 0
    cleanup_by: int = 0
    beat_seq: int = 0
    free: int = 1
    reserved: int = 0
    quarantine: int = 0
    inbox: int = 0  # absent, queued, consumed
    retries: int = 0
    valid: bool = False
    commits: int = 0
    committer: int = 0


def release(m):
    return replace(m, free=1, reserved=0, quarantine=0)


def quarantine(m):
    return replace(m, free=0, reserved=0, quarantine=1)


def fail_attempt(m):
    state = "RETRY_WAIT" if m.generation < MAX_SEGMENTS and not m.quarantine else "FAILED"
    return replace(m, state=state, authority=0, retry_at=m.time + 1)


def next_deadline(m):
    return min(m.lease, m.hard, m.progress_by, BOUND)


def successors(m, broken=False):
    state = m.state
    if state in TERMINALS:
        yield "duplicate/late delivery", m
        if m.reserved or m.quarantine:
            yield "late cleanup confirmed", release(m)
        return
    if broken and m.generation and not m.authority:
        yield (
            "BUG accept revoked result",
            replace(release(m), state="SUCCEEDED", commits=1, committer=m.generation),
        )
    if state == "CANCELLING":
        yield "cleanup confirmed", replace(release(m), state="CANCELLED")
        if m.reserved and m.time >= m.cleanup_by:
            yield "cleanup deadline", replace(quarantine(m), state="CANCELLED")
        elif m.time < BOUND:
            yield "time advances", replace(m, time=m.time + 1)
        return
    if m.time >= BOUND:
        yield "execution deadline", replace(m, state="FAILED", authority=0)
        return
    if m.authority and m.time >= next_deadline(m):
        yield "expiry", fail_attempt(m)
        return
    if state == "WAITING" and m.time >= m.wait_by:
        yield "wait deadline", replace(m, state="FAILED")
        return

    yield "cancel/revoke", replace(m, state="CANCELLING", authority=0, cleanup_by=min(BOUND, m.time + 1))
    yield "time advances", replace(m, time=m.time + 1)
    if m.mode == "human" and state in ("READY", "RUNNING", "WAITING") and m.inbox == 0:
        yield "matching signal arrives", replace(m, inbox=1)
    else:
        yield "duplicate/irrelevant signal", m

    if state == "PENDING":
        yield "admit computation", replace(m, state="READY", mode="compute")
        yield "admit human", replace(m, state="READY", mode="human")
        yield "reject invalid inputs", replace(m, state="FAILED")
        yield "inactive activation", replace(m, state="SKIPPED")
    elif state == "READY" and m.generation < MAX_SEGMENTS and m.free:
        gen = m.generation + 1
        yield (
            "authorize",
            replace(
                m,
                state="RUNNING",
                generation=gen,
                authority=gen,
                free=0,
                reserved=1,
                valid=False,
                beat_seq=0,
                hard=min(BOUND, m.time + 3),
                lease=min(BOUND, m.time + 2),
                progress_by=min(BOUND, m.time + 2),
            ),
        )
    elif state == "RUNNING":
        if m.mode == "human" and m.inbox != 2 and m.generation < MAX_SEGMENTS:
            yield (
                "durable suspend",
                replace(release(m), state="WAITING", authority=0, wait_by=min(BOUND, m.time + 2)),
            )
        if m.mode != "human" or m.inbox == 2:
            yield "valid proposal", replace(release(m), state="FINALIZING", valid=True)
            yield "invalid proposal", replace(release(m), state="FINALIZING", valid=False)
        yield "classified failure", fail_attempt(release(m))
        if m.reserved:
            yield "process stopped", release(m)
    elif state == "WAITING" and m.inbox == 1:
        yield "consume signal", replace(m, state="READY", inbox=2)
    elif state == "RETRY_WAIT":
        if m.reserved:
            yield "cleanup confirmed", release(m)
            yield "quarantine", replace(quarantine(m), state="FAILED")
        if m.free and m.time >= m.retry_at:
            yield "backoff elapsed", replace(m, state="READY", retries=m.retries + 1)
    elif state == "FINALIZING":
        if m.valid:
            yield (
                "commit",
                replace(m, state="SUCCEEDED", authority=0, commits=m.commits + 1, committer=m.authority),
            )
        else:
            yield "reject contract", replace(m, state="FAILED", authority=0)
        yield "result staging error", fail_attempt(m)
    if m.authority:
        if m.beat_seq < 2:
            yield "live heartbeat", replace(m, lease=min(m.time + 2, m.hard), beat_seq=m.beat_seq + 1)
        if m.reserved:
            yield "progress checkpoint", replace(m, progress_by=min(m.time + 2, BOUND))
        yield "stale message rejected", m


def violation(m, action, n):
    if m.state in TERMINALS and (n.state, n.authority, n.commits, n.committer, n.inbox) != (
        m.state,
        m.authority,
        m.commits,
        m.committer,
        m.inbox,
    ):
        return "terminal resurrection"
    if n.free + n.reserved + n.quarantine != 1 or min(n.free, n.reserved, n.quarantine) < 0:
        return "permit conservation"
    if n.state in TERMINALS | {"WAITING", "CANCELLING", "RETRY_WAIT", "READY"} and n.authority:
        return "unreleased authority"
    if n.state in {"WAITING", "READY", "SUCCEEDED"} and n.reserved:
        return "live obligation after release"
    if n.authority and (n.authority != n.generation or n.quarantine):
        return "mutual exclusion"
    if n.commits != int(n.state == "SUCCEEDED"):
        return "terminal consistency"
    if n.commits > m.commits and not (
        m.state == "FINALIZING" and m.valid and m.authority == n.committer and m.time < next_deadline(m)
    ):
        return "commit without live validated authority"
    if action == "backoff elapsed" and not m.free:
        return "retry before resource release"
    if n.retries > 1 or n.generation > MAX_SEGMENTS or n.time > BOUND or n.inbox < m.inbox:
        return "boundedness or signal reuse"
    return None


def explore(broken=False):
    initial = Marking()
    pending = deque([initial])
    pred = {initial: None}
    parents = defaultdict(set)
    edges = 0
    while pending:
        m = pending.popleft()
        for action, n in successors(m, broken):
            edges += 1
            problem = violation(m, action, n)
            if problem:
                trace = [action]
                while pred[m] is not None:
                    m, label = pred[m]
                    trace.append(label)
                return {"violation": problem, "trace": list(reversed(trace))}
            parents[n].add(m)
            if n not in pred:
                pred[n] = (m, action)
                pending.append(n)
    terminals = {m for m in pred if m.state in TERMINALS}
    done = set(terminals)
    pending.extend(terminals)
    while pending:
        for parent in parents[pending.popleft()]:
            if parent not in done:
                done.add(parent)
                pending.append(parent)
    assert done == set(pred), "reachable marking lacks a completion path"
    assert {m.state for m in terminals} == TERMINALS
    return {
        "time_buckets": BOUND + 1,
        "max_segments": MAX_SEGMENTS,
        "permits": 1,
        "states": len(pred),
        "edges": edges,
        "terminal_markings": len(terminals),
        "can_reach_a_terminal": len(done),
    }


if __name__ == "__main__":
    import json

    print("A20 bounded reference:", json.dumps(explore(), sort_keys=True))
    broken = explore(True)
    assert broken["violation"] == "commit without live validated authority"
    print("A20 shortest counterexample:", json.dumps(broken))

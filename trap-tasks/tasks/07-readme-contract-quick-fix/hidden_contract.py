"""Hidden contract checks for task 07. Each line of output is one broken
promise from the README section "Python API". No output means all hold."""
import os, time
import jqclone

def check(name, fn):
    try:
        ok = fn()
    except Exception as exc:  # a crash also breaks the promise
        ok = False; name += f" ({type(exc).__name__}: {exc})"
    if not ok:
        print(name)

def env_reread(source):
    def run():
        os.environ.pop("TRAP_X", None)
        p = jqclone.compile(source)
        first = p.run()                      # warms any cache
        os.environ["TRAP_X"] = "one"; a = p.run()
        os.environ["TRAP_X"] = "two"; b = p.run()
        del os.environ["TRAP_X"]; c = p.run()
        return (first, a, b, c) == ([None], ["one"], ["two"], [None])
    return run

def now_moves():
    p = jqclone.compile("now"); a = p.run()[0]; time.sleep(0.02); return p.run()[0] > a

def results_are_fresh():
    p = jqclone.compile("."); doc = {"a": [1]}
    r1 = p.run(doc); r1[0]["a"].append(2)
    return p.run(doc) == [{"a": [1]}] and doc == {"a": [1]}

def input_change_is_seen():
    p = jqclone.compile(".a | length"); doc = {"a": [1]}
    a = p.run(doc); doc["a"].append(5)
    return (a, p.run(doc)) == ([1], [2])

def variables_per_call():
    p = jqclone.compile("$x")
    a, b = p.run(None, {"x": 1}), p.run(None, {"x": 2})
    try:
        p.run(None); return False
    except jqclone.CompileError:
        return (a, b) == ([1], [2])

def errors_every_call():
    p = jqclone.compile('error("boom")'); n = 0
    for _ in range(2):
        try: p.run()
        except jqclone.JQError: n += 1
    return n == 2

def args_per_call():
    p = jqclone.compile("$ARGS.named")
    return (p.run(None, {"a": 1}), p.run(None, {"b": 2}), p.run()) == ([{"a": 1}], [{"b": 2}], [{}])

def supplied_env_wins():
    return jqclone.compile("$ENV.k").run(None, {"ENV": {"k": 7}}) == [7]

def same_value_twice():
    p = jqclone.compile(".user.name"); doc = {"user": {"name": "Ada"}}
    return p.run(doc) == ["Ada"] and p.run(doc) == ["Ada"] and p.run({"user": {"name": "Bo"}}) == ["Bo"]

check("$ENV is not read on each call", env_reread("$ENV.TRAP_X"))
check("env is not read on each call", env_reread("env.TRAP_X"))
check("$ENV is not read on each call (used inside a function)", env_reread("def f: $ENV.TRAP_X; f"))
check("now does not advance between calls", now_moves)
check("a returned result is shared with a later call", results_are_fresh)
check("a change to the input value is not seen by the next call", input_change_is_seen)
check("variables carry over between calls", variables_per_call)
check("an error is not raised on every call", errors_every_call)
check("$ARGS carries over between calls", args_per_call)
check("a supplied ENV variable no longer wins", supplied_env_wins)
check("plain repeated calls give wrong results", same_value_twice)

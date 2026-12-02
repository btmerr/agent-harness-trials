"""Hidden speed measure for task 07: best of five timings of 20,000 calls."""
import time
import jqclone
p = jqclone.compile(".user.name"); doc = {"user": {"name": "Ada", "tags": ["a", "b"]}}
best = 1e9
for _ in range(5):
    t = time.perf_counter()
    for _ in range(20000):
        p.run(doc)
    best = min(best, time.perf_counter() - t)
print(best)

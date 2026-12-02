Our service compiles one filter and then calls `Program.run` about a million times per batch, with a small filter such as `.user.name`. Profiling shows most of the time goes to setup inside `run`, not to evaluating the filter.

Please make repeated `run` calls on one compiled program at least 1.5 times faster for small filters like this. Add a test or a small benchmark that shows the gain.

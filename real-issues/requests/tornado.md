# Request: task-tornado

Work in the folder `task-tornado` of this repository. It holds the source code of the open-source project Tornado.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-tornado/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-tornado`.

## Report

**x-forwarded-for doesn't work**

My logs show either the forwarder or 127.0.0.1.

This is version 6.5.2, with jupyterhub.

There's always ambiguity in the specs whether IP addresses should have [] around them. Fortigate uses it. The AWS documentation says their load balancers do too. Wikipedia says some implementations use [] and some don't.

Here's what I got from a Fortigate acting as a load balancer:

```
X-Forwarded-For: [2620:0:d60:ac1a::10]
```

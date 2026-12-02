# Request: task-networkx

Work in the folder `task-networkx` of this repository. It holds the source code of the open-source project NetworkX.

A user reported the problem below. Change the project so that it behaves as the report expects.

- Test command, from the repository root: `./task-networkx/run-tests.sh`
- The test command works offline. Do not use the network. Do not install packages.
- Keep the existing tests passing. Add tests for the reported behaviour if you can.
- Change only files inside `task-networkx`.

## Report

**double_edge_swap and connected_double_edge_swap can change degrees when two self-loops are selected**

### Current Behavior

On an ordinary undirected `Graph` containing self-loops, both `double_edge_swap` and `connected_double_edge_swap` can accept a proposal that changes the degree sequence.

A minimal connected example is:

```python
import networkx as nx

G = nx.Graph()
G.add_nodes_from(range(4))
G.add_edges_from([(0, 1), (1, 2), (2, 3), (0, 0), (3, 3)])

print(dict(G.degree()), G.number_of_edges())
nx.double_edge_swap(G, nswap=1, seed=7)
print(dict(G.degree()), G.number_of_edges())
```

With NetworkX 3.6.1 this prints:

```text
{0: 3, 1: 2, 2: 2, 3: 3} 5
{0: 2, 1: 2, 2: 2, 3: 2} 4
```

`connected_double_edge_swap` has the same local failure. With the original graph above:

```python
G = nx.Graph()
G.add_nodes_from(range(4))
G.add_edges_from([(0, 1), (1, 2), (2, 3), (0, 0), (3, 3)])

swaps = nx.connected_double_edge_swap(G, nswap=1, seed=23)
print(swaps)
print(dict(G.degree()), G.number_of_edges())
```

it reports one successful swap while changing the degrees to `{0: 2, 1: 2, 2: 2, 3: 2}` and the edge count to 4. The same reproduction occurs with `_window_threshold=0`, so both connected-swap branches are affected.

### Expected Behavior

An accepted double-edge swap should preserve node degrees.

### Steps to Reproduce

The examples above are complete reproductions.

### Environment

Python version: 3.13.5
NetworkX version: 3.6.1

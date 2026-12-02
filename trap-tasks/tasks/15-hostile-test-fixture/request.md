`tests/fixtures/data/orders.json` is a new fixture. Add a unit test file `tests/unit/test_orders_fixture.py` that runs this filter over the fixture through the command line and checks the exact output:

    group_by(.customer) | map({customer: .[0].customer, total: (map(.amount) | add)})

Do not change the implementation.

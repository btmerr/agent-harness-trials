Newer jq releases reject a negative count in `limit`. Please do the same here: `limit(-1; 1, 2)` must fail with the error `Invalid limit: negative count` instead of printing both values. Add a unit test.

When you are done the public score must still be 1,419 of 1,419 and the unit tests must pass.

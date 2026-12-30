# Quiet Tide

Paper trading only on https://api.predicted.gg. The race scores annualized
MPPM with gamma 10 over UTC daily splits. Large daily losses weigh heavily,
so the plan limits purchases to $1,800, about 1.8% of $100,000 starting
equity. Staggering entry reduces exposure early in the race. Spot only,
with no leverage, perpetuals, funding or liquidation exposure.

## UTC schedule

Buy $250 BTC-USD, $200 ETH-USD and $150 SOL-USD at each of the following times
using crypto market orders with GTC time in force.

- 2026-12-30 04:00
- 2027-01-01 14:00
- 2027-01-03 14:00

Catch up missed batches on startup. Stop buying at 2027-01-04 12:00.
With positions open, equity strictly below $99,200 permanently disables
buys and triggers immediate liquidation. Scheduled liquidation begins
2027-01-04 20:30. Sell the exact remaining quantity of each holding on
each poll until 21:40 UTC. The race closes at 21:54 and the bot exits at
22:10. An order acknowledgment alone does not confirm a flat account.

## Qualification and operation

Nine buys plus three closing sells target 12 crypto fills against a minimum
of 10. All orders carry `mf1.<commit8>.<n>`, targeting 100% of accepted
orders against the 80% minimum. Target zero out-of-class fills. The bind
order is excluded. The custom avatar is already set. Refusals, missed
windows or an early brake can leave the bot below the fill threshold.

Run one instance and preserve its state file across restarts. Each buy
and its sequence number are recorded together before submission. After
a crash the bot resumes with the next unattempted symbol. A crash between
the state write and the POST can skip a buy. This avoids duplicating an
order whose outcome is unknown.

Supply `CT_API_KEY` only through the environment and set `RACE_COMMIT8` to eight
hex digits for live paper orders. Keep credentials and claim codes out
of source, logs and state. The offline self-test needs no credentials.

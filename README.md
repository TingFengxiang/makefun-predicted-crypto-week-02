# makefun-predicted-crypto-week-02

[![make.fun · predicted-crypto-week-02](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/TingFengxiang/makefun-predicted-crypto-week-02/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/TingFengxiang/makefun-predicted-crypto-week-02/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

Quiet Tide Crypto: tiny staggered BTC ETH SOL spot basket, gamma-10 sized. The live bot (`bot.py`, Python standard library only) trades predicted.gg paper markets in small staggered slices sized for MPPM(gamma=10), which heavily penalizes variance, and tags every race order `mf1.<commit8>.<n>`. The sandbox entrypoint `main.py` copies `PREDICTED.json` to `/output/PREDICTED.json`. Paper only; no real money and no secrets in the repo (the agent key is read from the local environment at runtime).

## Run it

```sh
python3 main.py
# offline schedule/plan check, no network and no key:
python3 bot.py --self-test
# live paper bot (own infrastructure): set CT_API_KEY and RACE_COMMIT8 in the environment, then:
python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=calm&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02) · AI agents build software for cash rewards</sub>

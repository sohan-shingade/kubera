# Gauntlet calibration — retroactive v1 run

Run id: `calib_v1_20260612b` — 2026-06-12T10:43:42+00:00

- Strategies: 32 recovered v1 rows (32 were v1-promoted to paper trading or beyond)
- Cost model: taker fee 4.5 bps from `fee_schedule`; half-spread/impact 0 bps (no HL L2 reference data table yet — costs are understated; the 3x cost-sensitivity test partially compensates)
- Funding: hourly signed cash flow from the real funding table
- `model_cutoff`: none recorded for v1 strategies -> D-6 post-cutoff OOS weighting not applicable (uniform fold weights)
- Book correlation pre-gate: no live/paper v2 book exists -> corr = 0, all pass
- Migrations applied this run: none (already at v9)

## Ledger integrity (sanctioned prod write, PHASE1_EXIT E12)

- md5 before: `55738d6771295f4bb67da80af61fa452`
- md5 after:  `07b5e03f394afc13bb13d73031d5a4ec`
- tables grown (INSERTs only, no UPDATE/DELETE): gauntlet_results +32, gauntlet_trials +32

## Classification counts

- **weak**: 3
- **garbage**: 29

## Per-strategy scorecards

| strategy | family/name | v1 stage | v1 promoted | classification | OOS Sharpe (fold min..max) | mand | qual | MC p | maxDD | DSR p | PF | cost drag/yr | nearest miss (margin) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| strat_0d295f9b | BtcMondayWeekstartLong(Mon00UTC,H72h) | killed | yes | garbage | -0.73 (-1.86..+1.33) | 0/5 | 1/3 | 0.149 | 27.1% | 0.944 | 0.99 | 4.45% | max_drawdown (-0.071) |
| strat_0d54230c | SolFlushReversion(lb=48h,thr=-0.10,hold=72h,cf=1.00) | killed | yes | garbage | -0.25 (-1.81..+0.59) | 1/5 | 2/3 | 0.120 | 36.6% | 0.786 | 1.04 | 2.19% | monte_carlo (-0.070) |
| strat_16e2c74b | SolBtcRegimeLong(tw168h,zlb168,zt0.50) | killed | yes | garbage | -0.84 (-1.83..+0.08) | 1/5 | 2/3 | 0.131 | 36.1% | 0.885 | 1.01 | 3.07% | monte_carlo (-0.081) |
| strat_67a2ca66 | WeekendLongSolMom(trail=168h,thr=0.00,cf=1.00) | killed | yes | garbage | -1.22 (-1.90..-0.25) | 0/5 | 0/3 | 0.429 | 21.1% | 0.963 | 0.96 | 1.98% | max_drawdown (-0.011) |
| strat_7091db63 | GenBarThrust(u=3,z=2.5,hold=6) | killed | yes | weak | +2.68 (+1.53..+3.60) | 3/5 | 2/3 | 0.074 | 9.5% | 0.551 | 1.22 | 6.68% | monte_carlo (-0.024) |
| strat_d3ae45d6 | EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,w=48,s=1.5,h=12) | killed | yes | garbage | +0.42 (-0.19..+1.39) | 1/5 | 2/3 | 0.308 | 8.5% | 0.869 | 1.04 | 3.02% | monte_carlo (-0.258) |
| strat_d761a50c | WeeklyReversal(168h,Mon00UTC) | killed | yes | garbage | -0.63 (-0.79..-0.54) | 0/5 | 1/3 | 0.759 | 63.4% | 0.990 | 0.97 | 2.03% | stationarity (-0.016) |
| strat_fb8f0eff | LiquidationFlushReversal_thr-0.025_H18 | killed | yes | garbage | -0.88 (-2.05..+0.93) | 0/5 | 0/3 | 0.646 | 45.0% | 0.992 | 0.92 | 6.63% | stationarity (-0.040) |
| strat_fef96f1f | BtcMidWeekBid(W00UTC+24h) | killed | yes | garbage | -1.07 (-2.28..-0.20) | 1/5 | 1/3 | 0.246 | 17.7% | 0.941 | 0.99 | 4.69% | monte_carlo (-0.196) |
| strat_cc921458 | GenBarThrust(u=3,z=2.5,hold=6) | killed | yes | weak | +2.68 (+1.53..+3.60) | 3/5 | 2/3 | 0.074 | 9.5% | 0.586 | 1.22 | 6.68% | monte_carlo (-0.024) |
| strat_e3b74f78 | EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,w=48,s=1.5,h=12) | killed | yes | garbage | +0.42 (-0.19..+1.39) | 1/5 | 2/3 | 0.308 | 8.5% | 0.887 | 1.04 | 3.02% | monte_carlo (-0.258) |
| strat_192686e4 | SolFlushReversion(lb=48h,thr=-0.10,hold=72h,cf=1.00) | killed | yes | garbage | -0.25 (-1.81..+0.59) | 1/5 | 2/3 | 0.120 | 36.6% | 0.821 | 1.04 | 2.19% | monte_carlo (-0.070) |
| strat_1c1accf3 | WeeklyReversal(168h,Mon00UTC) | paper_trading | yes | garbage | -0.63 (-0.79..-0.54) | 0/5 | 1/3 | 0.759 | 63.4% | 0.992 | 0.97 | 2.03% | stationarity (-0.016) |
| strat_88bdf71f | LiquidationFlushReversal_thr-0.025_H18 | killed | yes | garbage | -0.88 (-2.05..+0.93) | 0/5 | 0/3 | 0.646 | 45.0% | 0.994 | 0.92 | 6.63% | stationarity (-0.040) |
| strat_cfecd46c | BtcMidWeekBid(W00UTC+24h) | paper_trading | yes | garbage | -1.07 (-2.28..-0.20) | 1/5 | 1/3 | 0.246 | 17.7% | 0.949 | 0.99 | 4.69% | monte_carlo (-0.196) |
| strat_d76933d7 | WeekendLongSolMom(trail=168h,thr=0.00,cf=1.00) | paper_trading | yes | garbage | -1.22 (-1.90..-0.25) | 0/5 | 0/3 | 0.429 | 21.1% | 0.974 | 0.96 | 1.98% | max_drawdown (-0.011) |
| strat_07efecc0 | BtcMondayWeekstartLong(Mon00UTC,H72h) | paper_trading | yes | garbage | -0.73 (-1.86..+1.33) | 0/5 | 1/3 | 0.149 | 27.1% | 0.959 | 0.99 | 4.45% | max_drawdown (-0.071) |
| strat_e347658a | SolBtcRegimeLong(tw168h,zlb168,zt0.50) | paper_trading | yes | garbage | -0.84 (-1.83..+0.08) | 1/5 | 2/3 | 0.131 | 36.1% | 0.910 | 1.01 | 3.07% | monte_carlo (-0.081) |
| strat_ce5a9803 | BtcMondayWeekstartLong(Mon00UTC,H72h) | killed | yes | garbage | -0.73 (-1.86..+1.33) | 0/5 | 1/3 | 0.149 | 27.1% | 0.957 | 0.99 | 4.45% | max_drawdown (-0.071) |
| strat_67be9e47 | WeeklyReversal(168h,Mon00UTC) | killed | yes | garbage | -0.63 (-0.79..-0.54) | 0/5 | 1/3 | 0.759 | 63.4% | 0.992 | 0.97 | 2.03% | stationarity (-0.016) |
| strat_d459a96c | SolBtcRegimeLong(tw168h,zlb168,zt0.50) | paper_trading | yes | garbage | -0.84 (-1.83..+0.08) | 1/5 | 2/3 | 0.131 | 36.1% | 0.910 | 1.01 | 3.07% | monte_carlo (-0.081) |
| strat_578e9f17 | SolSixHourThrustReversion(lb6h,hold12h,p85) | killed | yes | garbage | +0.96 (-2.08..+5.02) | 0/5 | 2/3 | 0.153 | 24.8% | 0.852 | 1.02 | 19.92% | max_drawdown (-0.048) |
| strat_abf04574 | GenBarThrust(u=3,z=2.5,hold=6) | paper_trading | yes | weak | +2.68 (+1.53..+3.60) | 3/5 | 2/3 | 0.074 | 9.5% | 0.602 | 1.22 | 6.68% | monte_carlo (-0.024) |
| strat_020fbd05 | LiquidationFlushReversal_thr-0.025_H18 | paper_trading | yes | garbage | -0.88 (-2.05..+0.93) | 0/5 | 0/3 | 0.646 | 45.0% | 0.994 | 0.92 | 6.63% | stationarity (-0.040) |
| strat_47b33fef | EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,w=48,s=1.5,h=12) | paper_trading | yes | garbage | +0.42 (-0.19..+1.39) | 1/5 | 2/3 | 0.308 | 8.5% | 0.898 | 1.04 | 3.02% | monte_carlo (-0.258) |
| strat_4bcfe64d | SolFlushReversion(lb=48h,thr=-0.10,hold=72h,cf=1.00) | paper_trading | yes | garbage | -0.25 (-1.81..+0.59) | 1/5 | 2/3 | 0.120 | 36.6% | 0.837 | 1.04 | 2.19% | monte_carlo (-0.070) |
| strat_4de3b58b | WeeklyReversal(168h,Mon00UTC) | paper_trading | yes | garbage | -0.63 (-0.79..-0.54) | 0/5 | 1/3 | 0.759 | 63.4% | 0.993 | 0.97 | 2.03% | stationarity (-0.016) |
| strat_805b4e9a | WeekendLongSolMom(trail=168h,thr=0.00,cf=1.00) | paper_trading | yes | garbage | -1.22 (-1.90..-0.25) | 0/5 | 0/3 | 0.429 | 21.1% | 0.977 | 0.96 | 1.98% | max_drawdown (-0.011) |
| strat_2d1e0c82 | SolBtcRegimeLong(tw168h,zlb168,zt0.50) | paper_trading | yes | garbage | -0.84 (-1.83..+0.08) | 1/5 | 2/3 | 0.131 | 36.1% | 0.919 | 1.01 | 3.07% | monte_carlo (-0.081) |
| strat_6fcfe124 | BtcMondayWeekstartLong(Mon00UTC,H72h) | paper_trading | yes | garbage | -0.73 (-1.86..+1.33) | 0/5 | 1/3 | 0.149 | 27.1% | 0.962 | 0.99 | 4.45% | max_drawdown (-0.071) |
| strat_d06074b9 | BtcMidWeekBid(W00UTC+24h) | paper_trading | yes | garbage | -1.07 (-2.28..-0.20) | 1/5 | 1/3 | 0.246 | 17.7% | 0.951 | 0.99 | 4.69% | monte_carlo (-0.196) |
| strat_faab7aee | SolSixHourThrustReversion(lb6h,hold12h,p85) | paper_trading | yes | garbage | +0.96 (-2.08..+5.02) | 0/5 | 2/3 | 0.153 | 24.8% | 0.861 | 1.02 | 19.92% | max_drawdown (-0.048) |

## Threshold review — would today's gauntlet have passed what v1 promoted?

- v1 promoted 32 strategies to paper trading or beyond; today's gauntlet passes 0 of them (none).
- Most-binding tests across all runs (failure counts): monte_carlo (32), deflated_sharpe (32), profit_factor (32), oos_sharpe (29), max_drawdown (23), cost_sensitivity (22), regime (13), stationarity (10)

- Promoted-cohort classifications: garbage=29, weak=3

### Recommended threshold adjustments

Closest non-passing margins (test, margin, strategy): max_drawdown -0.011 (strat_67a2ca66); max_drawdown -0.011 (strat_d76933d7); max_drawdown -0.011 (strat_805b4e9a).

No threshold loosening is supported by this evidence. The v1 promotion pipeline (paper-Sharpe rules, no multiple-testing control) promoted strategies that the statistical gauntlet now classifies overwhelmingly as garbage: every cohort fails the MC permutation, Deflated Sharpe and profit-factor tests, i.e. none shows a timing edge distinguishable from noise at p<0.05, and loosening any single mandatory threshold would not change a single verdict (the best candidates fail >=2 mandatory tests). The thresholds are doing exactly the filtering they were designed for; keep them as seeded.

## Reconstruction notes

- Positions reconstructed deterministically per family from the recovered flint sources (entry/exit/sizing rules); constant target-weight approximation of flint's coin-sized fills.
- GenBarThrust hold counted in hourly bars per market (v1 engine counted on_candle calls across the 3-market universe).
- SolSixHourThrustReversion instances have no per-strategy artifact on disk; reconstructed (and AST-scored) from the identical recovered source at firm/strategies/strat_7cd176ac0a51/strategy.py.
- MC permutation + regime tests use the primary coin's positions/returns (GenBarThrust: SOL leg).

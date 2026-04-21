# Hypothesis (written BEFORE backtest)

Topic: Asia-close / EU-open session-handover OVERNIGHT-RETURN reversion on majors crypto perps.

## Claim
On BTC-PERP, ETH-PERP, SOL-PERP, the cumulative log-return realized during the Asia-active hours
(03:00-09:00 UTC, the 6-hour Asia retail/CEX-flow window straddling Tokyo close into the Hong Kong/SG
mid-session pause) significantly mean-reverts during the subsequent EU-open window (09:00-13:00 UTC,
the 4-hour London-on / pre-NY window). Direction: short the Asia-window winners, long the Asia-window
losers, fixed 4-hour hold from 09:00-13:00 UTC, single signal per market per day.

## Mechanism (who is the loser, what is the friction)
Three concrete losers:

1. Asia retail leverage on Hyperliquid / OKX / Bybit: the dominant taker flow in 03:00-09:00 UTC is
   Asian retail using mobile leverage UIs (5-25x typical). They chase intraday momentum with stop-loss
   and TP brackets that cluster around round-number prices. By 09:00 UTC their session is winding down
   (Tokyo lunch / HK afternoon close approaches) and they begin closing or trimming positions to avoid
   carrying overnight exposure into the European morning. This produces a forced-unwind imbalance in
   the OPPOSITE direction of the Asia-session move.

2. Hyperliquid HLP and other passive vault LPs: their inventory accumulates against Asia-session
   takers during 03-09 UTC. They are by mandate passive (no directional hedge), so when EU-open
   liquidity arrives at 09:00 UTC, they are sitting on a one-sided inventory book and are the natural
   counterparty to ANY EU desk that wants to compress that inventory. The EU market-maker quotes will
   fade the Asia-session move precisely because it lets them lay off inventory the HLP wants to shed.

3. Cross-venue basis arb desks: they are typically EU-staffed (London, Zurich) and only kick on at
   08-09 UTC. Their first action of the day is to compress overnight HL <> Binance perp basis that
   widened during low-overlap-liquidity Asia hours. The basis-compression is mechanically opposite
   to the dominant Asia-session price drift.

The losing side is therefore (a) the Asia retail trader who gets faded at the open, (b) the late-Asia
chase-buyer who entered in the last hour of the Asia window, and (c) any momentum-following bot
that fired on the Asia-session bar close and got stuffed by EU MMs.

## Why it persists
Time-of-day signals are operationally annoying for institutional crypto arb shops because
(a) they require staffing or scheduled trading exactly at session boundaries, which discretionary
desks dislike; (b) the edge fires once per day per market, so capacity per signal-event is small
($3-8M before slippage on majors) and not interesting to large CTAs; (c) Hyperliquid's HLP mechanism
is unique to HL and the persistence partly depends on HLP's passive design (shared with other AMM-
like passive LPs but not arbed away by the private-book MMs that dominate Binance perps);
(d) most academic momentum/reversal work is at daily or weekly frequencies, not intraday session-
boundary specific, so the form is under-explored in crypto. Capacity capped, infrastructure-gated,
venue-mechanic-dependent.

## Expected capacity
$5M per market per session-event ($15M total per day at full deployment). Decays above that as
slippage on the 09:00 UTC entry tape eats more than 5bps.

## Expected half-life
180 days. Will decay if (a) HL changes HLP design, (b) Asia retail leverage falls structurally,
(c) intraday session bots become widespread (currently rare on HL).

## Variants I will explore (multiple-testing disclosure)
I will test the following before settling:
- Window choice: (03-09 vs 09-13), (00-08 vs 08-12), (02-10 vs 10-14), (04-08 vs 09-13). 4 variants.
- Sign: same-direction (momentum continuation) vs opposite-direction (reversion). 2 variants.
- Hold length: 4h vs 6h vs 8h. 3 variants.
- Threshold: signed signal (always trade) vs |z| > 1 (only trade strong Asia moves). 2 variants.
- Cross-section: per-market vs cross-section relative within the 3 markets. 2 variants.
- Markets: pooled BTC/ETH/SOL vs separate per-market sharpes. 1 incremental variant.

That is at most 4 * 2 * 3 * 2 * 2 = 96 variants if I tested every combination, but I will prune
aggressively. Realistic count: 12-15 variants explored.

## Decision rule before backtest
- Pick the (Asia 03-09 UTC, EU 09-13 UTC, opposite-direction, no threshold, per-market) configuration
  as PRIMARY because the hypothesis above commits to it ex-ante.
- Report variant count honestly in prior_art.related_signals_tried.

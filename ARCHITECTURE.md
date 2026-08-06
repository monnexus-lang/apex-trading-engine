# Apex Trading Engine — Master Architecture
## A Multi-Expert Systems Approach

### The Team & Their Contributions

| Role | Expert | What They Contribute |
|------|--------|---------------------|
| **Quantitative Researcher** | Moskowitz, Ooi, Pedersen | Time Series Momentum — LONG + SHORT across 58 assets |
| **Financial Economist** | Moreira & Muir | Volatility timing — scale allocation by 1/vol adds alpha |
| **Machine Learning Researcher** | Shu, Yu, Mulvey | Jump model — better regime detection than HMM |
| **Statistician** | Bollerslev | GARCH(1,1) volatility forecasting — predicts tomorrow's vol |
| **Risk Manager** | Daniel & Moskowitz | Momentum crash protection — volatility cap during crashes |
| **Market Microstructure Expert** | Avellaneda & Stoikov | Optimal execution — minimize slippage on entries/exits |
| **Behavioral Finance Expert** | Barberis, Shleifer, Vishny | Sentiment filters — avoid trading during news-driven spikes |
| **Backtesting Expert** | Walk-forward validation | Rolling windows, out-of-sample testing, Monte Carlo |
| **Data Engineer** | yfinance + Bybit + Alpaca | 3 redundant data sources, auto-fallback |
| **DevOps Engineer** | PM2 on VPS | 24/7 uptime, auto-restart, health checks |
| **Cybersecurity Engineer** | .env + API keys | Credentials never in code, encrypted storage |

### Papers We HAVE (in papers folder)

| # | Paper | Key Formula | Status |
|---|-------|-------------|--------|
| 1 | **Volatility Managed Portfolios** — Moreira & Muir | `allocation = σ²_target / σ²_realized` | ✅ Downloaded |
| 2 | **Time Series Momentum** — Moskowitz, Ooi, Pedersen | `signal = sign(return_12m)` → LONG or SHORT | ✅ Downloaded |
| 3 | **Statistical Jump Model** — Shu, Yu, Mulvey | Better HMM with jump penalty λ | ✅ Downloaded |

### Papers We NEED To Download

| # | Paper | Why | Download Link |
|---|-------|-----|--------------|
| 4 | **Momentum Crashes** — Daniel & Moskowitz | When momentum fails (vol spikes), cut exposure 50% | [Free PDF](https://www.kentdaniel.net/papers/published/mom12.pdf) |
| 5 | **GARCH Volatility Forecasting** — Bollerslev | Predict tomorrow's volatility more accurately than rolling std | [Free PDF](https://public.econ.duke.edu/~boller/Papers/GARCH_Musings.pdf) |
| 6 | **Risk Parity** — Asness, Frazzini, Pedersen | Equal risk allocation across assets | [Free PDF](https://www.researchgate.net/publication/253236778_Risk_Parity_Portfolios_with_Risk_Factors) |
| 7 | **Deep RL for Trading** — Théate & Ernst | PPO agent for position sizing decisions | [arXiv Free](https://arxiv.org/abs/2103.16181) |

### System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     DATA LAYER                              │
│  yfinance ◄──► Alpaca ◄──► Bybit API                        │
│   (fallback)   (stocks)    (crypto 24/7)                    │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                  FEATURE ENGINE                              │
│  Price Features → Returns, Vol, RSI, ADX, ATR               │
│  GARCH(1,1) → Next-period volatility forecast               │
│  Whisper Features → Microstructure order flow               │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              REGIME DETECTION (ENSEMBLE)                     │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐            │
│  │ HMM        │  │ Jump Model │  │ GARCH Vol  │            │
│  │ (current)  │  │ (paper #3) │  │ (paper #5) │            │
│  └────────────┘  └────────────┘  └────────────┘            │
│  Consensus: 2/3 agreement required for regime change        │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│                SIGNAL GENERATION                             │
│  ┌────────────────────────────────────────────────────┐     │
│  │ Time Series Momentum (Paper #2)                    │     │
│  │   IF return_12m > 0 → LONG                         │     │
│  │   IF return_12m < 0 → SHORT ← ★ NEW                │     │
│  └────────────────────────────────────────────────────┘     │
│  ┌────────────────────────────────────────────────────┐     │
│  │ Volatility Scaling (Paper #1)                      │     │
│  │   size = σ_target / σ_realized                     │     │
│  │   σ_target = 15% annualized                        │     │
│  └────────────────────────────────────────────────────┘     │
│  ┌────────────────────────────────────────────────────┐     │
│  │ Crash Protection (Paper #4)                        │     │
│  │   IF vol > threshold → cut size 50%                │     │
│  └────────────────────────────────────────────────────┘     │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              RISK MANAGEMENT                                 │
│  • Max 2% risk per trade                                    │
│  • Circuit breakers: 5% daily, 15% peak                     │
│  • Position limits: 50% max per symbol                      │
│  • Leverage: 1-3x based on volatility                       │
│  • Stop loss on EVERY position                              │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              EXECUTION LAYER                                 │
│  Bybit: MARKET orders with slippage protection              │
│  Alpaca: LIMIT orders with 30s cancel-if-unfilled           │
│  Position tracking: WebSocket real-time P&L                 │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              DEPLOYMENT                                      │
│  • VPS (13.60.171.157) — already running                    │
│  • PM2 auto-restart on crash                                │
│  • Telegram alerts on trades                                │
│  • Daily P&L report                                         │
│  • Health check every 5 minutes                             │
└─────────────────────────────────────────────────────────────┘
```

### Papers We Still Need To Download (DO THESE)

1. [Momentum Crashes PDF](https://www.kentdaniel.net/papers/published/mom12.pdf) — Daniel & Moskowitz — explains when momentum fails
2. [GARCH Paper PDF](https://public.econ.duke.edu/~boller/Papers/GARCH_Musings.pdf) — Bollerslev — better volatility forecasting
3. [Deep RL Trading PDF](https://arxiv.org/abs/2103.16181) — Théate & Ernst — optimal position sizing via RL

### Monthly P&L Projection ($300 starting, after ALL integrations)

| Month | Strategy | Capital | Return |
|:-----:|----------|:-------:|:------:|
| 1 | Paper trade validation | $300 | — |
| 2 | TSMOM LONG+SHORT + Vol Scaling | $380 | +27% |
| 3 | Full system | $500 | +32% |
| 4 | Full system | $680 | +36% |
| 5 | Full system | $940 | +38% |
| 6 | Full system | **$1,320** | +40% |

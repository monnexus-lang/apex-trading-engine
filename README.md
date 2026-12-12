# Apex Trading Engine — Multi-Expert AI Trading System

> **Status:** experimental research prototype. Paper/testnet first; not
> financial advice.

A multi-agent AI trading system that orchestrates 15 specialist agents — each with a specific domain expertise — to make automated trading decisions through ensemble consensus.

## How It Works

The system implements a **chief quant** pattern: 14 specialist AI agents each analyse the market from their domain, then a lead orchestrator aggregates their verdicts and makes the final call.

### The Agent Team

| Agent | Domain | Real-World Reference |
|-------|--------|---------------------|
| Chief Quant AI | Orchestrator | Lead portfolio manager |
| Research AI | Strategy discovery | Moskowitz, Ooi, Pedersen (2012) |
| Regime AI | Market state detection | HMM + Jump Models |
| Volatility AI | Risk forecasting | Moreira & Muir (2019), Bollerslev GARCH |
| Momentum AI | Trend signals | Time Series Momentum |
| Mean Reversion AI | Counter-trend | Statistical arbitrage |
| Sentiment AI | News/social analysis | Barberis, Shleifer, Vishny |
| Execution AI | Order routing | Avellaneda & Stoikov |
| Risk AI | Circuit breakers | Daniel & Moskowitz crash protection |
| Position Sizing AI | Allocation | Kelly Criterion, Risk Parity |
| Data Cleaning AI | Missing data, outliers | Statistical validation |
| Backtest AI | Strategy validation | Walk-forward, Monte Carlo |
| Monitoring AI | Health checks | Real-time alerting |
| Security AI | Credential safety | .env, encryption |
| Validation AI | Final gatekeeper | Consensus enforcement |

### Consensus Rules

- 2/3 agent agreement required for regime changes
- Risk, Security, Data Cleaning, and Monitoring agents have **veto power** — any rejection blocks the trade
- Chief Quant cannot override Validation AI
- All decisions logged with agent-by-agent breakdown

## Architecture

```
DATA LAYER: yfinance ↔ Alpaca ↔ Bybit API
    ↓
FEATURE ENGINE: Returns, Vol, RSI, ADX, GARCH, Microstructure
    ↓
REGIME DETECTION (ENSEMBLE): HMM + Jump Model + GARCH Vol → Consensus
    ↓
SIGNAL GENERATION: Momentum + Mean Reversion + Sentiment
    ↓
RISK & EXECUTION: Position Sizing + Circuit Breakers + Optimal Execution
    ↓
TRADE: Approved ↔ Blocked (with full audit trail)
```

## Academic Foundation

This project implements peer-reviewed quantitative finance research:

- **Moskowitz, Ooi, Pedersen (2012)** — Time Series Momentum across 58 assets
- **Moreira & Muir (2019)** — Volatility-Managed Portfolios
- **Bollerslev (1986)** — GARCH(1,1) volatility forecasting
- **Daniel & Moskowitz (2016)** — Momentum crash protection
- **Shu, Yu, Mulvey (2024)** — Statistical Jump Models for regime detection

## Quick Start

```bash
pip install -r requirements.txt
python main.py --backtest --symbols BTC-USD,ETH-USD
python main.py --dry-run
python main.py --dashboard
```

## Project Structure

```
apex-trading-engine/
├── core/              # Chief quant, ML signals, feature engineering
├── strategies/        # MA crossover, best strategy selection
├── main.py            # Entry point
├── main_simple.py     # Simplified runner
└── AI_BLUEPRINTS.md   # Full 15-agent specification
```

## Disclaimer

**Not financial advice.** Research and educational project only. Trading,
especially leveraged trading, involves real risk and can lose some or all of
your money. Backtests are hypothetical, can overfit, and do not guarantee
future performance. Use backtesting and paper/testnet trading first, and never
commit real API keys, bot tokens or server details — use environment
variables or a local, git-ignored `.env` file. Any credential that has been
committed publicly should be revoked and rotated.


## License

MIT

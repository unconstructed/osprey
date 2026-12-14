# Self-Custody Algo Trading App

*Living docs. Started 2026-11-18. Direction changed 2026-11-19 to a lean self-custody launch; the brokerage (CaaS partner) version moved to a later track.*

An **iOS and Android** crypto app where users own their wallet and our strategies trade inside it. Each user gets a wallet in the app that only they control (Face ID, no seed phrase). They add cash with Apple Pay, a debit card or a bank transfer, our strategies trade in their wallet automatically or with one-tap approval, and they cash out to their bank anytime. **We never hold customer money.**

## Docs

| Doc | What's in it |
|---|---|
| [Features](features.md) | What the app does and offers, full feature catalog by area, tab and phase, key flows, what it doesn't do |
| [Product](product.md) | Concept, who holds what, how a trade flows, trading modes, the auto-trading permission, strategies by risk level, ranked features, features by phase, mobile app |
| [Technical](technical.md) | Architecture, trade router, auto-trading permission, launch chain, wallets, rule engine, Nautilus engine, database, phased AWS hosting, agent team rules |
| [Repositories](repos.md) | The three repos (Strategy Lab, platform monorepo, infrastructure), what each holds, who changes it, and how an approved strategy gets from the lab to production |
| [Business](business.md) | Partners and call questions, revenue, app store rules, regulation, accepted risks, compliance checklist, later brokerage track |
| [Strategy Lab](../../AGENTS.md) | Guide for the coding agents (repo root): NautilusTrader setup, data, mass simulation, validation gates, prediction models ([research methods](../../research-methods.md)) |

## Decisions

| Topic | Decision | See |
|---|---|---|
| Direction | **Lean self-custody launch:** users own their wallets; we provide strategies and auto-trading. Brokerage version through a CaaS partner moved to a later track | [Product](product.md#concept) |
| Platforms | Native mobile apps for **iOS and Android** | [Product](product.md#mobile-app) |
| Mobile framework | React Native + Expo (one codebase, both stores) | [Product](product.md#framework) |
| Wallets and login | **Privy**: user-owned embedded wallets, Face ID passkey, no seed phrase; also handles login (replaces Cognito). Turnkey as the alternative | [Technical](technical.md#wallets-and-login) |
| Launch chain | **Base**: USDC as the cash balance, cbBTC for bitcoin, low fees, network fees sponsored; swaps through the 0x aggregator | [Technical](technical.md#launch-chain-and-trading) |
| Money in and out | Licensed ramp partners: Coinbase Onramp/Offramp and MoonPay | [Business](business.md#ramp-partners) |
| Trading modes | Every strategy, rule and "hold this mix" runs on **Auto-trade** or **Approve each trade**, chosen by the user. Auto-trade is available at launch for our strategies and customer rules; "hold this mix" runs in either mode too (owner, 2026-11-20) | [Product](product.md#trading-modes) |
| Auto-trading permission | User-granted, revocable signer on the user's wallet, enforced by the wallet provider: swaps only, allowed coins only, amount caps, money can never leave the wallet, 90-day expiry | [Technical](technical.md#auto-trading-permission) |
| Trading engine | **NautilusTrader only** (v2, pinned): backtest, paper and live with the same strategy code; one instance per strategy | [Technical](technical.md#engine) |
| Strategy research | Strategy Lab (repo root): Optuna search, walk-forward and purged cross-validation, Deflated Sharpe and overfitting checks, MLflow tracking; prediction models for volatility, regime and ranking | [Strategy Lab](../../AGENTS.md) |
| Engine vs. user trades | Nautilus decides *what* to trade on its own paper model account and sends a signal; our trade router sizes and executes each user's swap. Nautilus never touches user wallets. For customers off a strategy's default settings, see [Strategy settings](technical.md#strategy-settings) (proposed; needs an owner decision) | [Technical](technical.md#who-does-what-nautilus-vs-the-trade-router) |
| Customer-built strategies | Rules stored as small versioned records (data, not code), run by one shared rule engine. Simple mode at launch; advanced mode with backtests in Phase 2 (paid tier). No customer-written code | [Technical](technical.md#customer-rules-and-advanced-mode) |
| Strategy settings | Customers can adjust a strategy's settings (for Steady: crypto share, BTC/ETH split, drift band, check frequency, loss limit). Each has a default and an approved range (tested by the lab, approved by the owner; in AGENTS.md since 2026-11-20, owner: "yes to 1"); the risk level's limits cap it; past the range it becomes the customer's own rule (proposed; director report decision 6, open) | [Features](features.md#adjustable-strategy-settings) |
| Strategy lineup | Five risk levels customers choose themselves (owner, 2026-11-25): Cash-first (new; working name), Steady (rebalancing), Balanced (dip buying), Bold (momentum), Explorer (new; working name). Each level offers recommended starting points that customers adjust within its limits. Coins limited to tokens with deep trading on Base. No leverage or shorting at any level | [Product](product.md#strategies-by-risk-level) |
| "Hold this mix" (Steady) | A **self-directed tool** like recurring buys, not one of our strategies (owner, 2026-11-20). The customer picks the crypto share, BTC/ETH split and a drift band (capped by Steady's "a few trades a month"; the customer sets the number and the app recommends one); the app trades back to the mix when BTC or ETH leaves the band or a Steady limit is hit, and optionally on a long reset schedule. It runs on Auto-trade or Approve, the customer's choice, and their loss limit pauses it (owner, 2026-11-20). No claim it beats anything; the backtested worst fall for the mix is shown, labeled hypothetical. **Owner, 2026-12-14** (after the rerun with measured fees on NautilusTrader; [record](../../reports/director/2026-12-14-owner-answers-hold-mix-fees.md)): one default for every wallet size, 50% with at most 1 rebalance in any 30 days; the customer can pick any band and cap and sees its risk in a line or two; no swap under 10 USD unless the customer switches the minimum off ([Features](features.md#hold-this-mix)). **Owner, 2026-11-22** (defaults replaced on 2026-12-14): a default that depends on wallet size (asked twice; "Tighter for small wallets" supersedes the first answer, "Same for everyone"): wallets up to 5,000 USD default to a 30% drift band with at most 2 rebalances in any 30 days, larger wallets to 50% with at most 1, and customers can still pick either band and any cap up to 2 (since 2026-11-26 also 4, 8 or no cap: [record](../../reports/director/2026-11-26-owner-answer-hold-mix-cap-choices.md)); a hard Steady limit of at most 2 rebalances in any 30 days for this tool only, not our strategies, which never holds back a trade that fixes a Steady limit, and so no band tighter than 30% (the lab's reading: only the 30% and 50% bands are offered); and any mix is allowed (the lab reads this as any mix the Steady limits allow), but one that fell more than 35% in the past is shown as Balanced or Bold, not Steady ([record](../../reports/director/2026-11-22-owner-answers-hold-mix.md)). The numbers are SCOUTING (2017-2022, in-sample, placeholder costs) and are rechecked with measured Base costs before customers see them; the study simulated 500, 5,000 and 50,000 USD wallets only, so the 5,000 USD line is the owner's choice. Steady's own tested strategy is still to be found: the first rebalancing study found no edge (SCOUTING) | [Features](features.md#hold-this-mix) |
| Backend language | Python (FastAPI), matching NautilusTrader | [Technical](technical.md#architecture) |
| Database | Shared PostgreSQL with per-user Row-Level Security, append-only ledger mirroring the chain, Redis; price history in date-partitioned Postgres tables | [Technical](technical.md#database) |
| Hosting | AWS, phased: lean launch on ECS Fargate, RDS Multi-AZ, SQS, KMS; upgrades only when load calls for it; infrastructure as code | [Technical](technical.md#hosting) |
| Legal review | Skipped before launch by owner decision; risks and mitigations recorded | [Business](business.md#accepted-risks) |
| Later track | Brokerage version through a CaaS partner (Alpaca first) for bank-deposit users and stocks | [Business](business.md#later-brokerage-track) |
| Build team | AI agent team builds and maintains; owner personally reviews risk, trade router and permission code | [Technical](technical.md#agent-team-rules) |

## Roadmap

| Step | What | See |
|---|---|---|
| 1 | Strategy Lab: NautilusTrader set up, historical data in the catalog, the three launch strategies built, mass simulation and validation | [Strategy Lab](../../AGENTS.md) |
| 2 | Approved strategies run on paper model accounts; optionally small amounts of own money | [Product](product.md#strategies-by-risk-level) |
| 3 | Privy set up: login, embedded and smart wallets, gas sponsorship, signers and policies, on Base Sepolia testnet | [Technical](technical.md#wallets-and-login) |
| 4 | Backend foundations (Phase 1 hosting): AWS accounts, RDS Postgres, Redis, SQS, KMS, S3 Object Lock, infrastructure as code | [Technical](technical.md#phase-1-launch) |
| 5 | Trade router, 0x swap builder, risk engine, auto-trading permission, chain watcher; testnet first | [Technical](technical.md#architecture) |
| 6 | Ramp integrations in sandbox: Coinbase Onramp/Offramp and MoonPay | [Business](business.md#ramp-partners) |
| 7 | Mobile app MVP (React Native + Expo) against testnet | [Product](product.md#mobile-app) |
| 8 | Disclosures, terms, permission screen wording, app store review package | [Business](business.md#compliance-checklist) |
| 9 | Closed beta via TestFlight / Play internal testing on Base mainnet, small limits | [Product](product.md#release-process) |
| 10 | App Store and Google Play submission, public launch | [Business](business.md#app-store-rules) |

## Open questions

- [ ] Apple review: will in-app swaps be treated as exchange features under Guideline 3.1.5? How do comparable self-custody wallets get approved?
- [ ] Ramp partners: fees, state coverage, and which to use for buying vs. cashing out (Coinbase Offramp needs a Coinbase account; MoonPay selling isn't available in Louisiana, Texas or New York)
- [ ] Which auto-trading policy conditions Privy enforces natively (contract, calldata, token, amount, expiry)
- [ ] Final coin list per risk level on Base
- [ ] Steady limits: tighten them? The drawdown budget is set (35%; owner, 2026-11-21). For our Steady strategies the limits and the budget together set how much crypto a customer can pick (see [Features: Adjustable strategy settings](features.md#adjustable-strategy-settings)). For "hold this mix" the budget sets each mix's label instead (owner, 2026-11-22)
- [ ] "Hold this mix": if no Steady strategy of ours passes by launch, does Steady launch with the tool only? See [Features: open questions](features.md#open-questions-that-change-the-feature-set)
- [ ] "Hold this mix": what is still open after the owner's answers of 2026-11-22 ([record](../../reports/director/2026-11-22-owner-answers-hold-mix.md)). See [Features: open questions](features.md#open-questions-that-change-the-feature-set).
  - **Decided that day**, on the lab's simulation ([RESULTS.md](../../research/hold-mix-cap/RESULTS.md); SCOUTING: reference engine, placeholder costs, 2017-2022 data only):
    - a default by wallet size (Q1 asked again: "Tighter for small wallets"; replaced on 2026-12-14 by 50% with a cap of 1 for every wallet size): a 30% drift band with at most 2 rebalances in any 30 days for wallets up to 5,000 USD, and 50% with at most 1 above ([Features](features.md#the-recommended-cap-and-drift-band));
    - a hard Steady limit of at most 2 rebalances in any 30 days, for this tool only, with limit fixes exempt. It is read from `config/risk_levels.yaml`, and no band tighter than 30% is offered (the lab's reading: only the 30% and 50% bands) ([Features](features.md#steadys-trade-limit-for-this-tool));
    - a mix that fell more than 35% in the past is shown as Balanced or Bold, not Steady.
  - **Still open about the label** ([Features](features.md#the-risk-label-of-a-mix)): which number decides it; where Balanced ends and Bold begins (both budgets TBD); Balanced's required stop-loss; Bold's empty coin list; and whether the tool works the same way under those labels.
  - **Still open otherwise:** whether a sell-only limit fix may go through during a pause; what happens to a wallet's default when the wallet crosses 5,000 USD (proposal: set when the tool is set up, never changed by the app afterwards, and the customer can change it); and the recheck of both defaults with measured Base costs before customers see them.
- [x] Strategy settings: a per-customer decision check outside Nautilus, running the same decision library as the Nautilus strategy and pinned by a parity test (owner, 2026-11-25, option B). See [Technical: Strategy settings](technical.md#strategy-settings)
- [ ] Subscription price, given gas sponsorship, Privy and RPC costs
- [ ] Subscriptions: in-app purchase only, or also US web checkout?
- [ ] Fee model: subscription only, or also a small swap fee later
- [ ] App name and brand
- [ ] Parked legal questions (not blocking): see [Business: Open legal questions](business.md#open-legal-questions-not-blocking)

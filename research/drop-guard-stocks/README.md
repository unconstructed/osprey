# drop-guard-stocks (S2)

Does a drop guard (part of the stocks to T-bills once the mix is X below its high; back when the market's trend turns
up) protect stock gains from the big falls, after costs, with fewer trades than S1's trend switch?

- Plan: [PLAN.md](PLAN.md), frozen 2026-12-14, SHA-256 `297bde05695912dba8d263720583dd9250df54f40221b8e871f3c0021a0d65ef`.
- Data: 1976 on (owner, 2026-12-14), snapshot `d5c95c2ed84803df`.
- Validate-window looks used: 0 (2015-2019 kept for S2 by the owner). Test window: not opened.
- Run 0 (2026-12-15, `6d871a5`): **NOT A CANDIDATE**: [RESULTS.md](RESULTS.md). It cut both big crashes and rarely
  whipsawed, but lost 3 points a year against holding, did not beat a plain mix per unit of risk, and its timing was
  not clear of luck (p 0.096, strict DSR 0.75). Validate look not earned; 2015-2019 still unread.

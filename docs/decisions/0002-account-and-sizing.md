# ADR 0002: separate demo account, terminal and sizing balance

Status: accepted (John, 2 Dec 2026).

## Decision

| Item | Value |
| --- | --- |
| Account | HFM Demo Premium 57576117, HFMarketsKE-Demo2, USD, 1:100, hedging (verify, 2 Dec) |
| Why Premium | Demo Zero is MT4-only in Kenya; MT5 is required by the Python bridge |
| Terminal | Portable copy at `C:\MT5\VundiZones\`, never Bot 1's terminal |
| Balance | $5,000 (HFM's smallest option) |
| Sizing | As if the balance were $1,000: $10 per trade (1%), $30 day stop (3%), stop after 2 losses in a row |
| Bot 1 guard | Login 57482159 is forbidden in settings and checks |

## Consequences

- The demo expires after 60 days: extend through support.ke@hfm.com or reopen ~10 days before;
  the account number is a setting, so the trade count carries over.
- At $10 risk, 0.01 lot of gold fits a stop of at most $10; wider gold signals are refused.
- The account is hedging (MT5 margin mode 2), so the one-position-per-symbol rule is enforced by Bot 2's own code, not by the broker.

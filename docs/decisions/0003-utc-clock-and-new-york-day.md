# ADR 0003: UTC inside the bot, forex day ends at New York 17:00

Status: accepted (stage 1, 2 Dec 2026).

## Context

Japheth's bot keeps naive EAT times. Its daily bars are built with a fixed 1 h offset, which
pandas 3 ignores for "1D" (his test `test_h4_and_daily_open_at_0100_eat` fails), and a fixed
EAT day boundary drifts against the broker's daily candle when US daylight saving changes.

## Decision

All timestamps are naive UTC. MT5 server time is converted with the measured EU/US daylight-saving
rule. The forex day runs from New York 17:00 to 17:00 (21:00 or 22:00 UTC) and is labelled by the
date it ends on. Japheth's 02:00-22:00 EAT entry window becomes 23:00-19:00 UTC.

## Consequences

Daily bars, value areas and day stops follow the broker's day in both seasons. EAT and China
times appear only in messages and reports.

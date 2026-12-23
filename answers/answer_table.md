| Question | Answer | Query file |
|---|---|---|
| How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders | `sql/q01.sql` |
| What is net GMV by city since launch, ranked? | Bengaluru: INR 32,123,771.74; Mumbai: INR 29,164,027.49; Gurugram: INR 17,017,372.66; Hyderabad: INR 16,815,852.52 | `sql/q02.sql` |
| What share of orders since launch are night orders? | 16.89% of since-launch delivered orders | `sql/q03.sql` |
| What is AOV for night and day orders since launch? | night: INR 475.08 (n=29,343); day: INR 575.30 (n=144,383) | `sql/q04.sql` |
| What is the on-time percentage for night and day orders since launch? | night: 80.31% (n=29,343); day: 66.58% (n=144,383) | `sql/q05.sql` |
| What is contribution margin per order for night and day since launch? | night: INR -25.62 per order (n=29,343); day: INR 53.00 per order (n=144,383) | `sql/q06.sql` |
| Which city has the most negative night contribution margin per order? | Hyderabad: INR -56.49 per night order (n=5,061) | `sql/q07.sql` |
| What is the night repeat rate among customers with a night order? | 85.72% (7,687/8,968 night-ordering customers) | `sql/q08.sql` |
| What is refunded GMV as a percentage of GMV, night and day? | night: 2.72% (refunded GMV / GMV); day: 1.81% (refunded GMV / GMV) | `sql/q09.sql` |
| How many duplicate order rows were removed? | 3,702 duplicate order rows removed | `sql/q10.sql` |
| How many raw order rows have UTC timestamps? | 102,224 raw UTC-stamped order rows | `sql/q11.sql` |
| What are night orders per assigned user by experiment group and the lift? | Free delivery: 0.7467 orders/assigned user (n=21,098); control: 0.6501 (n=20,902); lift 14.85% | `sql/q12.sql` |

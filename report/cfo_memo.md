# CFO memo: midnight-to-4 AM delivery

**Decision:** Do not scale the free-delivery offer yet. Keep the night service as a measured pilot, fix the weakest city/hour economics, and retest a fee or basket threshold before expanding.

## Evidence

1. Night contribution is INR -25.62 per delivered order after rider, packaging, and every night-enabled store-night cost.
2. The weakest city is Hyderabad at INR -56.49 per night order.
3. Free delivery changes night orders per assigned user by 14.85% (95% bootstrap CI 10.18% to 19.58%). Total-margin ITT changes by INR -14.78 per assigned user (95% CI INR -19.23 to -10.38).

## Risks and what to monitor

This randomized test estimates the effect of free delivery among assigned users; it does not estimate the causal effect of night-service availability because both groups could order at night. Customer tenure differed by about 3 days at baseline (p=0.0088), so check a covariate-adjusted sensitivity before using the exact effect size. Monitor weekly assigned-user night orders, total orders and total contribution margin (including delivery-fee revenue), city/hour margin, AOV, repeat behaviour, and whether the lift persists after the novelty period. Interpret subgroup and weekly differences cautiously; the launch window is short, margins depend on the assumed all-night store schedule, and the fixed-cost allocation affects unit economics.

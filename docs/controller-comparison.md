# Controller comparison (simulated step response)

Step of 100 px, dt = 10 ms. Measures controller dynamics only (not on-target).

| Controller | Settle time (ms) | Overshoot (px) | Overshoot (%) | Final error (px) | Converged | Ticks |
|---|---|---|---|---|---|---|
| p | 110 | 0.00 | 0.0 | 0.000 | True | 800 |
| pid | 620 | 19.00 | 19.0 | 0.000 | True | 62 |
| interpolation | 580 | 0.00 | 0.0 | 0.000 | True | 800 |
| curve | 290 | 0.00 | 0.0 | 0.000 | True | 800 |

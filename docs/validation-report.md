# Validation report

- Timestamp: 2026-11-29T13:02:49Z
- Version: 0.1.0  (git 84741c1b3174)
- Config hash: 96b3ccf987028e9d19c8b43ce7c95165c800c42b55f424824dcff6208a8c5ea9
- Platform: Linux-6.8.0-1055-gke-x86_64-with-glibc2.41

**Summary: 27/27 passed, 0 failed.**

| Module | Check | Expected | Tolerance | Measured | Result |
|---|---|---|---|---|---|
| math | p_gain | 50.0 | 1e-6 | 50.000000 | PASS |
| math | deadzone | 0.0 | 0 | 0.000000 | PASS |
| math | p_convergence | converged, final<1px | - | converged=True, final=0.0000 | PASS |
| math | p_overshoot | 0.0 | 1e-6 | 0.000000 | PASS |
| math | pixel_to_counts | 50.0 | 1e-6 | 50.000000 | PASS |
| tracking | single_id_stable | 1 unique id | exact | 1 ids | PASS |
| tracking | occlusion_reappearance | same id | exact | same=True | PASS |
| tracking | two_targets_two_ids | 2 ids | exact | 2 ids | PASS |
| head | anatomical_offset | y=171.20 | 1e-6 | y=171.200000 | PASS |
| head | low_conf_rejected | head absent | - | has_head=False | PASS |
| head | smoothing_reduces_jitter | smooth_std < raw_std | - | smooth=1.028 raw=3.482 | PASS |
| head | shape_completion_top | head_y error<1px | 1.0 | err=0.00px, conf=0.873 | PASS |
| target | nearest | id=2 | exact | id=2 | PASS |
| target | zone_excludes | id=2 | exact | id=2 | PASS |
| target | lock_then_switch | lock then switch | - | locked->id2 | PASS |
| detection | single_bbox_width | 40 +/-3 | 3px | n=1, w=41.0 | PASS |
| detection | multi_count | 3 | exact | 3 | PASS |
| detection | occluded_lower_conf | < 0.9 | - | 0.620 | PASS |
| pipeline | static_activation | act>0.5, valid, match>0.9 | - | act=0.99, match=1.00 | PASS |
| pipeline | moving_detection | match>0.8, act>0.3 | - | match=1.00, act=0.99 | PASS |
| pipeline | multi_tracks | 3 ids, match>0.95 | exact | 3 ids, match=1.00 | PASS |
| pipeline | disappear_lost | invalid + target_lost | - | valid=False, state=target_lost | PASS |
| pipeline | reappear_same_id | stability=1.0 | - | stability=1.0 | PASS |
| pipeline | resolution_change | 300 frames, match>0.9, 1 id | - | n=300, match=1.00, ids=1 | PASS |
| pipeline | long_session | 2000 frames, match>0.9, <=2 ids | - | n=2000, match=0.97, ids=2 | PASS |
| pipeline | no_hold_no_activation | act=0.0 | 1e-9 | act=0.000 | PASS |
| pipeline | stale_rejected | dropped=True | - | dropped=True | PASS |

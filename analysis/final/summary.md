# IoTScal-NALO - results of the campaign

960 runs, 10 approaches, N in [2, 4, 8].

## Comparison with IoTScal-CoM and IoTScal-ALO
- **nalo_vs_no_collab_N2**: +9.43 pts [+6.26, +12.60] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_com_N2**: +17.78 pts [+12.58, +22.98] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_alo_N2**: +1.06 pts [+0.09, +2.04] (p=0.0342 *, n=24)
- **nalo_vs_no_collab_N4**: +7.22 pts [+4.73, +9.71] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_com_N4**: +16.42 pts [+11.35, +21.49] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_alo_N4**: +2.63 pts [+1.52, +3.74] (p=0.0001 *, n=24)
- **nalo_vs_no_collab_N8**: +4.31 pts [+2.83, +5.79] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_com_N8**: +10.11 pts [+6.84, +13.37] (p=0.0000 *, n=24)
- **nalo_vs_iotscal_alo_N8**: +1.59 pts [+0.85, +2.33] (p=0.0002 *, n=24)
- **rho0.8_nalo_vs_iotscal_alo**: +0.09 pts [-0.09, +0.26] (p=0.3150 ns, n=24)
- **rho0.8_nalo_vs_iotscal_com**: +0.77 pts [+0.02, +1.53] (p=0.0448 *, n=24)
- **rho0.8_overloaded_CSE_nalo_vs_iotscal_alo**: -0.02 pts [-0.48, +0.44] (p=0.9411 ns, n=24)
- **rho1.3_nalo_vs_iotscal_alo**: +2.60 pts [+1.32, +3.88] (p=0.0003 *, n=24)
- **rho1.3_nalo_vs_iotscal_com**: +19.13 pts [+16.35, +21.90] (p=0.0000 *, n=24)
- **rho1.3_overloaded_CSE_nalo_vs_iotscal_alo**: +5.70 pts [+2.57, +8.84] (p=0.0010 *, n=24)
- **rho2.0_nalo_vs_iotscal_alo**: +2.60 pts [+1.88, +3.32] (p=0.0000 *, n=24)
- **rho2.0_nalo_vs_iotscal_com**: +24.41 pts [+22.38, +26.43] (p=0.0000 *, n=24)
- **rho2.0_overloaded_CSE_nalo_vs_iotscal_alo**: +6.38 pts [+3.33, +9.42] (p=0.0002 *, n=24)
- **sla_N2_iotscal_alo**: 46.5 ± 7.8
- **sla_N2_iotscal_com**: 29.8 ± 12.4
- **sla_N2_nalo**: 47.5 ± 7.5
- **sla_N2_no_collab**: 38.1 ± 9.6

## RQ1 - two CSEs on two nodes
- **gain_vs_no_collab_rho0.8**: +1.09 pts [-1.08, +3.26] (p=0.2734 ns, n=8)
- **vs_central_rho0.8**: -0.17 pts [-0.50, +0.16] (p=0.2660 ns, n=8)
- **overloaded_CSE_gain_rho0.8**: +2.26 pts [-1.40, +5.91] (p=0.1882 ns, n=8)
- **gain_vs_no_collab_rho1.3**: +18.09 pts [+15.59, +20.60] (p=0.0000 *, n=8)
- **vs_central_rho1.3**: +21.80 pts [+17.99, +25.61] (p=0.0000 *, n=8)
- **overloaded_CSE_gain_rho1.3**: +33.19 pts [+29.72, +36.67] (p=0.0000 *, n=8)
- **gain_vs_no_collab_rho2.0**: +9.11 pts [+7.36, +10.86] (p=0.0000 *, n=8)
- **vs_central_rho2.0**: +18.63 pts [+16.09, +21.17] (p=0.0000 *, n=8)
- **overloaded_CSE_gain_rho2.0**: +16.43 pts [+14.70, +18.15] (p=0.0000 *, n=8)

## RQ2 - scaling to four and eight CSEs
- **level**: 1.3
- **nalo_vs_central_N2**: +21.80 pts [+17.99, +25.61] (p=0.0000 *, n=8)
- **decision_N2**: +17.76 ms [+16.24, +19.28] (p=0.0000 *, n=8)
- **overloaded_CSE_gain_N2**: +33.19 pts [+29.72, +36.67] (p=0.0000 *, n=8)
- **nalo_vs_central_N4**: +6.14 pts [+4.62, +7.67] (p=0.0000 *, n=8)
- **decision_N4**: +27.17 ms [+24.60, +29.74] (p=0.0000 *, n=8)
- **overloaded_CSE_gain_N4**: +46.10 pts [+42.18, +50.02] (p=0.0000 *, n=8)
- **nalo_vs_central_N8**: +3.14 pts [+1.76, +4.51] (p=0.0010 *, n=8)
- **decision_N8**: +15.65 ms [+13.96, +17.35] (p=0.0000 *, n=8)
- **overloaded_CSE_gain_N8**: +48.29 pts [+43.57, +53.01] (p=0.0000 *, n=8)

## RQ3 - several hotspots and the herd effect
- **peak_rho_nalo_vs_noresv**: -0.77 [-0.91, -0.63] (p=0.0000 *, n=8)
- **helper_sla_nalo_vs_noresv**: +33.29 pts [+31.89, +34.70] (p=0.0000 *, n=8)
- **peak_rho_central_alo**: 2.80 ± 0.11
- **peak_rho_iotscal_alo**: 2.08 ± 0.11
- **peak_rho_nalo**: 1.13 ± 0.04
- **peak_rho_nalo_noresv**: 1.90 ± 0.12
- **peak_rho_power_of_two**: 1.66 ± 0.07

## RQ4 - effect of the network delay
- **ehealth_nalo_vs_central_d0**: +8.15 pts [+6.04, +10.25] (p=0.0000 *, n=8)
- **ehealth_nalo_vs_central_d5**: +7.44 pts [+5.94, +8.94] (p=0.0000 *, n=8)
- **ehealth_nalo_vs_central_d20**: +5.91 pts [+5.26, +6.56] (p=0.0000 *, n=8)
- **ehealth_nalo_vs_central_d50**: +6.83 pts [+5.39, +8.27] (p=0.0000 *, n=8)

## RQ5 - failures
- **sla_after_S5_central_alo**: 37.8 ± 1.7 %
- **sla_after_S5_iotscal_alo**: 43.4 ± 2.3 %
- **sla_after_S5_nalo**: 43.7 ± 2.2 %
- **S5_nalo_vs_iotscal_alo_after**: +0.24 pts [-2.36, +2.85] (p=0.8323 ns, n=8)
- **S5_nalo_vs_central_alo_after**: +5.90 pts [+3.75, +8.05] (p=0.0003 *, n=8)
- **sla_after_S6_central_alo**: 56.2 ± 2.0 %
- **sla_after_S6_iotscal_alo**: 58.5 ± 1.8 %
- **sla_after_S6_nalo**: 59.3 ± 1.9 %
- **S6_nalo_vs_iotscal_alo_after**: +0.85 pts [-0.97, +2.67] (p=0.3061 ns, n=8)
- **S6_nalo_vs_central_alo_after**: +3.10 pts [+1.24, +4.95] (p=0.0056 *, n=8)

## RQ6 - cost and stability of the orchestration
- **messages_per_s_N2**: 3.26 ± 0.60
- **messages_per_s_N4**: 6.83 ± 1.02
- **messages_per_s_N8**: 10.12 ± 0.85
- **decision_ms_N2**: 13.45 ± 3.31
- **decision_ms_N4**: 21.59 ± 5.45
- **decision_ms_N8**: 16.13 ± 3.64
- **shared_parts_pct**: 59.7 ± 12.9

## RQ7 - what the Orchestration Manager brings
- **sla_pct_N4**: -0.66 [-1.98, +0.66] (p=0.2768 ns, n=8)
- **decision_ms_mean_N4**: -28.32 [-29.60, -27.04] (p=0.0000 *, n=8)
- **messages_per_s_N4**: -6.04 [-6.15, -5.94] (p=0.0000 *, n=8)
- **sla_pct_N8**: +0.02 [-1.06, +1.10] (p=0.9664 ns, n=8)
- **decision_ms_mean_N8**: -15.96 [-17.04, -14.88] (p=0.0000 *, n=8)
- **messages_per_s_N8**: -4.38 [-4.54, -4.22] (p=0.0000 *, n=8)

Differences are paired by repetition; a value reads `mean [low, high] (p, n)` with a 95% confidence interval and `*` when the paired t-test gives p < 0.05.
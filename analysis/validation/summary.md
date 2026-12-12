# IoTScal-NALO - results of the campaign

360 runs, 10 approaches, N in [2, 4, 8].

## Comparison with IoTScal-CoM and IoTScal-ALO
- **nalo_vs_no_collab_N2**: +6.69 pts [-0.21, +13.59] (p=0.0557 ns, n=9)
- **nalo_vs_iotscal_com_N2**: +14.10 pts [+5.24, +22.96] (p=0.0063 *, n=9)
- **nalo_vs_iotscal_alo_N2**: +3.05 pts [-0.79, +6.88] (p=0.1047 ns, n=9)
- **nalo_vs_no_collab_N4**: +4.32 pts [-2.85, +11.49] (p=0.2019 ns, n=9)
- **nalo_vs_iotscal_com_N4**: +10.57 pts [+4.20, +16.95] (p=0.0050 *, n=9)
- **nalo_vs_iotscal_alo_N4**: +2.78 pts [-1.65, +7.22] (p=0.1861 ns, n=9)
- **nalo_vs_no_collab_N8**: +2.19 pts [-1.27, +5.65] (p=0.1823 ns, n=9)
- **nalo_vs_iotscal_com_N8**: +6.42 pts [+2.22, +10.63] (p=0.0078 *, n=9)
- **nalo_vs_iotscal_alo_N8**: +1.06 pts [-0.77, +2.89] (p=0.2181 ns, n=9)
- **sla_N2_iotscal_alo**: 45.1 ± 15.9
- **sla_N2_iotscal_com**: 34.1 ± 22.2
- **sla_N2_nalo**: 48.2 ± 14.6
- **sla_N2_no_collab**: 41.5 ± 16.9

## RQ1 - two CSEs on two nodes
- **gain_vs_no_collab_rho0.8**: +0.29 pts [-0.00, +0.59] (p=0.0514 ns, n=3)
- **vs_central_rho0.8**: +0.17 pts [-0.21, +0.55] (p=0.1927 ns, n=3)
- **overloaded_CSE_gain_rho0.8**: +0.49 pts [-0.01, +0.99] (p=0.0512 ns, n=3)
- **gain_vs_no_collab_rho1.3**: +17.77 pts [+5.91, +29.63] (p=0.0232 *, n=3)
- **vs_central_rho1.3**: +17.95 pts [+7.65, +28.24] (p=0.0173 *, n=3)
- **overloaded_CSE_gain_rho1.3**: +31.48 pts [+9.16, +53.79] (p=0.0261 *, n=3)
- **gain_vs_no_collab_rho2.0**: +2.02 pts [-9.44, +13.47] (p=0.5277 ns, n=3)
- **vs_central_rho2.0**: +15.50 pts [+1.60, +29.39] (p=0.0408 *, n=3)
- **overloaded_CSE_gain_rho2.0**: +14.74 pts [+5.22, +24.26] (p=0.0218 *, n=3)

## RQ2 - scaling to four and eight CSEs
- **level**: 1.3
- **nalo_vs_central_N2**: +17.95 pts [+7.65, +28.24] (p=0.0173 *, n=3)
- **decision_N2**: +13.48 ms [+9.89, +17.06] (p=0.0038 *, n=3)
- **overloaded_CSE_gain_N2**: +31.48 pts [+9.16, +53.79] (p=0.0261 *, n=3)
- **nalo_vs_central_N4**: +11.17 pts [+3.58, +18.75] (p=0.0240 *, n=3)
- **decision_N4**: +22.33 ms [+19.45, +25.21] (p=0.0009 *, n=3)
- **overloaded_CSE_gain_N4**: +51.86 pts [+46.58, +57.15] (p=0.0006 *, n=3)
- **nalo_vs_central_N8**: +2.25 pts [-1.91, +6.41] (p=0.1456 ns, n=3)
- **decision_N8**: +14.28 ms [+8.65, +19.92] (p=0.0083 *, n=3)
- **overloaded_CSE_gain_N8**: +43.68 pts [+25.15, +62.22] (p=0.0096 *, n=3)

## RQ3 - several hotspots and the herd effect
- **peak_rho_nalo_vs_noresv**: -0.68 [-1.22, -0.14] (p=0.0329 *, n=3)
- **helper_sla_nalo_vs_noresv**: +31.57 pts [+15.52, +47.63] (p=0.0137 *, n=3)
- **peak_rho_central_alo**: 2.52 ± 0.12
- **peak_rho_iotscal_alo**: 1.84 ± 0.85
- **peak_rho_nalo**: 1.08 ± 0.20
- **peak_rho_nalo_noresv**: 1.76 ± 0.65
- **peak_rho_power_of_two**: 1.66 ± 0.20

## RQ4 - effect of the network delay
- **ehealth_nalo_vs_central_d0**: +7.02 pts [+3.38, +10.66] (p=0.0142 *, n=3)
- **ehealth_nalo_vs_central_d5**: +8.53 pts [+4.91, +12.15] (p=0.0096 *, n=3)
- **ehealth_nalo_vs_central_d20**: +9.28 pts [+4.96, +13.60] (p=0.0115 *, n=3)
- **ehealth_nalo_vs_central_d50**: +6.36 pts [+3.23, +9.50] (p=0.0129 *, n=3)

## RQ5 - failures
- **recovery_S5_central_alo**: 6.66 ± 0.00 s (recovered in 33% of the runs)
- **sla_S5_central_alo**: 47.0 ± 6.3
- **recovery_S5_iotscal_alo**: 6.67 ± 0.00 s (recovered in 33% of the runs)
- **sla_S5_iotscal_alo**: 49.1 ± 6.1
- **recovery_S5_nalo**: 4.68 ± 0.00 s (recovered in 33% of the runs)
- **sla_S5_nalo**: 54.1 ± 5.7
- **recovery_S6_central_alo**: 2.66 ± 4.96 s
- **sla_S6_central_alo**: 57.8 ± 3.5
- **recovery_S6_iotscal_alo**: 8.01 ± 10.34 s
- **sla_S6_iotscal_alo**: 58.7 ± 7.3
- **recovery_S6_nalo**: 7.67 ± 63.55 s (recovered in 67% of the runs)
- **sla_S6_nalo**: 62.4 ± 5.8

## RQ6 - cost and stability of the orchestration
- **messages_per_s_N2**: 3.05 ± 1.19
- **messages_per_s_N4**: 6.56 ± 2.00
- **messages_per_s_N8**: 9.71 ± 1.59
- **decision_ms_N2**: 8.91 ± 4.97
- **decision_ms_N4**: 17.02 ± 9.31
- **decision_ms_N8**: 12.92 ± 6.00
- **shared_parts_pct**: 54.8 ± 31.1

## RQ7 - what the Orchestration Manager brings
- **sla_pct_N4**: -2.43 [-9.57, +4.71] (p=0.2809 ns, n=3)
- **decision_ms_mean_N4**: -21.26 [-27.83, -14.70] (p=0.0051 *, n=3)
- **messages_per_s_N4**: -5.52 [-6.53, -4.51] (p=0.0018 *, n=3)
- **sla_pct_N8**: -2.87 [-16.28, +10.54] (p=0.4541 ns, n=3)
- **decision_ms_mean_N8**: -12.97 [-19.24, -6.70] (p=0.0124 *, n=3)
- **messages_per_s_N8**: -3.88 [-5.23, -2.52] (p=0.0065 *, n=3)

Differences are paired by repetition; a value reads `mean [low, high] (p, n)` with a 95% confidence interval and `*` when the paired t-test gives p < 0.05.
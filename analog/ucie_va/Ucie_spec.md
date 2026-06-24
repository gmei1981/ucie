UCIe_Link_E2E_TB
├── TX_Module
│   ├── Data_Lane_TX[0:N-1]
│   ├── Clock_TX
│   ├── Valid_TX
│   ├── Track_TX
│   └── Sideband_TX
├── Channel_Model
│   ├── Short_Reach_Channel
│   ├── Long_Reach_Channel
│   └── Crosstalk_Model
├── RX_Module
│   ├── Data_Lane_RX[0:N-1]
│   ├── Clock_RX
│   ├── Valid_RX
│   ├── Track_RX
│   ├── Deskew_Per_Lane
│   ├── DLL_PI_Phase_Adjust
│   └── Sideband_RX
└── Test_Control
    ├── Pattern_Generator
    ├── BER_Checker
    ├── Jitter_Injector
    └── Phase_Noise_Model
📌 二、TX 模块规格（16 Gb/s，Standard Package）
参数	规格值	对齐来源
Data Lane TX Swing	0.4 V (min) ~ 0.85 V (max)	Table 5-3, PDF p.7
Fwd Clock TX Swing	0.4 V (单端)	Table 5-3
Incoming Clock Rise/Fall Time	0.1 ~ 0.25 UI	Table 5-3
Driver Pull-up/Pull-down Impedance	27 ~ 33 Ω	Table 5-3
1-UI Total Jitter	≤ 96 mUI (BER 1E-15)	Table 5-3
1-UI Deterministic Jitter	≤ 48 mUI	Table 5-3
Lane-to-Lane Skew Correction Range	±0.22 UI	Table 5-3, PDF p.7
Clock to Mean Data Training Accuracy	±0.07 UI	Table 5-3
Phase Adjustment Step	≤ 16 mUI	Table 5-3
TX Pad Capacitance	≤ 125 fF	Table 5-3, PDF p.8
TX De-emphasis (16 Gb/s)	-2.2 dB ± 0.5 dB	Table 5-4, PDF p.9
📌 三、Channel 模块规格（Standard Package）
参数	规格值	对齐来源
Short Reach Channel Length	10 mm	Excel, PDF p.5
Long Reach Channel Length	25 mm	Excel
Insertion Loss (VTF)	按 Equation 5-1/5-2	PDF p.20
Crosstalk (FEXT/NEXT)	≤ -20 dB @ Nyquist	PDF p.20
Eye Height @ RX	≥ 40 mV	Table 5-10, PDF p.18
Eye Width @ RX	≥ 0.65 UI	Table 5-10
📌 四、RX 模块规格（16 Gb/s）
参数	规格值	对齐来源
RX Input Impedance	45 ~ 55 Ω	Table 5-5, PDF p.11
Data/Clock Total Differential Jitter	≤ 0.03 UI (30 mUI)	Table 5-5, PDF p.11
Lane-to-Lane Skew (pre-deskew)	≤ 0.12 UI	Table 5-5
Phase Error (post-training)	≤ 0.04 UI	Table 5-5
Per-Lane Deskew Adjustment Step	≤ 16 mUI	Table 5-5
RX Pad Capacitance	≤ 125 fF (16 Gb/s)	Table 5-5
RX Voltage Sensitivity	≤ 40 mV	Table 5-5
RX Equalization (CTLE)	1st order, peaking ≥ 3.6 dB @ 8 GHz	PDF p.14, ucie设计.pdf p.2
📌 五、时钟模块规格（Forwarded Clock）
参数	规格值	对齐来源
Clock Frequency @ 16 Gb/s	16 GHz (half-rate) 或 8 GHz (quarter-rate)	Table 5-8, PDF p.15
Phase-1 / Phase-2	90° / 270°	Table 5-8
Deskew Requirement	Required	Table 5-8
DLL + PI Phase Adjustment	≤ 16 mUI step	PDF p.15
DCC (Duty Cycle Correction)	±0.02 UI	Table 5-3
📌 六、Sideband 模块规格
参数	规格值	对齐来源
Sideband Speed	800 MT/s	Excel
VCCAON	0.65 V	Excel
TX Swing	0.8 * VCCAON	Excel
VIH / VIL	0.7 / 0.3 * VCCAON	Excel
Setup/Hold Time	200 ps	Excel
🧪 七、VerilogA 模块接口定义（建议）
每个模块应实现以下接口（示例）：

verilog
module TX_Data_Lane #(
  parameter real Swing = 0.4,
  parameter real Zout = 30,
  parameter real Jitter_UI = 0.096
) (
  output vout,
  input  din,
  input  clk,
  input  deemphasis_coeff
);
verilog
module Channel_Model #(
  parameter real Length_mm = 10,
  parameter real IL_dB_per_mm = 0.5
) (
  input  vin,
  output vout
);
verilog
module RX_Data_Lane #(
  parameter real Zin = 50,
  parameter real Deskew_Step_mUI = 16
) (
  input  vin,
  input  clk,
  input  deskew_phase,
  output dout
);
✅ 八、仿真验证目标
测试项	指标
眼图张开度	≥ 40 mV / 0.65 UI
BER	≤ 1E-15
Deskew 收敛性	≤ 0.04 UI residual
抖动容限	≤ 96 mUI injected
训练收敛时间	≤ 1 μs

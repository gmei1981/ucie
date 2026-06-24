# UCIe 16G PHY with SMIC28HKCPlus Implementation Plan
## VerilogA + Spectre Mixed-Signal Simulation Flow

---

## 1. SMIC28 PDK Summary

| Category | Available Resources |
|----------|-------------------|
| **PDK Path** | `/home/lib/SPDK28HKCPlusLG_0925_OA_CDS_V1.0_0/smic28hkcPluslg_0925_1P8M_7Ic_1TMc_ALPA1_oa_cds_2018_07_04_v1.0_0` |
| **MOSFET Model** | BSIM4 v4.5, Spectre format |
| **Core Devices** | n09_ckt, p09_ckt (SVT); nhvt09_ckt, phvt09_ckt (HVT); nlvt09_ckt, plvt09_ckt (LVT); nulvt09_ckt, pulvt09_ckt (uLVT) |
| **VDD** | 0.9V core, 2.5V IO |
| **Corners** | TT, SS, FF, SNFP, FNSP (conventional); TTG, SSG, FFG, SFG, FSG (global var); MOS_MC (Monte Carlo) |
| **Noise Corners** | noise_tt, noise_worst, noise_best (flicker noise) |
| **Temp Range** | -40°C to 125°C |
| **Passives** | MOM cap (~2 fF/μm²), poly resistor (±15% 3σ), varactor, diode, ESD |
| **Mismatch** | Local (mismod) + Global (globalmod) + Total (totalmod) |
| **Spectre** | v20.1.0.068 available |

---

## 2. Three-Tier Implementation Strategy

### Tier 1: SMIC28-Parameterized VerilogA (Behavioral + Process)
**Goal**: Enhance existing .va models with SMIC28-specific device parameters

Each VerilogA model gets SMIC28 process parameters:
- **fT**: NMOS=63GHz, PMOS=36GHz @ 27°C (de-rated per temperature)
- **gm/id**: NMOS_max=33.3 S/A, PMOS_max=~18 S/A
- **Vth**: NMOS=0.48V, PMOS=~0.45V @ 27°C
- **Mismatch**: σ_Vth = Avt/√(W·L), Avt≈3 mV·μm
- **Flicker noise**: Kf, Af parameters from noise_worst/noise_best corners
- **Output impedance**: ro ∝ L/(Id·λ), λ≈0.1 V⁻¹
- **Parasitics**: Cgg, Cgd, Cds from BSIM4 model

### Tier 2: Spectre Schematic Netlists (Transistor-Level Critical Blocks)
**Goal**: Replace high-risk VerilogA blocks with actual SMIC28 transistor schematics

Priority order (from UCIe_design.md risk ranking):
1. **CTLE** (P1 risk — inductor model accuracy) → schematic with EM-extracted inductor
2. **PI/DLL** (P1 risk — linearity) → schematic with mismatch-aware sizing
3. **VCO/PLL** (half-rate 8 GHz) → schematic with LC-VCO + CML divider
4. **TX Driver** → SST schematic with ESD + pre-driver
5. **RX Sampler** → StrongArm schematic with offset calibration

### Tier 3: AMS Co-Simulation (Mixed VerilogA + Schematic)
**Goal**: Top-level verification with critical blocks at transistor level, rest at VerilogA

---

## 3. Module-by-Module Implementation Plan

### Phase A: Infrastructure Setup (Week 1)

#### A.1 Create Spectre Include Structure
```
ucie_va/smic28/
├── spectre/
│   ├── init.scs              # Global includes, PDK path, corner setup
│   ├── corners.scs           # Corner sweep definitions (TT/SS/FF/SNFP/FNSP)
│   ├── monte_carlo.scs       # MC setup (MOS_MC with mismod/globalmod)
│   ├── variables.scs         # Global variables (VDD, temp, process)
│   └── measurements.scs      # Eye, BER, jitter measurement scripts
├── netlist/
│   ├── tx/
│   │   ├── tx_top.scs        # TX top-level netlist
│   │   ├── sst_driver.scs    # SST driver schematic
│   │   ├── pre_driver.scs    # Pre-driver + FFE
│   │   └── tx_clock.scs      # Clock buffer chain
│   ├── rx/
│   │   ├── rx_top.scs        # RX top-level netlist
│   │   ├── ctle_3stage.scs   # 3-stage CTLE (schematic)
│   │   ├── sampler.scs       # StrongArm sampler
│   │   ├── dll_pi.scs        # DLL + PI
│   │   └── cdr_digital.scs   # CDR (digital, Verilog or VA)
│   ├── channel/
│   │   ├── channel_short.scs # 10mm S-param
│   │   └── channel_long.scs  # 25mm S-param
│   ├── pll/
│   │   ├── lc_vco_8ghz.scs   # 8 GHz LC-VCO
│   │   ├── div2_cml.scs      # CML ÷2
│   │   └── pll_top.scs       # PLL + LPF + CP + PFD
│   └── top/
│       ├── ucie_e2e_va.scs   # All VA (baseline)
│       ├── ucie_e2e_ams.scs  # Mixed VA + schematic
│       └── ucie_e2e_full.scs # Full transistor-level
└── results/
    ├── corners/
    └── monte_carlo/
```

#### A.2 SMIC28 Device Parameter Extraction
Run Spectre simulations to extract key device parameters for VerilogA models:
- fT vs. bias (gm/id) for n09_ckt, nlvt09_ckt, p09_ckt
- gm/id vs. VGS curves for sizing
- Vth mismatch (σVth vs. W·L)
- Flicker noise corner frequency
- Output conductance (gds) vs. L

---

### Phase B: SMIC28-Parameterized VerilogA Models (Weeks 1-2)

#### B.1 TX Data Lane — SMIC28 Enhanced
| Parameter | Current VA | SMIC28 Value | Source |
|-----------|-----------|-------------|--------|
| Driver Rds_on | ideal 30Ω | 27-33Ω with PVT ±15% | n09_ckt + p09_ckt switch |
| Rise/Fall time | 12.5ps ideal | 10-25ps (corner-dependent) | Cgg·Rout, fT-limited |
| Pad capacitance | 125fF fixed | 80-200fF (corner) | ESD + pad model |
| De-emphasis FFE | ideal delay | Real CML delay ~5ps/stage | n09_ckt CML buffer |
| Jitter | mathematical | Phase noise from VCO model | LC-VCO PN sim |
| Mismatch | none | σ_Vth → σ_Zout, σ_swing | Monte Carlo |

#### B.2 CTLE — SMIC28 Enhanced
| Parameter | Current VA | SMIC28 Value | Source |
|-----------|-----------|-------------|--------|
| gm per stage | ideal 3-5mS | n09_ckt W=8μm, L=0.18μm, gm/id≈10 | BSIM4 operating point |
| Load inductor L | ideal | 300-500pH, Q≈12 @ 8GHz | EM simulation |
| Peaking frequency | ideal 8GHz | PVT-dependent: ±20% | RC variation |
| DC gain | ideal 1.0 | 0.95-1.05 (current mirror mismatch) | Monte Carlo |
| Input C | none | Cgg≈15fF (W=8μm) | BSIM4 |

#### B.3 DLL + PI — SMIC28 Enhanced
| Parameter | Current VA | SMIC28 Value | Source |
|-----------|-----------|-------------|--------|
| Current source mismatch | ideal | σ_I/I ≈ 3% (W=5μm, L=1μm) | Pelgrom model |
| INL | modeled sine | Actual from transistor sim | Monte Carlo PI sweep |
| Phase step | ideal 16mUI | 10-25mUI (corner) | DLL delay cell |
| Quadrature error | ideal 90° | ±3° (divider mismatch) | CML ÷2 Monte Carlo |

#### B.4 CDR — SMIC28 Enhanced
| Parameter | Current VA | SMIC28 Value | Source |
|-----------|-----------|-------------|--------|
| BB-PD metastability | none | τ≈4ps regeneration | StrongArm sim |
| Decimator latency | ideal | 16 cycles × 62.5ps = 1ns | Digital synth |
| PI DNL | ideal | From PI model (corner) | DLL+PI co-sim |

---

### Phase C: Transistor-Level Schematics (Weeks 2-4)

#### C.1 LC-VCO (8 GHz) — **First Priority**
```
Schematic structure:
├── NMOS-only cross-coupled pair (n09_ckt, W=24μm, L=0.18μm, fingers=16)
├── Tail current source (nhvt09_ckt, W=40μm, L=2μm — long channel for low flicker)
├── Spiral inductor (L=400pH, Q≈12, from PDK inductor pcell)
├── 2-bit switched capacitor array (MOM caps, n09_ckt switches)
├── Varactor tuning (pvar09_ckt)
└── CML buffer (n09_ckt differential pair, Rload=100Ω)
```
**Simulations**: Phase noise @ 1MHz, tuning range, PVT corners, startup

#### C.2 CTLE (3-stage) — **Second Priority** (P1 risk)
```
Schematic structure (per stage):
├── NMOS common-source (n09_ckt, W=8μm, L=0.18μm, gm≈4mS)
├── Spiral inductor load (L=400pH, Q≈12)
├── Resistive load (poly resistor, R=80Ω)
├── Source degeneration (n09_ckt + MOM cap for zero)
└── AC-coupling cap (MOM, C=200fF) between stages
```
**Simulations**: AC response (peaking vs frequency), transient eye, PVT

#### C.3 StrongArm Sampler — **Third Priority**
```
Schematic structure:
├── Stage 1: StrongArm latch (n09_ckt input pair + p09_ckt cross-coupled)
├── Stage 2: SR latch (digital, synthesized)
├── Auto-zero switch (n09_ckt, controlled by CDR FSM)
├── Offset storage cap (MOM, C=50fF)
└── Clock buffer (tapered n09_ckt inverter chain)
```
**Simulations**: Offset (MC), regeneration time, sensitivity, kickback

#### C.4 SST Driver + ESD — **Fourth Priority**
```
Schematic structure:
├── 32-slice binary-weighted SST (n09_ckt + p09_ckt per slice)
├── Pre-driver (tapered buffers, n09_ckt + p09_ckt)
├── 2-tap FFE (CML delay line + weighted summation)
├── Impedance calibration (digital LMS controller + replica slice)
├── ESD protection (SCR-based, <100fF parasitic)
└── T-coil inductor (for bandwidth extension)
```

#### C.5 PI + DLL
```
Schematic structure:
├── DLL delay line (8-stage differential, n09_ckt)
├── Phase detector + charge pump
├── PI: 4→1 MUX + sin/cos current DAC (6-bit)
├── Digital pre-distortion LUT (synthesized, 64×6-bit)
└── ×2 frequency doubler (CML XOR)
```

---

### Phase D: Simulation Campaign (Weeks 4-6)

#### D.1 Corner Simulations
| Block | Corners | Sweeps | Measurements |
|-------|---------|--------|-------------|
| VCO | TT/SS/FF/SNFP/FNSP × noise_tt/worst/best | Vtune, Temp | PN@1MHz, Kvco, tuning range |
| CTLE | TT/SS/FF + RES_TT/SS/FF + MOM_TT/SS/FF | Temp | AC peaking, eye, group delay |
| Sampler | TT/SS/FF + MOS_MC | Vcm, Vin_diff | Offset, τ_regen, sensitivity |
| TX Driver | TT/SS/FF + RES_TT/SS/FF | De-emphasis, Temp | Zout, eye, tr/tf |
| PI+DLL | TT/SS/FF | Phase code | INL, DNL, step size |
| Full Link | TT/SS/FF | Channel L, Jitter | Eye H/W, BER(Q), CDR lock |

#### D.2 Monte Carlo Simulations
| Block | MC Type | Samples | Key Output |
|-------|---------|---------|-----------|
| CTLE | local+global (MOS_MC, mismod=1, globalmod=1) | 200 | Peaking variation, eye height σ |
| VCO | local (MOS_MC, mismod=1) | 100 | PN variation, frequency offset |
| Sampler | local (MOS_MC, mismod=1) | 500 | Offset σ, sensitivity CDF |
| PI | local (MOS_MC, mismod=1) | 200 | INL σ, DNL CDF |
| TX Driver | local (MOS_MC, mismod=1) | 200 | Zout σ, swing σ |

#### D.3 Worst-Case Link Budget
```
Signal Path Budget (TT, 25mm):
  TX swing:           600 mVppd (0 dB)
  TX de-emphasis:     -2.2 dB
  TX jitter:          -0.5 dB (equivalent SNR loss)
  Channel IL@8GHz:    -8.9 dB
  Channel crosstalk:  -0.5 dB (FEXT/NEXT margin)
  RX CTLE peaking:    +10.8 dB
  RX sampler noise:   -1.0 dB (kT/C + offset residue)
  CDR jitter:         -0.5 dB (bang-bang dither)
  ─────────────────────────
  Total margin:       ~17.2 dB above 40mV sensitivity
  → BER << 1E-15 ✓
```

---

### Phase E: AMS Co-Simulation Flow (Week 6+)

#### E.1 Spectre Netlist Template
```spectre
// ucie_e2e_ams.scs — Mixed Signal Top-Level
simulator lang=spectre
ahdl_include "ucie_va/models/tx/tx_data_lane.va"
ahdl_include "ucie_va/models/channel/channel_s_param.va"
// ... other VA models

// SMIC28 PDK
include "/home/lib/.../models/spectre/l0028hkcplus_io25_v1p0_spe.lib"
section=tt

// Top-level
I_TX_PRBS    prbs_gen_31    (tx_din, clk, rst_n, locked)
I_TX_CLK_VA  tx_clock       (tx_clk_p, tx_clk_n, ...)  // VA (Phase B, then schematic)
I_TX_DRV_VA  tx_data_lane   (tx_dout_p, tx_dout_n, ...) // VA → schematic (Phase C.4)
I_CHANNEL    channel_long   (ch_out_p, ch_out_n, ...)   // Always VA
I_CTLE_SCH   ctle_3stage    (eq_out_p, eq_out_n, ...)   // SCHEMATIC (Phase C.2)
I_SAMPLER    sampler_strongarm (data_out, ...)           // SCHEMATIC (Phase C.3)
I_CDR_DIG    cdr_digital    (pi_code, quad_sel, ...)     // VA (digital)

// Analysis
tran tran stop=2us  // 2 μs transient
```

#### E.2 Simulation Commands
```bash
# Tier 1: All VerilogA (fast baseline)
spectre +aps ucie_e2e_va.scs

# Tier 2: CTLE schematic + rest VA
spectre +aps ucie_e2e_ams.scs section=tt

# Tier 3: Full schematic critical blocks
spectre +aps +mc ucie_e2e_full.scs section=mos_mc mismod_mos=1

# Corner sweep
for corner in tt ss ff snfp fnsp; do
    spectre +aps ucie_e2e_ams.scs section=$corner -o results/corners/$corner
done

# Monte Carlo
spectre +aps +mc ucie_e2e_ams.scs section=mos_mc mismod_mos=1 \
    mcsamples=200 -o results/mc
```

---

## 4. Task Prioritization (6-Week Plan)

| Week | Tasks | Deliverables |
|------|-------|-------------|
| **W1** | A.1-A.2: Setup Spectre structure, extract SMIC28 device params | `init.scs`, `corners.scs`, device characterization report |
| **W1-2** | B.1-B.4: SMIC28-parameterize all VerilogA models | 16 enhanced .va files with SMIC28 parameters |
| **W2-3** | C.1: LC-VCO 8GHz schematic + simulation | VCO schematic, PN@1MHz, tuning range report |
| **W3** | C.2: CTLE 3-stage schematic | CTLE schematic, AC response, eye diagram |
| **W3-4** | C.3-C.4: Sampler + TX driver schematics | Sampler offset MC, TX Zout calibration |
| **W4** | C.5: PI + DLL schematic | PI INL/DNL report |
| **W4-5** | D.1-D.2: Corner + MC simulations | Corner eye diagrams, MC histograms |
| **W5** | D.3: Link budget verification | Full link budget vs spec |
| **W5-6** | E.1-E.2: AMS co-simulation | AMS netlist, simulation results |
| **W6** | Final report + sign-off | Complete simulation report vs UCIe spec |

---

## 5. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|-----------|
| Inductor model accuracy | CTLE peaking off by >1dB | Use PDK inductor pcell + EM sim (Momentum) |
| PI linearity at 28nm | CDR jitter > spec | 6-bit LUT calibration + cascode current sources |
| VCO 8GHz phase noise | BER floor elevated | Large W (>20μm), NMOS-only, tail L>2μm |
| ESD parasitic capacitance | RX bandwidth limited | SCR-based ESD (<100fF) vs GG-NMOS (>200fF) |
| Simulation time (full AMS) | Schedule slip | Tiered approach: VA first, selective schematic replacement |
| SMIC28 PDK license | Cannot run simulations | Verify license before Week 1; backup: use open-source predictive model |

---

## 6. Quick-Start Commands

```bash
# Verify SMIC28 PDK loads correctly
spectre -env artist -64 \
  +incdir=/home/lib/SPDK28HKCPlusLG_0925_OA_CDS_V1.0_0/smic28hkcPluslg_0925_1P8M_7Ic_1TMc_ALPA1_oa_cds_2018_07_04_v1.0_0/models/spectre \
  -E "library l0028hkcplus_io25_v1p0; section tt; save n09_ckt:oppoint" \
  test_nmos.scs

# Extract fT from SMIC28 model
spectre +aps ft_extraction.scs section=tt

# Run baseline VerilogA simulation (fast)
spectre +aps ucie_e2e_va.scs

# Run with CTLE schematic
spectre +aps ucie_e2e_ams.scs section=tt
```

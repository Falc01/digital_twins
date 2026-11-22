# 🔬 Suíte de Verificação Formal em Lean 4 — Gêmeo Digital IoT do Pelourinho

**Instituição:** UNIFACS — Iniciação Científica (IC)  
**Pesquisador:** João Spinola Falcão  
**Domínio:** Verificação Mecanizada de Invariantes em Mobilidade Urbana e Simulação Estocástica de Pedestres  
**Ferramentas:** Lean 4 (`v4.35.0`), Lake Build System, Property-Based Testing com `Hypothesis`

---

## 📌 1. Visão Geral e Motivação Acadêmica

Para publicação em periódicos e conferências internacionais de cidades inteligentes (Smart Cities / Urban Digital Twins), a formulação matemática do framework sintético de pedestres do Pelourinho (Docs 01 a 05) é submetida à **verificação formal assistida por computador**.

Utilizando o provador de teoremas **Lean 4**, demonstramos mecanicamente que o modelo não contém falhas algébricas estruturais, garantindo:
1. **Conservação Estocástica Rigorosa:** A probabilidade de redistribuição de pedestres mais a evasão nos portões soma exatamente $100\%$ em todas as iterações ($\sum_j P_{ij} + P_{i, \text{egress}} = 1$);
2. **Blindagem contra Densidades Infinitas:** O amortecimento coletivo logístico de eventos (Fruin / Helbing / Weidmann) garante que a atração em megacomemorações (Carnaval) é estritamente limitada superiormente por $D \cdot N_{j, \max}$;
3. **Balanço Físico de Massa:** A quantidade total de pessoas no bairro após propagação matricial somada aos que saíram é estritamente igual à lotação inicial ($N_{\text{prop}} + N_{\text{egress}} = N_{\text{inicial}}$).

---

## 🗂️ 2. Estrutura dos Módulos

```text
formal_proofs/
├── lakefile.lean                      # Configuração do Lake
├── lean-toolchain                     # Versão oficial estável do Lean 4
├── README.md                          # Este documento científico
├── PelourinhoProofs.lean              # Ponto de entrada da biblioteca
└── PelourinhoProofs/
    ├── Basic.lean                       # Agregação dos teoremas (Docs 01–05)
    ├── MacroFlow.lean                   # Doc 01: Partição de portões (5 nós) e multiplicador γ
    ├── EventDamping.lean                # Doc 02: Amortecimento logístico e ponto fixo
    ├── MarkovCirculation.lean           # Doc 03: Invariante de Markov, Creep Flow, Nó Isolado e Inércia
    └── SensorSaturationAndRollout.lean  # Docs 04 & 05: Ancoragem em zero e conservação telescópica
```

---

## 🧮 3. Teoremas Formalizados

### 3.1. Doc 01: Macro-Fluxo Circadiano (`MacroFlow.lean`)
* `gate_influx_partition_conserved`: $\sum_{g=1}^{3} w_g \Delta N = \Delta N$ sob $\sum w_g = 1$;
* `five_node_gate_partition_conserved`: conservação exata na malha oficial de 5 nós (3 GATEs + 2 POIs com $w_4 = w_5 = 0$);
* `effective_gamma_associative`: associatividade de $(\gamma_{\text{manual}} \cdot \gamma_{\text{estação}}) \cdot \omega_{\text{clima}}$;
* `effective_gamma_neutral`: neutralidade basal ($\gamma_{\text{estação}} = \omega_{\text{clima}} = 1 \implies \gamma_{\text{efetivo}} = \gamma_{\text{manual}}$);
* `carnaval_gamma_override`: contrato explícito de override $\gamma_{\text{manual}} = 5/2 = 2.50$.

### 3.2. Doc 02: Blindagem de Eventos e Carnaval (`EventDamping.lean`)
* `damping_zero`: $E = 0 \implies E_{\text{calibrado}} = 0$;
* `damping_product_form`: forma fatorada canônica de atenuação;
* `damping_fixed_point_half_capacity`: em $E = D \cdot N_{\max}$, a injeção atenua exatamente para $(D \cdot N_{\max})/2$;
* `damping_algebraic_identity`: identidade algébrica de inversão $(1 + E / (D \cdot N_{\max})) \cdot E_{\text{calibrado}} = E$.

### 3.3. Doc 03: Circulação Markoviana e Saídas (`MarkovCirculation.lean`)
* `row_stochastic_with_egress`: $\forall i, \sum_j P_{ij} + P_{i, \text{egress}} = 1$;
* `pedestrian_mass_balance_single_node`: $N_{\text{propagado}} + N_{\text{egress}} = N_{\text{inicial}}$;
* `creep_flow_conservation`: preservação estrita de $\sum_j P_{ij} = 1$ sob reponderação $p_{\text{effective}}$;
* `isolated_node_no_egress_self_retention`: nó isolado sem evasão força $P_{ii} = 1$ (100% retenção);
* `temporal_inertia_convex_combination`: combinação convexa da inércia temporal $(1 - \beta) P_{\text{Huff}} + \beta I$ preserva soma unitária.

### 3.4. Docs 04 & 05: Saturação de Richards e Balanço Telescópico (`SensorSaturationAndRollout.lean`)
* `richards_zero_anchor_at_origin`: $R_{\text{anchored}}(0) = R(0) - R(0) = 0$ (zero pedestres fantasmas);
* `rollout_single_step_mass_conservation`: $\Delta N_{\text{passo}} = \text{in} + \text{evt} - \text{out}$;
* `rollout_two_step_telescoping_conservation`: conservação telescópica exata $t_0 \to t_1 \to t_2$ sem criação nem perda espúria de massa.

---

## 🚀 4. Como Compilar e Verificar as Provas

No terminal (com Lean 4 instalado):

```powershell
cd formal_proofs
lake build
```

/-
  Pelourinho Urban Digital Twin — Formal Verification
  Module: SensorSaturationAndRollout.lean
  Domain: Doc 04 (Richards Zero-Anchored Saturation) & Doc 05 (Rollout Telescoping Mass Balance)
  Document Ref:
    - docs/explanation/dados_sinteticos/04_saturacao_ruido_telemetria.md
    - docs/explanation/dados_sinteticos/05_contratos_e_orquestracao.md
-/

namespace Pelourinho.SensorSaturationAndRollout

/--
  Calibração Zero-Anchored da Barreira Logística de Richards (Doc 04 / RF02).
  Modela a remoção do viés basal S(0) para eliminar pedestres fantasmas na origem.
-/
def richardsZeroAnchored (r_val r_zero : Rat) : Rat :=
  r_val - r_zero

/--
  Teorema 1 (Doc 04): Ancoragem Estrita em Zero.
  Para qualquer resposta basal r_zero = R(0), avaliar a curva ancorada em N_bruto = 0
  produz estritamente 0 (zero pedestres fantasmas).
-/
theorem richards_zero_anchor_at_origin (r_zero : Rat) :
    richardsZeroAnchored r_zero r_zero = 0 := by
  unfold richardsZeroAnchored
  rw [Rat.sub_eq_add_neg, Rat.add_neg_cancel]

/--
  Equação de Balanço Discreto por Passo no Motor de Rollout (Doc 05 / AUD-016).
  Atualiza a massa populacional após propagação estocástica com egress, ingressos e eventos.
-/
def rolloutStepMass (n_prev n_in n_evt n_out : Rat) : Rat :=
  (n_prev - n_out) + n_in + n_evt

/--
  Lema auxiliar de rearranjo aditivo para a equação de passo do Rollout.
-/
theorem rolloutStepMass_rearr (n_prev n_in n_evt n_out : Rat) :
    rolloutStepMass n_prev n_in n_evt n_out = (n_prev + n_in + n_evt) + -n_out := by
  unfold rolloutStepMass
  rw [Rat.sub_eq_add_neg]
  rw [Rat.add_assoc n_prev (-n_out) n_in, Rat.add_comm (-n_out) n_in, ← Rat.add_assoc n_prev n_in (-n_out)]
  rw [Rat.add_assoc (n_prev + n_in) (-n_out) n_evt, Rat.add_comm (-n_out) n_evt, ← Rat.add_assoc (n_prev + n_in) n_evt (-n_out)]

/--
  Teorema 2 (Doc 05): Conservação de Massa em Passo Único do Rollout.
  A variação líquida de população entre dois passos consecutivos iguala exatamente
  o saldo de entradas, eventos e saídas nos portões.
-/
theorem rollout_single_step_mass_conservation
    (n_prev n_in n_evt n_out : Rat) :
    rolloutStepMass n_prev n_in n_evt n_out - n_prev = n_in + n_evt - n_out := by
  rw [rolloutStepMass_rearr]
  rw [Rat.sub_eq_add_neg, Rat.sub_eq_add_neg]
  rw [Rat.add_assoc (n_prev + n_in + n_evt) (-n_out) (-n_prev)]
  rw [Rat.add_comm (-n_out) (-n_prev)]
  rw [← Rat.add_assoc (n_prev + n_in + n_evt) (-n_prev) (-n_out)]
  rw [Rat.add_comm (n_prev + n_in + n_evt) (-n_prev)]
  rw [← Rat.add_assoc (-n_prev) (n_prev + n_in) n_evt]
  rw [← Rat.add_assoc (-n_prev) n_prev n_in]
  rw [Rat.add_comm (-n_prev) n_prev, Rat.add_neg_cancel, Rat.zero_add]

/--
  Teorema 3 (Doc 05): Conservação Telescópica Multi-Passo do Rollout.
  Ao longo de dois passos consecutivos t₀ → t₁ → t₂, a população final satisfaz
  exatamente a soma telescópica sem perda nem criação espúria de pedestres.
-/
theorem rollout_two_step_telescoping_conservation
    (n0 in1 in2 evt1 evt2 out1 out2 : Rat) :
    let n1 := rolloutStepMass n0 in1 evt1 out1
    let n2 := rolloutStepMass n1 in2 evt2 out2
    n2 = n0 + (in1 + in2) + (evt1 + evt2) - (out1 + out2) := by
  dsimp only
  rw [rolloutStepMass_rearr n0 in1 evt1 out1]
  rw [rolloutStepMass_rearr ((n0 + in1 + evt1) + -out1) in2 evt2 out2]
  rw [Rat.sub_eq_add_neg, Rat.neg_add]
  rw [Rat.add_assoc (n0 + in1 + evt1) (-out1) in2, Rat.add_comm (-out1) in2, ← Rat.add_assoc (n0 + in1 + evt1) in2 (-out1)]
  rw [Rat.add_assoc (n0 + in1 + evt1 + in2) (-out1) evt2, Rat.add_comm (-out1) evt2, ← Rat.add_assoc (n0 + in1 + evt1 + in2) evt2 (-out1)]
  rw [Rat.add_assoc (n0 + in1 + evt1 + in2 + evt2) (-out1) (-out2)]
  have h_mid : n0 + in1 + evt1 + in2 + evt2 = n0 + (in1 + in2) + (evt1 + evt2) := by
    rw [Rat.add_assoc (n0 + in1) evt1 in2, Rat.add_comm evt1 in2, ← Rat.add_assoc (n0 + in1) in2 evt1]
    rw [Rat.add_assoc n0 in1 in2]
    rw [Rat.add_assoc (n0 + (in1 + in2)) evt1 evt2]
  rw [h_mid]

end Pelourinho.SensorSaturationAndRollout

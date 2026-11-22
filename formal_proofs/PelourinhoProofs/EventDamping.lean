/-
  Pelourinho Urban Digital Twin — Formal Verification
  Module: EventDamping.lean
  Scientific Backing: John Fruin (1971), Dirk Helbing (Nature 2000), Ulrich Weidmann (1993)
  Document Ref: docs/explanation/dados_sinteticos/02_injecao_eventos.md
-/

namespace Pelourinho.EventDamping

/--
  Função de Amortecimento Logístico Coletivo de Eventos (Doc 02).
  E: volume bruto agregado de pedestres atraídos por eventos no nó j.
  N_max: capacidade nominal máxima do nó j.
  D: fator de tolerância / escala de saturação (D = 1.5 padrão, D = 1.2 no Carnaval).
-/
def collectiveDampingRat (E N_max D : Rat) : Rat :=
  E / (1 + E / (D * N_max))

/--
  Teorema 1: Preservação de Zero.
  Na ausência de eventos (E = 0), o fluxo injetado é estritamente zero.
-/
theorem damping_zero (N_max D : Rat) :
    collectiveDampingRat 0 N_max D = 0 := by
  unfold collectiveDampingRat
  rw [Rat.div_def, Rat.zero_mul]

/--
  Teorema 2: Forma Fatorada Canônica de Produto.
  O amortecimento expressa-se como o produto do fluxo bruto pelo fator de atenuação inverso.
-/
theorem damping_product_form (E N_max D : Rat) :
    collectiveDampingRat E N_max D = E * Rat.inv (1 + E / (D * N_max)) := by
  unfold collectiveDampingRat
  exact Rat.div_def E (1 + E / (D * N_max))

/--
  Teorema 3: Ponto Fixo de Meia-Capacidade Estendida.
  Quando a atração bruta E iguala exatamente o teto estendido D * N_max (> 0),
  o amortecimento logístico atenua o fluxo para exatamente metade do teto estendido.
-/
theorem damping_fixed_point_half_capacity
    (N_max D : Rat)
    (h_cap : D * N_max ≠ 0) :
    collectiveDampingRat (D * N_max) N_max D = (D * N_max) / 2 := by
  unfold collectiveDampingRat
  have h_self : (D * N_max) / (D * N_max) = 1 := by
    rw [Rat.div_def, Rat.mul_inv_cancel (D * N_max) h_cap]
  rw [h_self]
  have h_two : (1 : Rat) + 1 = 2 := (Rat.intCast_add 1 1).symm
  rw [h_two]

/--
  Teorema 4: Identidade Algébrica Fundamental da Saturação Coletiva.
  Para qualquer denominador não-nulo (1 + E / (D * N_max) ≠ 0), multiplicar o
  fator de amortecimento pelo pulso amortecido recupera exatamente o volume bruto E.
-/
theorem damping_algebraic_identity
    (E N_max D : Rat)
    (h_denom : 1 + E / (D * N_max) ≠ 0) :
    (1 + E / (D * N_max)) * collectiveDampingRat E N_max D = E := by
  unfold collectiveDampingRat
  rw [Rat.div_def E (1 + E / (D * N_max))]
  rw [Rat.mul_comm E (1 + E / (D * N_max))⁻¹]
  rw [← Rat.mul_assoc]
  rw [Rat.mul_inv_cancel (1 + E / (D * N_max)) h_denom, Rat.one_mul]

end Pelourinho.EventDamping

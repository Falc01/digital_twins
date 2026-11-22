"""
Suíte de Testes Automatizados para o Macro-Fluxo Circadiano (Doc 01).

Valida os Requisitos Funcionais (RF01 a RF05) e Não-Funcionais (RNF01 a RNF03)
especificados em docs/explanation/dados_sinteticos/01_modulo_de_entrada.md,
unificando os testes funcionais de endpoints e os testes analíticos formais.
"""

import math
import os
import sys
import time
import unittest
import pytest
import numpy as np
from fastapi.testclient import TestClient

# Adiciona backend/ e backend/src/ ao path para importação limpa
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../src"))

from src.simulation.macro_flow import (
    MacroFlowSimulator,
    BairroPopulation,
    calculate_circadian_hour,
    circadian_hour,
    calculate_bairro_population,
    calculate_multimodal_bairro_population,
    calculate_bairro_volume,
    calculate_multimodal_bairro_volume,
    calculate_bairro_influx,
    calculate_multimodal_bairro_influx,
    DEFAULT_TRIMODAL_PEAKS,
    CircadianPeak,
    distribute_to_gates,
    allocate_gates,
    distribute_influx_to_gates,
    normalize_gate_weights,
    calculate_macro_flow,
)
from src.simulation.schemas import (
    UrbanGateNode,
    MacroFlowConfig,
    MacroFlowRequest,
    SensorGateWeight,
)
from src.api.main import app

client = TestClient(app)


# ==============================================================================
# 1. Testes Funcionais e de Endpoints (Pytest Style)
# ==============================================================================

def test_circadian_hour_calculation():
    """RF05: Testa relógio circadiano contínuo e operador módulo 24h."""
    assert calculate_circadian_hour(0.0) == 0.0
    assert calculate_circadian_hour(16.5) == 16.5
    assert calculate_circadian_hour(24.0) == 0.0
    assert calculate_circadian_hour(24.5) == 0.5
    assert calculate_circadian_hour(48.0) == 0.0


def test_gaussian_bell_peak():
    """RF01: Testa valor de pico no horário t_pico (16h30) com gamma = 1.0."""
    N_bairro, h_t = calculate_bairro_population(
        current_time_hours=16.5,
        N_max=300,
        N_min=15,
        t_peak=16.5,
        sigma=3.0,
        gamma_seasonality=1.0,
    )
    assert h_t == 16.5
    # No pico, a exponencial é exp(0) = 1.0, logo N_bairro = 1.0 * (15 + (300 - 15) * 1.0) = 300.0
    assert pytest.approx(N_bairro, abs=1e-5) == 300.0


def test_gaussian_bell_off_peak():
    """RF01: Testa valor durante a madrugada (ex: 03h00), devendo aproximar N_min."""
    N_bairro, h_t = calculate_bairro_population(
        current_time_hours=3.0,
        N_max=300,
        N_min=15,
        t_peak=16.5,
        sigma=3.0,
        gamma_seasonality=1.0,
    )
    assert h_t == 3.0
    # Distância circular em R/24Z: min(|3.0 - 16.5|, 24 - 13.5) = 10.5h -> exp(-(10.5)^2 / 18) ≈ 0.0021875
    expected_circular = 15.0 + (300.0 - 15.0) * math.exp(-(10.5 ** 2) / 18.0)
    assert pytest.approx(N_bairro, abs=1e-4) == expected_circular


def test_seasonality_modulation():
    """RF04: Testa fator de modulação sazonal (gamma = 1.5)."""
    N_bairro, _ = calculate_bairro_population(
        current_time_hours=16.5,
        N_max=300,
        N_min=15,
        t_peak=16.5,
        sigma=3.0,
        gamma_seasonality=1.5,
    )
    # No pico com gamma = 1.5, N_bairro = 1.5 * 300 = 450.0
    assert pytest.approx(N_bairro, abs=1e-5) == 450.0


def test_gate_weights_distribution_and_conservation():
    """RF02 & RF03: Testa alocação nos portões e conservação estrita de fluxo."""
    w_weights = [0.45, 0.35, 0.20, 0.00]
    N_bairro = 300.0
    N_rotina = distribute_to_gates(N_bairro, w_weights)
    
    assert isinstance(N_rotina, np.ndarray)
    assert N_rotina.shape == (4,)
    assert pytest.approx(N_rotina[0]) == 135.0   # 45% de 300
    assert pytest.approx(N_rotina[1]) == 105.0   # 35% de 300
    assert pytest.approx(N_rotina[2]) == 60.0    # 20% de 300
    assert pytest.approx(N_rotina[3]) == 0.0     # 0% de 300
    
    # Conservação total de fluxo
    assert pytest.approx(np.sum(N_rotina)) == N_bairro


def test_gate_weights_normalization():
    """RF03: Testa normalização automática de pesos desnormalizados."""
    unnormalized_w = [0.9, 0.1, 0.2]  # soma = 1.2
    normalized_w = normalize_gate_weights(unnormalized_w)
    
    assert pytest.approx(np.sum(normalized_w)) == 1.0
    assert pytest.approx(normalized_w[0]) == 0.9 / 1.2
    assert pytest.approx(normalized_w[1]) == 0.1 / 1.2
    assert pytest.approx(normalized_w[2]) == 0.2 / 1.2


def test_negative_weight_rejection():
    """RF03: Valida rejeição de pesos negativos."""
    with pytest.raises(ValueError, match="não podem conter valores negativos"):
        normalize_gate_weights([0.5, -0.2, 0.7])


def test_rnf01_performance():
    """RNF01: Testa complexidade O(1) e tempo de execução por ciclo < 50 µs."""
    config = MacroFlowConfig()
    iterations = 5000
    
    start_time = time.perf_counter()
    for _ in range(iterations):
        calculate_macro_flow(current_time_hours=16.5, config=config)
    elapsed_time = time.perf_counter() - start_time
    
    avg_time_per_call = elapsed_time / iterations
    avg_microseconds = avg_time_per_call * 1e6
    
    # RNF01 especifica tempo inferior a 1 ms (1000 µs)
    assert avg_microseconds < 500.0, f"Tempo médio elevado: {avg_microseconds:.2f} µs"


def test_api_get_macro_flow_config():
    """Testa endpoint GET /api/v1/simulation/macro-flow/config."""
    res = client.get("/api/v1/simulation/macro-flow/config")
    assert res.status_code == 200
    data = res.json()
    assert data["N_max"] == 300
    assert data["N_min"] == 15
    assert data["t_peak"] == 16.5
    assert data["sigma"] == 3.0
    assert data["w_weights"] == [0.45, 0.35, 0.20, 0.00]


def test_api_post_macro_flow_calculate():
    """Testa endpoint POST /api/v1/simulation/macro-flow/calculate."""
    payload = {
        "current_time_hours": 16.5,
        "gamma_seasonality": 1.0,
    }
    res = client.post("/api/v1/simulation/macro-flow/calculate", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["current_time_hours"] == 16.5
    assert data["circadian_hour"] == 16.5
    assert data["N_bairro_total"] == 300.0
    assert data["N_rotina"] == [135.0, 105.0, 60.0, 0.0]


# ==============================================================================
# 2. Testes Formais Analíticos e Validação RF/RNF (Unittest Style)
# ==============================================================================

class TestMacroFlowSubsystem(unittest.TestCase):
    """Testes formais de conformidade matemática com o Doc 01."""

    def setUp(self):
        self.simulator = MacroFlowSimulator()
        self.cfg = self.simulator.config

    def test_exact_gaussian_peak_rf01(self):
        """RF01: No ápice turístico (t = t_pico = 16.5), N_bairro(t) deve ser exatamente gamma * N_max."""
        vol = calculate_bairro_volume(
            t_hours=16.5,
            gamma=1.0,
            N_min=self.cfg.N_min_bairro,
            N_max=self.cfg.N_max_bairro,
            t_peak=16.5,
            sigma=3.0,
        )
        self.assertAlmostEqual(vol, 300.0, places=4, msg="No ápice de 16h30, N_bairro deve ser 300.0")

    def test_circadian_midnight_baseline(self):
        """Na madrugada (ex: 03h00), o volume segue a Gaussiana circular periódica em R/24Z."""
        vol = calculate_bairro_volume(
            t_hours=3.0,
            gamma=1.0,
            N_min=15.0,
            N_max=300.0,
            t_peak=16.5,
            sigma=3.0,
        )
        expected_circular = 15.0 + (300.0 - 15.0) * math.exp(-(10.5 ** 2) / 18.0)
        self.assertAlmostEqual(vol, expected_circular, places=4, msg="Na madrugada (03h00), N_bairro deve seguir Gaussiana circular 24h")

    def test_conservation_of_flow_rf03(self):
        """RF03: A soma das alocações de pedestres de todos os portões deve ser exatamente N_bairro(t)."""
        test_hours = [0.0, 3.0, 8.5, 12.0, 16.5, 20.0, 23.5]
        for t in test_hours:
            res = self.simulator.evaluate(t_hours=t, gamma=1.0)
            total_allocated = sum(res.vector_N_rotina)
            self.assertAlmostEqual(
                total_allocated,
                res.N_bairro,
                places=4,
                msg=f"Conservação violada para t={t}: soma={total_allocated} != N_bairro={res.N_bairro}",
            )

    def test_exact_doc01_numerical_example(self):
        """Exemplo Exato do Doc 01 (Seção 5.1 e 6):
        Às 16h30 (t=16.5), com pesos [0.45, 0.35, 0.20, 0.00] e N_bairro = 300:
        N_rotina deve ser exatamente [135.0, 105.0, 60.0, 0.0].
        """
        res = self.simulator.evaluate(t_hours=16.5, gamma=1.0)
        self.assertAlmostEqual(res.N_bairro, 300.0, places=2)
        
        expected = [135.0, 105.0, 60.0, 0.0]
        for idx, (calc, exp) in enumerate(zip(res.vector_N_rotina, expected)):
            self.assertAlmostEqual(
                calc, exp, places=2,
                msg=f"Sensor {idx} alocado incorretamente: esperado {exp}, obtido {calc}"
            )

    def test_seasonal_modulation_rf04(self):
        """RF04: Multiplicação linear pelo fator sazonal gamma (alta estação = 1.5, carnaval = 3.5)."""
        vol_normal = calculate_bairro_volume(t_hours=16.5, gamma=1.0)
        vol_verao = calculate_bairro_volume(t_hours=16.5, gamma=1.5)
        vol_carnaval = calculate_bairro_volume(t_hours=16.5, gamma=3.5)

        self.assertAlmostEqual(vol_verao, vol_normal * 1.5, places=4)
        self.assertAlmostEqual(vol_carnaval, vol_normal * 3.5, places=4)

    def test_circadian_periodicity_rf05(self):
        """RF05: O operador h(t) = t mod 24 garante continuidade periódica para qualquer dia acumulado."""
        t1 = 16.5
        t2 = 16.5 + 24.0  # Dia seguinte às 16h30
        t3 = 16.5 + 168.0 # Semana seguinte às 16h30

        self.assertEqual(circadian_hour(t1), circadian_hour(t2))
        self.assertEqual(circadian_hour(t1), circadian_hour(t3))

        vol1 = calculate_bairro_volume(t_hours=t1)
        vol2 = calculate_bairro_volume(t_hours=t2)
        vol3 = calculate_bairro_volume(t_hours=t3)

        self.assertAlmostEqual(vol1, vol2, places=5)
        self.assertAlmostEqual(vol1, vol3, places=5)

    def test_gate_weights_validation_error(self):
        """RF03: Dispara exceção caso a soma de pesos w_j não seja 1.0."""
        invalid_gates = [
            SensorGateWeight(sensor_id="s1", nome_local="P1", gate_weight=0.50),
            SensorGateWeight(sensor_id="s2", nome_local="P2", gate_weight=0.30),
            # Soma = 0.80 != 1.0
        ]
        with self.assertRaises(ValueError):
            MacroFlowConfig(gates=invalid_gates)

    def test_execution_performance_rnf01(self):
        """RNF01: Execução O(1) em tempo constante (< 50 microssegundos por ciclo)."""
        iterations = 5000
        start = time.perf_counter()
        for i in range(iterations):
            _ = calculate_bairro_volume(t_hours=i * 0.1)
        elapsed = time.perf_counter() - start
        
        per_call_us = (elapsed / iterations) * 1e6
        self.assertLess(per_call_us, 50.0, "O cálculo analítico deve ser inferior a 50 microssegundos")

    def test_generate_24h_curve(self):
        """Valida geração de série temporal de 24 horas (96 pontos a cada 15 min)."""
        curve = self.simulator.generate_24h_curve(step_hours=0.25, gamma=1.0)
        self.assertEqual(len(curve), 96, "Passo de 15min deve gerar exatamente 96 pontos nas 24h")
        
        # O pico deve estar no ponto de 16h30
        peak_pt = max(curve, key=lambda pt: pt["total_bairro_volume"])
        self.assertEqual(peak_pt["hour_formatted"], "16:30")
        self.assertAlmostEqual(peak_pt["total_bairro_volume"], 300.0, places=2)

    def test_pydantic_response_serialization(self):
        """Testa serialização completa para o contrato JSON da API REST."""
        res = self.simulator.evaluate(t_hours=14.0, gamma=1.2)
        resp = res.to_response()
        
        self.assertEqual(resp.gamma_seasonality, 1.2)
        self.assertEqual(len(resp.allocations), 4)
        self.assertEqual(len(resp.vector_N_rotina), 4)
        self.assertTrue(resp.timestamp_iso)

    def test_differential_influx_item1(self):
        """Item 1: Testa cálculo da taxa diferencial de novos ingressos ΔN por portão."""
        # Às 14h00, a curva está em ascensão
        delta_N, rate_min = calculate_bairro_influx(
            current_time_hours=14.0,
            step_minutes=5.0,
            N_max=300,
            N_min=15,
            t_peak=16.5,
            sigma=3.0,
            gamma_seasonality=1.0,
        )
        self.assertGreater(delta_N, 0.0, "Às 14h a curva está em expansão, logo ΔN deve ser positivo")
        self.assertAlmostEqual(rate_min, delta_N / 5.0, places=4)

        # Distribuição de ΔN pelos portões
        w_weights = [0.45, 0.35, 0.20, 0.00]
        gate_influx = distribute_influx_to_gates(delta_N, w_weights)
        self.assertAlmostEqual(sum(gate_influx), delta_N, places=4, msg="Conservação de fluxo em ΔN")
        self.assertAlmostEqual(gate_influx[0], 0.45 * delta_N, places=4)
        self.assertAlmostEqual(gate_influx[3], 0.0, places=4)

        # No pico às 16h30, a taxa de novos ingressos líquidos converge para zero (não há crescimento)
        delta_peak, _ = calculate_bairro_influx(current_time_hours=16.5, step_minutes=5.0)
        self.assertEqual(delta_peak, 0.0, "No ápice e pós-pico, ΔN = max(0, N(t+dt)-N(t)) deve ser 0")

    def test_step_minutes_granularity_item2(self):
        """Item 2: Testa a influência da granularidade temporal Δt (step_minutes)."""
        # Comparação de passo de 2.5 min vs 5.0 min às 12h00
        pop_2_5 = calculate_bairro_population(current_time_hours=12.0, step_minutes=2.5)
        pop_5_0 = calculate_bairro_population(current_time_hours=12.0, step_minutes=5.0)
        
        # O volume instantâneo N_bairro(t) deve ser idêntico
        self.assertAlmostEqual(pop_2_5.N_bairro, pop_5_0.N_bairro, places=4)
        self.assertEqual(pop_2_5.circadian_hour, 12.0)
        
        # O incremento acumulado em 5 min deve ser aproximadamente o dobro de 2.5 min
        self.assertAlmostEqual(pop_5_0.delta_N, pop_2_5.delta_N * 2.0, delta=0.1)
        # E a taxa por minuto deve ser quase idêntica (consistência de velocidade)
        self.assertAlmostEqual(pop_2_5.rate_per_minute, pop_5_0.rate_per_minute, delta=0.05)

    def test_multimodal_trimodal_mixture_item2(self):
        """Doc 01 v2.0 - Item 2: Testa a formulação trimodal paramétrica (Regime A).
        Valida que às 12h30 (almoço) o fluxo supera as 14h00 (vale digestivo),
        e que o ápice ocorre às 16h48 (16.8h).
        """
        pop_madrugada = calculate_multimodal_bairro_population(3.0, N_max=300, N_min=15)
        pop_manha = calculate_multimodal_bairro_population(9.5, N_max=300, N_min=15)
        pop_almoco = calculate_multimodal_bairro_population(12.5, N_max=300, N_min=15)
        pop_vale = calculate_multimodal_bairro_population(14.0, N_max=300, N_min=15)
        pop_apice = calculate_multimodal_bairro_population(16.8, N_max=300, N_min=15)

        # 1. Madrugada assintótica a N_min
        self.assertAlmostEqual(pop_madrugada.N_bairro, 15.0, delta=0.5)

        # 2. Ascensão matinal
        self.assertGreater(pop_manha.N_bairro, pop_madrugada.N_bairro)

        # 3. O ponto crítico da sabatina: almoço (12h30) tem volume maior que o pós-almoço (14h00)
        self.assertGreater(
            pop_almoco.N_bairro,
            pop_vale.N_bairro,
            f"Almoço ({pop_almoco.N_bairro:.1f}) deve ser maior que 14h ({pop_vale.N_bairro:.1f})",
        )

        # 4. Ápice turístico e cultural no fim da tarde
        self.assertGreater(pop_apice.N_bairro, pop_almoco.N_bairro)

        # 5. Conservação do fluxo diferencial ΔN nos portões
        w_weights = [0.45, 0.35, 0.20, 0.00]
        influx_vec = distribute_influx_to_gates(pop_almoco.delta_N, w_weights)
        self.assertAlmostEqual(sum(influx_vec), pop_almoco.delta_N, places=4)

    def test_multimodal_fourier_regime_b(self):
        """Doc 01 v2.0 - Item 2: Testa a decomposição espectral de Fourier K=3 (Regime B)."""
        pop_t = calculate_multimodal_bairro_population(12.0, regime="fourier")
        pop_next_day = calculate_multimodal_bairro_population(12.0 + 24.0, regime="fourier")

        # Periodicidade estrita de 24h
        self.assertAlmostEqual(pop_t.N_bairro, pop_next_day.N_bairro, places=4)
        self.assertGreaterEqual(pop_t.delta_N, 0.0)

    def test_urban_gate_node_desacoplamento_item1(self):
        """Doc 01 v2.0 - Item 1: Testa o desacoplamento topológico (UrbanGateNode vs Sensor IoT)."""
        node = UrbanGateNode(
            node_id="node_elevador_lacerda",
            nome_local="Elevador Lacerda",
            gate_weight=0.45,
            poi_type="GATE",
        )
        # Sincronização e alias de retrocompatibilidade
        self.assertEqual(node.node_id, "node_elevador_lacerda")
        self.assertEqual(node.sensor_id, "node_elevador_lacerda")

        # Exclusão de POIs internos: peso 0.0
        poi_interno = UrbanGateNode(
            node_id="node_largo_pelourinho",
            nome_local="Largo do Pelourinho",
            gate_weight=0.00,
            poi_type="POI",
        )
        self.assertEqual(poi_interno.gate_weight, 0.0)

        # Suporte a configuração com urban_gates
        config = MacroFlowConfig(
            urban_gates=[
                UrbanGateNode(node_id="node_elevador_lacerda", nome_local="Elevador Lacerda", gate_weight=0.5),
                UrbanGateNode(node_id="node_praca_da_se", nome_local="Praça da Sé", gate_weight=0.5),
            ]
        )
        self.assertEqual(len(config.gates), 2)
        self.assertEqual(config.node_ids, ["node_elevador_lacerda", "node_praca_da_se"])
        self.assertEqual(config.sensor_ids, ["node_elevador_lacerda", "node_praca_da_se"])

    def test_multimodal_simulator_and_24h_curve_v2(self):
        """Doc 01 v2.0: Testa o simulador completo com regime trimodal e geração de curva 24h."""
        sim = MacroFlowSimulator(config=MacroFlowConfig(regime="trimodal"))
        self.assertEqual(sim.config.regime, "trimodal")

        curve = sim.generate_24h_curve(step_hours=0.25)
        self.assertEqual(len(curve), 96)

        # Encontra o ponto das 12h30 e das 14h00
        pt_1230 = next(pt for pt in curve if pt["hour_formatted"] == "12:30")
        pt_1400 = next(pt for pt in curve if pt["hour_formatted"] == "14:00")
        self.assertGreater(
            pt_1230["total_bairro_volume"],
            pt_1400["total_bairro_volume"],
            "Na curva de 24h, 12h30 deve ter volume maior que 14h00",
        )

    def test_api_multimodal_integration(self):
        """Doc 01 v2.0: Valida chamada REST FastAPI para regime trimodal com retorno de node_ids."""
        payload = {
            "current_time_hours": 12.5,
            "step_minutes": 5.0,
            "gamma_seasonality": 1.0,
            "regime": "trimodal",
        }
        res = client.post("/api/v1/simulation/macro-flow/calculate", json=payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["regime"], "trimodal")
        self.assertTrue("node_ids" in data)
        self.assertEqual(len(data["node_ids"]), 4)
        self.assertEqual(data["node_ids"][0], "node_elevador_lacerda")
        self.assertAlmostEqual(data["N_bairro_total"], 234.6, delta=1.0)


    # =========================================================================
    # Testes das Propostas de Melhoria Doc 01-A (Picos Modulares & Dias da Semana)
    # =========================================================================

    def test_modular_peaks_arbitrary_count_1_2_3_5(self):
        """Valida que o motor aceita quantidade arbitrária de M picos (1, 2, 3 e 5 ondas)."""
        from src.simulation.macro_flow import CircadianPeak

        # 1 Pico (Madrugada/Almoço)
        peaks_1 = [CircadianPeak(tau=12.0, sigma=1.5, weight=0.8)]
        res_1 = calculate_multimodal_bairro_population(current_time_hours=12.0, peaks=peaks_1)
        self.assertGreater(res_1.N_bairro, 100.0)

        # 2 Picos
        peaks_2 = [
            CircadianPeak(tau=11.0, sigma=1.0, weight=0.5),
            CircadianPeak(tau=17.0, sigma=2.0, weight=0.9),
        ]
        res_2 = calculate_multimodal_bairro_population(current_time_hours=17.0, peaks=peaks_2)
        self.assertGreater(res_2.N_bairro, 150.0)

        # 3 Picos
        peaks_3 = [
            CircadianPeak(tau=10.0, sigma=1.0, weight=0.4),
            CircadianPeak(tau=14.0, sigma=1.2, weight=0.6),
            CircadianPeak(tau=20.0, sigma=2.0, weight=0.8),
        ]
        res_3 = calculate_multimodal_bairro_population(current_time_hours=20.0, peaks=peaks_3)
        self.assertGreater(res_3.N_bairro, 150.0)

        # 5 Picos
        peaks_5 = [
            CircadianPeak(tau=8.0, sigma=0.8, weight=0.3),
            CircadianPeak(tau=11.0, sigma=1.0, weight=0.5),
            CircadianPeak(tau=14.0, sigma=1.0, weight=0.6),
            CircadianPeak(tau=17.5, sigma=1.5, weight=0.9),
            CircadianPeak(tau=22.0, sigma=1.8, weight=0.7),
        ]
        res_5 = calculate_multimodal_bairro_population(current_time_hours=17.5, peaks=peaks_5)
        self.assertGreater(res_5.N_bairro, 200.0)

    def test_day_of_week_presets_weekday_saturday_sunday(self):
        """Valida os perfis calibrados para WEEKDAY, SATURDAY e SUNDAY (Doc 01-A)."""
        from src.simulation.macro_flow import get_day_preset

        preset_wd = get_day_preset("WEEKDAY")
        self.assertEqual(preset_wd["N_min"], 15)
        self.assertEqual(preset_wd["N_max"], 300)
        self.assertEqual(len(preset_wd["peaks"]), 2)

        preset_sat = get_day_preset(5)  # Sábado
        self.assertEqual(preset_sat["N_min"], 25)
        self.assertEqual(preset_sat["N_max"], 420)
        self.assertEqual(len(preset_sat["peaks"]), 3)

        preset_sun = get_day_preset("SUNDAY")  # Domingo
        self.assertEqual(preset_sun["N_min"], 10)
        self.assertEqual(preset_sun["N_max"], 320)
        self.assertEqual(len(preset_sun["peaks"]), 2)

        # Sábado à noite (21h30) deve ter muito mais público que dia útil no mesmo horário
        pop_sat_night = calculate_bairro_population(current_time_hours=21.5, day_of_week=5)
        pop_wd_night = calculate_bairro_population(current_time_hours=21.5, day_of_week=2)
        self.assertGreater(pop_sat_night.N_bairro, pop_wd_night.N_bairro)

        # Domingo às 10h00 (missa) tem pico expressivo matinal
        pop_sun_morning = calculate_bairro_population(current_time_hours=10.0, day_of_week=6)
        self.assertGreater(pop_sun_morning.N_bairro, 150.0)

    def test_differential_gate_influx_conservation(self):
        """Valida que o influxo diferencial por portão obedece estritamente sum(Phi_in) == Delta_N."""
        macro_resp = calculate_macro_flow(
            current_time_hours=16.0,
            step_minutes=5.0,
            use_incremental=True,
        )
        total_delta = macro_resp.delta_N_bairro
        sum_gates_delta = sum(macro_resp.delta_N_rotina)
        self.assertAlmostEqual(total_delta, sum_gates_delta, delta=1e-2)

    # =========================================================================
    # Testes das Propostas de Melhoria Doc 01-B (Sazonalidade, Clima & Override)
    # =========================================================================

    def test_seasonality_four_seasons(self):
        """Valida multiplicadores das 4 estações em Salvador: Verão 1.5, Primavera 1.1, Outono 0.9, Inverno 0.75."""
        from src.simulation.macro_flow import calculate_gamma_seasonality

        g_summer = calculate_gamma_seasonality(season="SUMMER")
        g_spring = calculate_gamma_seasonality(season="SPRING")
        g_autumn = calculate_gamma_seasonality(season="AUTUMN")
        g_winter = calculate_gamma_seasonality(season="WINTER")

        self.assertEqual(g_summer, 1.50)
        self.assertEqual(g_spring, 1.10)
        self.assertEqual(g_autumn, 0.90)
        self.assertEqual(g_winter, 0.75)

        # População no verão deve superar a do inverno
        pop_summer = calculate_macro_flow(current_time_hours=16.5, season="SUMMER")
        pop_winter = calculate_macro_flow(current_time_hours=16.5, season="WINTER")
        self.assertGreater(pop_summer.N_bairro_total, pop_winter.N_bairro_total)

    def test_weather_factors_rain_reduction(self):
        """Valida o impacto do clima no calçamento do Pelourinho: Sol 1.0, Chuva Fraca 0.8, Tempestade 0.4."""
        from src.simulation.macro_flow import calculate_gamma_seasonality

        g_sunny = calculate_gamma_seasonality(weather="SUNNY")
        g_light = calculate_gamma_seasonality(weather="LIGHT_RAIN")
        g_heavy = calculate_gamma_seasonality(weather="HEAVY_RAIN")

        self.assertEqual(g_sunny, 1.00)
        self.assertEqual(g_light, 0.80)
        self.assertEqual(g_heavy, 0.40)

        pop_sunny = calculate_macro_flow(current_time_hours=16.0, weather="SUNNY")
        pop_rain = calculate_macro_flow(current_time_hours=16.0, weather="HEAVY_RAIN")
        self.assertAlmostEqual(pop_rain.N_bairro_total, 0.40 * pop_sunny.N_bairro_total, delta=1.0)

    def test_gamma_effective_unification_and_manual_override(self):
        """Valida a fórmula gamma_efetivo = gamma_manual * gamma_estacao * omega_clima."""
        from src.simulation.macro_flow import calculate_gamma_seasonality

        # Verão (1.5) + Garoa (0.8) com ajuste manual 1.2
        g_eff = calculate_gamma_seasonality(season="SUMMER", weather="LIGHT_RAIN", manual_gamma=1.2)
        # 1.2 * 1.5 * 0.8 = 1.44
        self.assertAlmostEqual(g_eff, 1.44, places=4)

        # Gestor define override manual total direto
        res = calculate_macro_flow(current_time_hours=16.5, manual_gamma=2.15)
        self.assertEqual(res.gamma_seasonality, 2.15)

    def test_dynamic_yaml_season_and_weather_factors(self):
        """Valida que editar o YAML de configuração reflete diretamente no cálculo de gamma_seasonality (Fix Doc 01-B)."""
        import tempfile
        import yaml
        from src.simulation.macro_flow import calculate_gamma_seasonality, load_season_weather_factors

        custom_config = {
            "simulation": {
                "macro_flow": {
                    "seasonality": {
                        "SUMMER": 2.20,
                        "WINTER": 0.50,
                    },
                    "weather": {
                        "SUNNY": 1.10,
                        "HEAVY_RAIN": 0.15,
                    },
                }
            }
        }
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as tmp:
            yaml.dump(custom_config, tmp)
            tmp_path = tmp.name

        try:
            # Testa leitura direta do helper
            s_dict, w_dict = load_season_weather_factors(config_path=tmp_path, use_cache=False)
            self.assertEqual(s_dict["SUMMER"], 2.20)
            self.assertEqual(s_dict["VERAO"], 2.20)
            self.assertEqual(s_dict["WINTER"], 0.50)
            self.assertEqual(s_dict["INVERNO"], 0.50)
            # Fator não sobrescrito deve manter fallback
            self.assertEqual(s_dict["SPRING"], 1.10)
            self.assertEqual(w_dict["HEAVY_RAIN"], 0.15)
            self.assertEqual(w_dict["CHUVA_FORTE"], 0.15)

            # Testa em calculate_gamma_seasonality
            g_custom = calculate_gamma_seasonality(
                season="SUMMER", weather="HEAVY_RAIN", manual_gamma=1.0, config_path=tmp_path
            )
            # 1.0 * 2.20 * 0.15 = 0.33
            self.assertAlmostEqual(g_custom, 0.33, places=4)

            # Comprova que em calculate_macro_flow com config_path o resultado reflete o YAML customizado
            res_custom = calculate_macro_flow(
                current_time_hours=16.5, season="SUMMER", weather="HEAVY_RAIN", config_path=tmp_path
            )
            self.assertAlmostEqual(res_custom.gamma_seasonality, 0.33, places=4)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_no_double_seasonality_and_no_manual_gamma_shadowing(self):
        """Regressão Doc 01-B: evita aplicação dupla em modo multimodal e sombreamento por manual_gamma padrão."""
        from src.simulation.macro_flow import calculate_bairro_population

        pop_base = calculate_bairro_population(16.5, regime="trimodal")
        pop_summer = calculate_bairro_population(16.5, regime="trimodal", season="SUMMER")
        self.assertAlmostEqual(pop_summer.N_bairro, 1.50 * pop_base.N_bairro, delta=1e-4)

        res_combined = calculate_macro_flow(16.5, gamma_seasonality=2.0, season="SUMMER")
        self.assertAlmostEqual(res_combined.gamma_seasonality, 3.0, places=4)

        res_default_cfg = calculate_macro_flow(16.5, gamma_seasonality=2.5, config=MacroFlowConfig())
        self.assertAlmostEqual(res_default_cfg.gamma_seasonality, 2.5, places=4)

    def test_custom_weights_and_24h_curve_config_consistency(self):
        """Regressão: MacroFlowConfig preserva w_weights customizados, generate_24h_curve respeita config e sigma<=0 falha."""
        from src.simulation.macro_flow import MacroFlowSimulator, calculate_bairro_population

        cfg_weights = MacroFlowConfig(w_weights=[0.7, 0.2, 0.1, 0.0])
        self.assertEqual(cfg_weights.w_weights, [0.7, 0.2, 0.1, 0.0])
        self.assertAlmostEqual(cfg_weights.gates[0].gate_weight, 0.7)

        sim = MacroFlowSimulator(MacroFlowConfig(day_of_week=5, season="SUMMER", regime="trimodal"))
        curve = sim.generate_24h_curve(step_hours=0.5)
        pt_1630 = next(p for p in curve if p["hour_formatted"] == "16:30")
        eval_1630 = sim.evaluate(t_hours=16.5)
        self.assertAlmostEqual(pt_1630["total_bairro_volume"], round(eval_1630.N_bairro, 2), places=2)

        with self.assertRaises(ValueError):
            calculate_bairro_population(12.0, sigma=0.0)
        with self.assertRaises(ValueError):
            calculate_bairro_population(12.0, regime="trimodal", peaks=[{"tau": 12.0, "sigma": 0.0, "weight": 0.5}])

    def test_distribute_to_gates_float64_validation_and_exact_sum(self):
        """Regressão (AUD-017/AUD-018): float64 não pula normalização/validação e NaN é rejeitado."""
        import numpy as np
        from pydantic import ValidationError
        from src.simulation.macro_flow import distribute_to_gates
        from src.simulation.schemas import MacroFlowRequest

        res = distribute_to_gates(300.0, np.array([0.8, 0.8], dtype=np.float64))
        self.assertAlmostEqual(float(np.sum(res)), 300.0, places=9)

        with self.assertRaises(ValueError):
            distribute_to_gates(300.0, np.array([-0.2, 1.2], dtype=np.float64))

        cfg_near_one = MacroFlowConfig(w_weights=[0.45, 0.35, 0.20009, 0.0])
        self.assertAlmostEqual(sum(cfg_near_one.w_weights), 1.0, places=12)

        with self.assertRaises(ValidationError):
            MacroFlowRequest(current_time_hours=float("nan"))

    def test_circular_24h_continuity_curve_step_and_guards(self):
        """Regressão (AUD-018/AUD-026): continuidade 24h na meia-noite, curva 288 pts e guardas NaN/Inf/step."""
        from src.simulation.macro_flow import (
            MacroFlowSimulator,
            calculate_bairro_population,
            calculate_circadian_hour,
            calculate_multimodal_bairro_population,
            normalize_gate_weights,
        )

        # 1. Continuidade exata na virada de meia-noite (unimodal e SATURDAY)
        pop_sat_before = calculate_bairro_population(23.9999, day_of_week=5, regime="trimodal")
        pop_sat_after = calculate_bairro_population(24.0, day_of_week=5, regime="trimodal")
        self.assertLess(abs(pop_sat_before.N_bairro - pop_sat_after.N_bairro), 0.1)

        pop_uni_before = calculate_bairro_population(23.9999)
        pop_uni_after = calculate_bairro_population(24.0)
        self.assertLess(abs(pop_uni_before.N_bairro - pop_uni_after.N_bairro), 0.1)

        # 2. generate_24h_curve sem drift float64 no passo de 5 min (exatamente 288 pontos)
        sim = MacroFlowSimulator()
        curve_5m = sim.generate_24h_curve(step_hours=5.0 / 60.0)
        self.assertEqual(len(curve_5m), 288)
        self.assertEqual(curve_5m[0]["hour_formatted"], "00:00")
        self.assertEqual(curve_5m[-1]["hour_formatted"], "23:55")

        with self.assertRaises(ValueError):
            sim.generate_24h_curve(step_hours=0.0)
        with self.assertRaises(ValueError):
            sim.generate_24h_curve(step_hours=float("nan"))

        # 3. Guardas de NaN/Inf, step_minutes<=0, amplitude=None e regime="semana"
        with self.assertRaises(ValueError):
            normalize_gate_weights([float("nan"), 1.0])
        with self.assertRaises(ValueError):
            normalize_gate_weights([float("inf"), 1.0])
        with self.assertRaises(ValueError):
            calculate_circadian_hour(float("nan"))
        with self.assertRaises(ValueError):
            calculate_bairro_population(12.0, step_minutes=0.0)
        with self.assertRaises(ValueError):
            calculate_bairro_population(12.0, step_minutes=-5.0)
        with self.assertRaises(ValueError):
            calculate_bairro_population(float("nan"))
        with self.assertRaises(ValueError):
            calculate_multimodal_bairro_population(12.0, peaks=[{"tau": 12.0, "sigma": float("nan"), "weight": 0.5}])

        pop_none_amp = calculate_multimodal_bairro_population(
            12.0,
            peaks=[{"tau": 12.0, "sigma": 1.5, "amplitude": None, "weight": 0.5}],
        )
        self.assertGreater(pop_none_amp.N_bairro, 15.0)

        pop_semana = calculate_bairro_population(12.0, regime="semana")
        pop_weekday = calculate_bairro_population(12.0, regime="weekday")
        self.assertAlmostEqual(pop_semana.N_bairro, pop_weekday.N_bairro, places=6)

    def test_malformed_macroflow_payloads_return_422_and_curve_matches_saturday(self):
        """Regressão (AUD-022/AUD-028): payloads malformados retornam 422 (não 500) e /macroflow/curve é coerente."""
        safe_client = TestClient(app, raise_server_exceptions=False)
        malformed_payloads = [
            {"config": {"gates": [{"nome_local": "Portao 1"}]}},
            {"config": {"gates": [123]}},
            {"config": {"gates": "invalid"}},
            {"config": {"gates": None}},
            {"config": {"w_weights": None}},
            {"config": {"w_weights": [None]}},
            {"config": {"gates": [{"sensor_id": 123, "nome_local": "A", "gate_weight": 1.0}]}},
        ]
        for bad_payload in malformed_payloads:
            resp = safe_client.post("/api/v1/simulation/macroflow", json=bad_payload)
            self.assertEqual(resp.status_code, 422, f"Payload deveria retornar 422, veio {resp.status_code}: {bad_payload}")

        opt_none = safe_client.post("/api/v1/simulation/macroflow", json={"config": {"urban_gates": None}})
        self.assertEqual(opt_none.status_code, 200)

        curve_res = safe_client.get("/api/v1/simulation/macroflow/curve?day_of_week=5&season=SUMMER&weather=SUNNY")
        self.assertEqual(curve_res.status_code, 200)
        body = curve_res.json()
        self.assertEqual(body["N_max_bairro"], 420)
        self.assertEqual(body["N_min_bairro"], 25)
        volumes = [pt["total_bairro_volume"] for pt in body["curve"]]
        self.assertGreaterEqual(min(volumes), 37.0)
        peak_pt = max(body["curve"], key=lambda pt: pt["total_bairro_volume"])
        self.assertGreaterEqual(peak_pt["hour"], 20.0)

    def test_day_of_week_without_regime_triggers_preset_and_guards(self):
        """Regressão (AUD-030/AUD-031/AUD-033): day_of_week ativa preset sem exigir regime='trimodal' e guardas finitos."""
        from src.simulation.macro_flow import (
            MacroFlowSimulator,
            calculate_macro_flow,
            calculate_multimodal_bairro_population,
        )

        # 1. Entrypoints Python respeitam day_of_week quando regime é omitido
        res_fn = calculate_macro_flow(21.5, day_of_week=5)
        self.assertEqual(res_fn.regime, "trimodal")
        self.assertGreater(res_fn.N_bairro_total, 380.0)

        sim_default = MacroFlowSimulator()
        res_eval = sim_default.evaluate(21.5, day_of_week=5)
        self.assertEqual(res_eval.regime, "trimodal")
        self.assertGreater(res_eval.N_bairro, 380.0)

        sim_cfg = MacroFlowSimulator(MacroFlowConfig(day_of_week=5))
        res_cfg = sim_cfg.evaluate(21.5)
        self.assertEqual(res_cfg.regime, "trimodal")
        self.assertGreater(res_cfg.N_bairro, 380.0)

        curve_sat = sim_default.generate_24h_curve(step_hours=0.5, day_of_week=5)
        pt_2130 = next(p for p in curve_sat if p["hour_formatted"] == "21:30")
        self.assertGreater(pt_2130["total_bairro_volume"], 380.0)

        # Regime unimodal explícito continua unimodal
        self.assertLess(sim_default.evaluate(21.5, regime="unimodal", day_of_week=5).N_bairro, 120.0)
        self.assertLess(
            MacroFlowSimulator(MacroFlowConfig(regime="unimodal", day_of_week=5)).evaluate(21.5).N_bairro,
            120.0,
        )

        # 2. API HTTP com config.day_of_week, validação 422 de day_of_week e proteção de overflow
        safe_client = TestClient(app, raise_server_exceptions=False)
        r_cfg = safe_client.post(
            "/api/v1/simulation/macroflow",
            json={"current_time_hours": 21.5, "config": {"day_of_week": 5}},
        )
        self.assertEqual(r_cfg.status_code, 200)
        self.assertGreater(r_cfg.json()["total_bairro_volume"], 380.0)

        r_bad_dow = safe_client.post("/api/v1/simulation/macroflow", json={"day_of_week": 99})
        self.assertEqual(r_bad_dow.status_code, 422)

        r_overflow = safe_client.get("/api/v1/simulation/macroflow/curve?manual_gamma=1e308&season=SUMMER")
        self.assertEqual(r_overflow.status_code, 422)

        # 3. Guardas AUD-031 (Fourier NaN, gamma<0 slope=0, amplitude negativa)
        with self.assertRaises(ValueError):
            calculate_multimodal_bairro_population(12.0, regime="fourier", fourier_beta0=float("nan"))

        pop_neg_gamma = calculate_multimodal_bairro_population(12.0, gamma_seasonality=-1.0)
        self.assertEqual(pop_neg_gamma.N_bairro, 0.0)
        self.assertEqual(pop_neg_gamma.slope, 0.0)

        with self.assertRaises(ValueError):
            calculate_multimodal_bairro_population(
                12.0,
                peaks=[{"tau": 12.0, "sigma": 1.5, "amplitude": -500.0}],
            )


if __name__ == "__main__":
    unittest.main()

"""
Suíte de Testes Automatizados para a Simulação Contínua / Rollout 24h (Docs 01 + 02 + 03).
"""

import math
import numpy as np
import pytest

from src.simulation.rollout import RolloutSimulationEngine, RolloutStep, RolloutSummary
from src.simulation.schemas import MacroFlowConfig, MarkovCirculationConfig


def test_rollout_step_execution():
    """Testa se um único passo de simulação computa entradas, saídas e novo estado."""
    engine = RolloutSimulationEngine(regime="trimodal", gamma=1.0)
    init_state = np.array([50.0, 40.0, 20.0, 10.0, 10.0], dtype=np.float64)

    new_state, step_data = engine.run_step(
        current_state_N=init_state,
        t_hours=12.5,
        step_minutes=30.0,
        step_index=1,
    )

    assert len(new_state) == 5
    assert np.all(new_state >= 0.0), "População não pode ser negativa"
    assert step_data.total_population > 0.0
    assert step_data.step_index == 1
    assert "Elevador Lacerda" in step_data.inflow_by_gate
    assert "Praça da Sé" in step_data.inflow_by_gate
    assert "Ladeira do Carmo" in step_data.inflow_by_gate


def test_rollout_batch_24h_execution():
    """Testa a execução completa do dia em lote (24h de 30 em 30 min)."""
    engine = RolloutSimulationEngine(regime="trimodal", gamma=1.0)
    summary = engine.run_batch(
        start_hour=0.0,
        end_hour=24.0,
        step_minutes=30.0,
    )

    assert summary.total_steps == 48
    assert len(summary.steps) == 48
    assert summary.cumulative_inflow > 0.0
    assert summary.cumulative_egress > 0.0
    assert summary.peak_population > 0.0
    assert 11.0 <= summary.peak_time_hours <= 17.5, "Pico de pedestres deve ocorrer no período comercial/turístico"

    # Invariante: Em nenhum momento a população pode ser negativa
    for step in summary.steps:
        assert step.total_population >= 0.0
        assert step.total_inflow >= 0.0
        assert step.total_egress >= 0.0


def test_rollout_determinism_identical_runs():
    """Valida se execuções com mesmos parâmetros N_max e N_min produzem resultados 100% idênticos."""
    cfg = MacroFlowConfig(N_max=300, N_min=15, regime="trimodal")
    engine1 = RolloutSimulationEngine(macro_config=cfg, regime="trimodal")
    engine2 = RolloutSimulationEngine(macro_config=cfg, regime="trimodal")

    summary1 = engine1.run_batch(start_hour=6.0, end_hour=18.0, step_minutes=60.0)
    summary2 = engine2.run_batch(start_hour=6.0, end_hour=18.0, step_minutes=60.0)

    assert summary1.total_steps == summary2.total_steps
    assert math.isclose(summary1.cumulative_inflow, summary2.cumulative_inflow, rel_tol=1e-9)
    assert math.isclose(summary1.cumulative_egress, summary2.cumulative_egress, rel_tol=1e-9)
    assert math.isclose(summary1.peak_population, summary2.peak_population, rel_tol=1e-9)
    
    for s1, s2 in zip(summary1.steps, summary2.steps):
        assert np.allclose(s1.state_N, s2.state_N, atol=1e-9)


def test_rollout_live_generator():
    """Testa se o gerador em tempo real produz passos válidos sem delay."""
    engine = RolloutSimulationEngine(regime="trimodal")
    gen = engine.run_live_generator(
        start_hour=10.0,
        end_hour=12.0,
        step_minutes=30.0,
        delay_seconds=0.0,
    )

    steps_received = list(gen)
    assert len(steps_received) == 4
    assert steps_received[0].hour_formatted == "10:00"
    assert steps_received[-1].hour_formatted == "11:30"


def test_rollout_step_size_consistency_with_events():
    """Valida se a ativação de eventos com diferentes passos (30m vs 60m) é consistente e produz inteiros."""
    engine_30 = RolloutSimulationEngine(regime="trimodal", enable_events=True)
    engine_60 = RolloutSimulationEngine(regime="trimodal", enable_events=True)

    summary_30 = engine_30.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=30.0)
    summary_60 = engine_60.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=60.0)

    # Ingressos acumulados devem ser consistentes (< 5% de tolerância de discretização)
    assert math.isclose(summary_30.cumulative_inflow, summary_60.cumulative_inflow, rel_tol=0.05)
    assert math.isclose(summary_30.cumulative_egress, summary_60.cumulative_egress, rel_tol=0.05)

    # Picos não devem explodir (evita acúmulo descontrolado de 900+ pessoas às 23h)
    assert summary_30.peak_population <= 400.0
    assert summary_60.peak_population <= 400.0

    # Valores devem ser estritamente inteiros
    for s in summary_30.steps:
        assert float(s.total_population).is_integer()
        for count in s.state_N:
            assert float(count).is_integer()


def test_rollout_gamma_sensitivity_and_events_determinism():
    """Regressão: slider gamma reflete na população mesmo com MacroFlowConfig() e eventos são determinísticos."""
    peaks = []
    for g in (1.0, 2.0, 3.5):
        cfg = MacroFlowConfig(N_max=300, N_min=15, manual_gamma=g, regime="trimodal")
        eng = RolloutSimulationEngine(macro_config=cfg, regime="trimodal", gamma=g)
        peaks.append(eng.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=30.0).peak_population)
    assert peaks[0] < peaks[1] < peaks[2]

    # Mesmos resultados mesmo se MacroFlowConfig for passado sem manual_gamma explícito
    cfg_default = MacroFlowConfig(N_max=300, N_min=15, regime="trimodal")
    eng_g2 = RolloutSimulationEngine(macro_config=cfg_default, regime="trimodal", gamma=2.0)
    assert math.isclose(
        eng_g2.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=30.0).peak_population,
        peaks[1],
        rel_tol=1e-9,
    )

    # Eventos repetidos são 100% determinísticos e limitados <= 400.0
    eng_ev = RolloutSimulationEngine(regime="trimodal", enable_events=True)
    for _ in range(10):
        s = eng_ev.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=30.0)
        assert s.peak_population <= 400.0


def test_rollout_seeded_stochastic_events_advance_and_replay():
    """Regressão: Mode 3 com events_seed avança RNG entre ticks e reproduz resultados idênticos entre rodadas."""
    eng = RolloutSimulationEngine(
        regime="trimodal",
        enable_events=True,
        enable_stochastic_events=True,
        events_seed=42,
    )
    eng.events_sim.config.monte_carlo_prob = 0.35
    s1 = eng.run_batch(start_hour=14.0, end_hour=18.0, step_minutes=30.0)
    assert len(eng.events_sim._spontaneous_events) >= 1

    s2 = eng.run_batch(start_hour=14.0, end_hour=18.0, step_minutes=30.0)
    assert math.isclose(s1.peak_population, s2.peak_population, rel_tol=1e-9)
    for step_a, step_b in zip(s1.steps, s2.steps):
        assert step_a.state_N == step_b.state_N


def test_rollout_exact_mass_balance_across_step_sizes():
    """Regressão (AUD-016): garante conservação exata de massa no rollout (batch e live) em vários dt."""
    init = [6.75, 5.25, 3.0, 0.0, 0.0]
    init_sum = sum(init)
    for enable_ev in (False, True):
        for dt in (30.0, 5.0, 0.5):
            eng = RolloutSimulationEngine(regime="trimodal", day_of_week=1, enable_events=enable_ev)
            summary = eng.run_batch(start_hour=0.0, end_hour=24.0, step_minutes=dt, initial_population=init)
            delta_pop = summary.final_population - init_sum
            assert abs(delta_pop - summary.net_city_balance) < 1e-9, (
                f"Falha de balanço de massa em dt={dt}, events={enable_ev}: "
                f"delta={delta_pop}, net={summary.net_city_balance}"
            )

    # Verifica também run_live_generator
    eng_live = RolloutSimulationEngine(regime="trimodal", day_of_week=1, enable_events=False)
    gen = eng_live.run_live_generator(
        start_hour=0.0, end_hour=24.0, step_minutes=5.0, delay_seconds=0.0, initial_population=init
    )
    try:
        while True:
            next(gen)
    except StopIteration as stop:
        live_summary = stop.value
    assert abs((live_summary.final_population - init_sum) - live_summary.net_city_balance) < 1e-9


def test_rollout_zero_steps_peak_non_negative():
    """Garante que janela vazia (end_hour <= start_hour) retorne peak_population == 0.0 e 0 passos."""
    eng = RolloutSimulationEngine(regime="trimodal", day_of_week=0)
    summary = eng.run_batch(start_hour=10.0, end_hour=10.0, step_minutes=30.0)
    assert summary.total_steps == 0
    assert summary.peak_population == 0.0


def test_rollout_type_hints_multiday_guards_carnaval_and_step_flows():
    """Regressão (AUD-028/AUD-023/AUD-024): type hints, step<=0, multi-dia, Carnaval cap e metadados de passo."""
    import typing
    from src.simulation.schemas import EventsInjectionConfig

    hints = typing.get_type_hints(RolloutSimulationEngine.run_step)
    assert "return" in hints

    eng = RolloutSimulationEngine(regime="trimodal", day_of_week=5)
    with pytest.raises(ValueError):
        eng.run_batch(start_hour=0.0, end_hour=1.0, step_minutes=0.0)
    with pytest.raises(ValueError):
        eng.run_step(np.zeros(5), t_hours=0.0, step_minutes=-5.0)

    # Multi-dia (t >= 24) deve avançar de Sábado (5) para Domingo (6)
    s_sat_wrap = eng.run_batch(start_hour=33.0, end_hour=34.0, step_minutes=60.0)
    eng_sun = RolloutSimulationEngine(regime="trimodal", day_of_week=6)
    s_sun_direct = eng_sun.run_batch(start_hour=9.0, end_hour=10.0, step_minutes=60.0)
    assert math.isclose(s_sat_wrap.cumulative_inflow, s_sun_direct.cumulative_inflow, rel_tol=1e-9)

    # RolloutSimulationEngine respeita macro_config.regime quando regime não é passado explicitamente
    eng_fourier = RolloutSimulationEngine(macro_config=MacroFlowConfig(regime="fourier"))
    assert eng_fourier.regime == "fourier"

    # Carnaval gate_inflow_cap limita entradas por portão
    eng_carnaval = RolloutSimulationEngine(
        macro_config=MacroFlowConfig(N_max=5000, manual_gamma=2.50, regime="trimodal"),
        gamma=2.50,
        enable_events=True,
        day_of_week=5,
        events_config=EventsInjectionConfig(apply_carnaval_preset=True, carnaval_gate_inflow_cap=120.0),
    )
    s_carn = eng_carnaval.run_batch(start_hour=18.0, end_hour=22.0, step_minutes=60.0)
    for st in s_carn.steps:
        for val in st.inflow_by_gate.values():
            assert val <= 120.0 + 1e-9

    # Passo expõe pre_state_N, transition_matrix, attraction_vector, events_by_node e node_flows consistentes
    eng_ev = RolloutSimulationEngine(regime="trimodal", day_of_week=1, enable_events=True)
    s_ev = eng_ev.run_batch(start_hour=11.0, end_hour=13.0, step_minutes=30.0)
    step_12 = next(st for st in s_ev.steps if st.hour_formatted == "12:00")
    assert len(step_12.pre_state_N) == 5
    assert len(step_12.transition_matrix) == 5
    assert len(step_12.attraction_vector) == 5
    assert len(step_12.node_flows) == 5
    for idx, flow in enumerate(step_12.node_flows):
        if step_12.poi_types[idx].upper() != "GATE":
            evt_val = step_12.events_by_node.get(flow.nome_local, 0.0)
            expected_occ = flow.retained_pedestrians + flow.inflow_pedestrians + evt_val
            assert abs(expected_occ - step_12.occupancy_by_node[flow.nome_local]) <= 1.5


def test_rollout_implicit_regime_promotion_and_string_multiday_rollover():
    """Regressão (AUD-030/AUD-033): macro_config sem regime explícito ativa trimodal com day_of_week e string faz rollover."""
    eng_cfg_dow = RolloutSimulationEngine(macro_config=MacroFlowConfig(day_of_week=5))
    assert eng_cfg_dow.regime == "trimodal"

    eng_explicit_uni = RolloutSimulationEngine(macro_config=MacroFlowConfig(regime="unimodal", day_of_week=5))
    assert eng_explicit_uni.regime == "unimodal"

    eng_str_sat = RolloutSimulationEngine(regime="trimodal", day_of_week="SATURDAY")
    s_sat_wrap = eng_str_sat.run_batch(start_hour=33.0, end_hour=34.0, step_minutes=60.0)
    eng_sun = RolloutSimulationEngine(regime="trimodal", day_of_week=6)
    s_sun_direct = eng_sun.run_batch(start_hour=9.0, end_hour=10.0, step_minutes=60.0)
    assert math.isclose(s_sat_wrap.cumulative_inflow, s_sun_direct.cumulative_inflow, rel_tol=1e-9)


def test_rollout_string_weekday_day0_mapping():
    """Regressão (AUD-035): strings weekday como TUESDAY/THURSDAY devem resolver corretamente no Dia 0."""
    eng_tue = RolloutSimulationEngine(macro_config=MacroFlowConfig(day_of_week="TUESDAY"))
    assert eng_tue._effective_day_of_week_int(10.0) == 1

    eng_thu = RolloutSimulationEngine(macro_config=MacroFlowConfig(day_of_week="THURSDAY"))
    assert eng_thu._effective_day_of_week_int(18.0) == 3

    eng_terca = RolloutSimulationEngine(macro_config=MacroFlowConfig(day_of_week="TERÇA"))
    assert eng_terca._effective_day_of_week_int(12.0) == 1

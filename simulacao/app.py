"""
Gêmeo Digital IoT Pelourinho — Dashboard Interativo de Simulação Estocástica.
UNIFACS — Iniciação Científica (IC).

Para executar:
  streamlit run simulacao/app.py
"""

import os
import sys

# Injeta caminhos do backend no Python path
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
BACKEND_DIR = os.path.join(PROJECT_ROOT, "backend")

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
if os.path.join(BACKEND_DIR, "src") not in sys.path:
    sys.path.insert(0, os.path.join(BACKEND_DIR, "src"))

import streamlit as st
import numpy as np

from src.simulation.rollout import RolloutSimulationEngine
from src.simulation.schemas import EventsInjectionConfig, MacroFlowConfig
from simulacao.components.sidebar import render_sidebar
from simulacao.components.cartesian_view import render_cartesian_view
from simulacao.components.node_cards import render_node_cards
from simulacao.components.markov_view import render_markov_view
from simulacao.components.timeline_view import render_timeline_charts


def main():
    st.set_page_config(
        page_title="Gêmeo Digital IoT — Pelourinho",
        page_icon="🏙️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # 1. Renderiza Controles da Barra Lateral
    params = render_sidebar()

    # 2. Cabeçalho Principal
    st.title("🏙️ Gêmeo Digital IoT — Centro Histórico do Pelourinho")
    st.markdown(
        """
        **Iniciação Científica (UNIFACS)** | **Arquitetura de Dados Sintéticos (Docs 01, 02 e 03)**  
        *Simulação contínua do fluxo de pedestres, circulação estocástica por Cadeias de Markov e balanço estrito de portaria.*
        """
    )
    st.markdown("---")

    # 3. Inicializa o Motor de Simulação
    effective_manual_gamma = 2.50 if params["apply_carnaval_preset"] else params["gamma"]
    macro_cfg = MacroFlowConfig(
        N_max=params["n_max"],
        N_min=params["n_min"],
        manual_gamma=effective_manual_gamma,
        regime=params["regime"],
        day_of_week=params["day_of_week"],
        season=params["season"],
        weather=params["weather"],
    )

    enable_cultural_events = bool(params["enable_events"] or params["apply_carnaval_preset"])
    enable_any_events = bool(enable_cultural_events or params["enable_stochastic_events"])

    events_cfg = EventsInjectionConfig(
        enable_mode1=enable_cultural_events,
        enable_mode2=enable_cultural_events,
        enable_mode3=params["enable_stochastic_events"],
        apply_carnaval_preset=params["apply_carnaval_preset"],
    )

    engine = RolloutSimulationEngine(
        macro_config=macro_cfg,
        regime=params["regime"],
        gamma=effective_manual_gamma,
        enable_events=enable_any_events,
        day_of_week=params["day_of_week"],
        enable_stochastic_events=params["enable_stochastic_events"],
        events_seed=42 if params["enable_stochastic_events"] else None,
        events_config=events_cfg,
    )

    # 4. Pré-computa a Simulação Completa de 24 Horas
    summary = engine.run_batch(
        start_hour=0.0,
        end_hour=24.0,
        step_minutes=params["step_minutes"],
    )

    # 5. Seletor de Horário para Inspeção Instantânea (preserva horário ao trocar Δt)
    col_time, col_info = st.columns([3, 1])
    with col_time:
        hour_labels = [step.hour_formatted for step in summary.steps]
        target_t = st.session_state.get("selected_time_hours", 12.0)
        closest_step = min(summary.steps, key=lambda s: abs(s.time_hours - target_t))
        if st.session_state.get("inspection_hour_slider") not in hour_labels:
            st.session_state["inspection_hour_slider"] = closest_step.hour_formatted
        selected_hour_str = st.select_slider(
            "🕒 Navegar pelo Relógio da Cidade (Horário de Inspeção):",
            options=hour_labels,
            key="inspection_hour_slider",
            help="Arraste para inspecionar exatamente o estado e o balanço em qualquer horário do dia.",
        )
    with col_info:
        selected_step_idx = hour_labels.index(selected_hour_str)
        curr_step = summary.steps[selected_step_idx]
        st.session_state["selected_time_hours"] = curr_step.time_hours
        tot_pop = int(round(curr_step.total_population))
        net_flux = int(round(curr_step.net_flux))
        st.metric(
            label="Lotação no Horário",
            value=f"{tot_pop:,} pess.",
            delta=f"{net_flux:+d} fluxo líquido",
        )

    # 6. Abas Principais da Aplicação
    tab_cartesian, tab_dashboard, tab_timeline, tab_markov, tab_doc = st.tabs([
        "🗺️ Plano Cartesiano 2D & Calor de Tráfego",
        "📊 Cards dos Nós (Balanço Físico)",
        "📈 Curvas de 24 Horas & Balanço",
        "🔄 Matriz de Transição P(t)",
        "📖 Metodologia & Legendas da IC",
    ])

    with tab_cartesian:
        render_cartesian_view(
            step_info=curr_step,
            sim=engine.markov_sim,
            step_minutes=params["step_minutes"],
            day_of_week=params["day_of_week"],
        )

    with tab_dashboard:
        render_node_cards(
            step_info=curr_step,
            node_flows=curr_step.node_flows,
            alpha_vector=curr_step.attraction_vector,
        )

    with tab_timeline:
        render_timeline_charts(summary=summary)

    with tab_markov:
        render_markov_view(
            sim=engine.markov_sim,
            t_hours=curr_step.time_hours,
            step_minutes=params["step_minutes"],
            current_state_N=curr_step.pre_state_N or curr_step.state_N,
            step_info=curr_step,
            day_of_week=params["day_of_week"],
        )

    with tab_doc:
        st.subheader("📚 Guia de Metodologia & Fundamentação Teórica")
        st.markdown(
            f"""
            ### Estrutura do Gêmeo Digital IoT
            * **Doc 01 (Módulo de Entrada)**: Curva circadiana com regime **{params['regime'].upper()}**. Gera novos ingressos ($\\Delta N$) apenas nos portões externos ($w_g$).
            * **Doc 02 (Injeção de Eventos)**: Pulsos culturais pontuais ($E(t)$) em praças internas.
            * **Doc 03 (Circulação de Rede & Markov)**: Matriz $\\mathbf{{P}}(t)$ calibrada por modelo gravitacional ($e^{{-\\lambda d_{{ij}}}}$) com inércia e taxa de evasão nos portões ($p_{{\\text{{exit}}}}$).
            * **Doc 04 (Sensoriamento IoT)**: Saturação logística de Richards e ruído de medição de Ornstein-Uhlenbeck.
            
            ---
            ### Legenda e Significado das Variáveis:
            | Nomenclatura | O que representa fisicamente? |
            | :--- | :--- |
            | **Lotação Atual ($N_j$)** | Total de pedestres presentes fisicamente naquele nó no instante inspecionado. |
            | **Entrada (Portões)** | Novos indivíduos vindos do exterior de Salvador que ingressaram no Pelourinho neste passo. |
            | **Saída / Egress (Portões)** | Pedestres que encerraram a visita ao centro histórico e foram embora da cidade por este portão. |
            | **Chegadas / Partidas (Praças)** | Migração interna de pedestres caminhando entre as ruas e praças do Pelourinho. |
            | **Permanência (POIs)** | Pedestres que permaneceram no mesmo local descansando, consumindo ou visitando atrativos. |
            """
        )


if __name__ == "__main__":
    main()

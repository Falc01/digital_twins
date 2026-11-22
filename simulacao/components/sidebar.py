"""
Módulo de Controles da Barra Lateral (Sidebar) do Dashboard de Simulação.
"""

from typing import Any, Dict
import streamlit as st


def render_sidebar() -> Dict[str, Any]:
    """
    Renderiza os controles interativos da barra lateral e retorna o dicionário de parâmetros.
    """
    with st.sidebar:
        st.title("⚙️ Painel de Controle")
        st.caption("Gêmeo Digital IoT Pelourinho — UNIFACS")
        st.divider()

        st.subheader("1. Parâmetros Populacionais")
        n_max = st.number_input(
            "Capacidade Máxima (N_max)",
            min_value=50,
            max_value=5000,
            value=300,
            step=50,
            key="sidebar_n_max",
            help="Lotação máxima teórica do bairro no ápice diário (pessoas).",
        )
        n_min_cap = min(200, int(n_max))
        if "sidebar_n_min" not in st.session_state:
            st.session_state["sidebar_n_min"] = min(15, n_min_cap)
        else:
            st.session_state["sidebar_n_min"] = min(max(0, int(st.session_state["sidebar_n_min"])), n_min_cap)
        n_min = st.number_input(
            "Piso da Madrugada (N_min)",
            min_value=0,
            max_value=n_min_cap,
            step=5,
            key="sidebar_n_min",
            help="Contagem basal de pessoas na madrugada deserta (pessoas).",
        )
        carnaval_active = bool(st.session_state.get("sidebar_carnaval_preset", False))
        gamma = st.slider(
            "Fator Sazonal Manual (γ)",
            min_value=0.3,
            max_value=3.5,
            value=1.0,
            step=0.1,
            disabled=carnaval_active,
            key="sidebar_gamma",
            help="0.4 = Chuva forte, 1.0 = Dia útil, 1.5 = Verão, 2.5 = Carnaval (Doc 02).",
        )
        if carnaval_active:
            st.caption("🎭 Preset Carnaval ativo: γ fixado em 2.50x.")

        st.divider()
        st.subheader("2. Calendário, Clima & Regime (Docs 01-A/B)")
        day_labels = {
            0: "Segunda-feira",
            1: "Terça-feira (Terça da Benção)",
            2: "Quarta-feira",
            3: "Quinta-feira (Ensaio Dida)",
            4: "Sexta-feira",
            5: "Sábado (Noturno / Gandhy)",
            6: "Domingo (Missas / Mirantes)",
        }
        day_of_week = st.selectbox(
            "Dia da Semana",
            options=list(day_labels.keys()),
            index=0,
            format_func=lambda d: day_labels.get(d, str(d)),
            key="sidebar_day_of_week",
            help="Modula a curva circadiana (Doc 01-A), calendário cultural (Doc 02) e atratividades/egress (Doc 03).",
        )
        season_labels = {
            None: "Neutra (1.00x)",
            "SUMMER": "Verão (1.50x)",
            "SPRING": "Primavera (1.10x)",
            "AUTUMN": "Outono (0.90x)",
            "WINTER": "Inverno (0.75x)",
        }
        season = st.selectbox(
            "Estação do Ano (Doc 01-B)",
            options=list(season_labels.keys()),
            index=0,
            format_func=lambda s: season_labels.get(s, str(s)),
            key="sidebar_season",
        )
        weather_labels = {
            "SUNNY": "Ensolarado (1.00x)",
            "LIGHT_RAIN": "Chuva Fraca (0.80x)",
            "HEAVY_RAIN": "Chuva Forte (0.40x)",
        }
        weather = st.selectbox(
            "Condição Climática (Doc 01-B)",
            options=list(weather_labels.keys()),
            index=0,
            format_func=lambda w: weather_labels.get(w, str(w)),
            key="sidebar_weather",
        )
        regime = st.selectbox(
            "Regime de Modelagem",
            options=["trimodal", "unimodal", "fourier"],
            index=0,
            key="sidebar_regime",
            format_func=lambda x: {
                "trimodal": "Trimodal (Salvador v2.0 - 09h30, 12h30, 16h48)",
                "unimodal": "Unimodal (Gaussiana Simples v1.0)",
                "fourier": "Fourier (Decomposição Harmônica K=3)",
            }.get(x, x),
            help="Trimodal: Reflete o pico de almoço e o vale de calor cobrado na sabatina de Salvador.",
        )

        st.divider()
        st.subheader("3. Granularidade & Eventos (Doc 02)")
        step_minutes = st.select_slider(
            "Passo de Tempo (Δt)",
            options=[15.0, 30.0, 60.0],
            value=30.0,
            key="sidebar_step_minutes",
            format_func=lambda x: f"{int(x)} minutos" if isinstance(x, (int, float)) else str(x),
            help="Intervalo de avanço do relógio da cidade a cada ciclo.",
        )

        enable_events = st.checkbox(
            "Ativar Eventos Culturais (Doc 02)",
            value=False,
            key="sidebar_enable_events",
            help="Injeta pulsos pontuais de eventos culturais no Pelourinho (ex: Terça da Benção, ensaios).",
        )
        enable_stochastic_events = st.checkbox(
            "Eventos Espontâneos — Modo 3 (Monte Carlo)",
            value=False,
            key="sidebar_enable_mode3",
            help="Ativa manifestações culturais espontâneas vespertinas (com seed determinística no rollout).",
        )
        apply_carnaval_preset = st.checkbox(
            "Aplicar Preset Carnaval (Doc 02)",
            value=False,
            key="sidebar_carnaval_preset",
            help="Aplica contrato de Carnaval: γ=2.50, teto de portais PMBA=120 pess/ciclo e amortecimento Fruin D=1.20.",
        )

    return {
        "n_max": int(n_max),
        "n_min": int(n_min),
        "gamma": float(gamma),
        "day_of_week": int(day_of_week),
        "season": season,
        "weather": weather,
        "regime": regime,
        "step_minutes": float(step_minutes),
        "enable_events": bool(enable_events),
        "enable_stochastic_events": bool(enable_stochastic_events),
        "apply_carnaval_preset": bool(apply_carnaval_preset),
    }

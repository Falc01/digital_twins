"""
Router FastAPI para o Subsistema de Simulação Estocástica de Pedestres (Docs 01 a 05).

Expõe endpoints para:
- Macro-fluxo circadiano basal e portões de entrada (Doc 01);
- Circulação de rede via Cadeias de Markov e atração de POIs (Doc 03).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, HTTPException, Query, Depends

from src.simulation.macro_flow import (
    MacroFlowSimulator,
    calculate_gamma_seasonality,
    calculate_macro_flow,
    get_day_preset,
)
from src.simulation.markov_circulation import (
    MarkovCirculationSimulator,
    propagate_markov_flow,
)
from src.simulation.events_injection import (
    EventsInjectionSimulator,
    calculate_events_injection,
)
from src.simulation.sensor_saturation import (
    SensorSaturationSimulator,
    simulate_sensor_telemetry,
    _DEFAULT_SATURATION_SIMULATOR,
)
from src.simulation.schemas import (
    MacroFlowConfig,
    MacroFlowCurvePoint,
    MacroFlowCurveResponse,
    MacroFlowRequest,
    MacroFlowResponse,
    MarkovCirculationConfig,
    MarkovCirculationRequest,
    MarkovCirculationResponse,
    EventsInjectionConfig,
    EventsInjectionRequest,
    EventsInjectionResponse,
    EventRule,
    SensorSaturationConfig,
    SensorSaturationRequest,
    SensorTelemetryResponse,
)

from src.api.dependencies import TableManagerDep
from src.api.routers.sensors import get_sensors_list

router = APIRouter(prefix="/simulation", tags=["simulation"])

# Instâncias padrão calibradas para o Centro Histórico do Pelourinho
_DEFAULT_SIMULATOR = MacroFlowSimulator()
_DEFAULT_MARKOV_SIMULATOR = MarkovCirculationSimulator()


# ==============================================================================
# Endpoints do Subsistema de Macro-Fluxo (Doc 01)
# ==============================================================================

@router.get("/macro-flow/config", response_model=MacroFlowConfig)
@router.get("/macroflow/default-config", response_model=MacroFlowConfig)
def get_macro_flow_config() -> MacroFlowConfig:
    """
    Retorna os parâmetros e portões padrão ativos para a simulação de macro-fluxo (Doc 01).
    """
    return _DEFAULT_SIMULATOR.config


def _require_finite(val: Optional[float], name: str) -> None:
    if val is not None and not math.isfinite(val):
        raise HTTPException(
            status_code=422,
            detail=f"Parâmetro '{name}' deve ser um número finito.",
        )


def _parse_day_of_week(raw: Optional[str]) -> Optional[Union[int, str]]:
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        idx = int(stripped)
    except ValueError:
        return stripped
    if idx < 0 or idx > 6:
        raise HTTPException(
            status_code=422,
            detail="Parâmetro 'day_of_week' numérico deve estar entre 0 e 6.",
        )
    return idx


def _resolve_macro_config(payload: MacroFlowRequest) -> Optional[MacroFlowConfig]:
    base_cfg = payload.config or payload.config_override
    overrides: Dict[str, Any] = {}
    if payload.peaks is not None:
        overrides["peaks"] = payload.peaks
    if payload.fourier_harmonics is not None:
        overrides["fourier_harmonics"] = payload.fourier_harmonics
    if payload.fourier_beta0 is not None:
        overrides["fourier_beta0"] = payload.fourier_beta0
    if not overrides:
        return base_cfg
    target_cfg = base_cfg if base_cfg is not None else MacroFlowConfig()
    return target_cfg.model_copy(update=overrides)


@router.post("/macro-flow/calculate", response_model=MacroFlowResponse)
def calculate_macro_flow_endpoint(
    payload: MacroFlowRequest,
    mgr: TableManagerDep = None
) -> MacroFlowResponse:
    """
    Calcula o volume diário de pedestres no Pelourinho N_bairro(t) e a distribuição
    de pessoas nos portões de entrada N_rotina(t) para o instante especificado.
    """
    sensor_ids: List[str] = []
    if mgr is not None:
        try:
            sensors = get_sensors_list(mgr)
            sensor_ids = [s["id"] for s in sensors if "id" in s]
        except Exception:
            sensor_ids = []

    try:
        resolved_cfg = _resolve_macro_config(payload)
        effective_dow = (
            payload.day_of_week
            if payload.day_of_week is not None
            else (resolved_cfg.day_of_week if resolved_cfg is not None else None)
        )
        effective_regime = payload.regime
        if effective_regime is None and effective_dow is not None:
            if resolved_cfg is None or "regime" not in resolved_cfg.model_fields_set:
                effective_regime = "trimodal"
        response = calculate_macro_flow(
            current_time_hours=payload.current_time_hours if payload.current_time_hours is not None else 16.5,
            gamma_seasonality=payload.gamma_seasonality,
            config=resolved_cfg,
            sensor_ids=sensor_ids if sensor_ids else None,
            step_minutes=payload.step_minutes,
            use_incremental=payload.use_incremental or False,
            regime=effective_regime,
            day_of_week=payload.day_of_week,
            season=payload.season,
            weather=payload.weather,
            manual_gamma=payload.manual_gamma,
        )
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro no cálculo de macro-fluxo: {str(e)}")


@router.post("/macroflow", response_model=MacroFlowResponse)
def evaluate_macro_flow(payload: MacroFlowRequest) -> MacroFlowResponse:
    """Calcula o volume global e aloca pedestres aos portões de entrada (Doc 01).
    
    Se current_time_hours for omitido, utiliza o horário operacional atual do servidor.
    """
    try:
        active_cfg = _resolve_macro_config(payload)
        sim = MacroFlowSimulator(config=active_cfg) if active_cfg else _DEFAULT_SIMULATOR
        effective_dow = (
            payload.day_of_week
            if payload.day_of_week is not None
            else (active_cfg.day_of_week if active_cfg is not None else None)
        )
        effective_regime = payload.regime
        if effective_regime is None and effective_dow is not None:
            if active_cfg is None or "regime" not in active_cfg.model_fields_set:
                effective_regime = "trimodal"

        result = sim.evaluate(
            t_hours=payload.current_time_hours,
            gamma=payload.gamma_seasonality,
            step_minutes=payload.step_minutes,
            regime=effective_regime,
            day_of_week=payload.day_of_week,
            season=payload.season,
            weather=payload.weather,
            manual_gamma=payload.manual_gamma,
        )
        resp = result.to_response()
        if payload.use_incremental:
            resp.N_rotina = list(resp.delta_N_rotina)
            resp.vector_N_rotina = list(resp.delta_N_rotina)
        return resp
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/macroflow", response_model=MacroFlowResponse)
def get_macro_flow_instant(
    time_hours: Optional[float] = Query(
        None,
        description="Instante contínuo t em horas (ex: 16.5). Se omitido, usa hora atual.",
    ),
    gamma: float = Query(
        1.0,
        ge=0.1,
        le=10.0,
        description="Fator sazonal gamma (1.0 dias comuns, 1.5 verão, 3.5 carnaval)",
    ),
    step_minutes: float = Query(
        5.0,
        ge=0.1,
        le=120.0,
        description="Intervalo de ciclo temporal Δt em minutos para cálculo diferencial",
    ),
    regime: Optional[str] = Query(
        None,
        description="Regime circadiano: 'unimodal', 'trimodal' ou 'fourier' (Doc 01 v2.0)",
    ),
    day_of_week: Optional[str] = Query(
        None,
        description="Preset por dia da semana (0..6 ou WEEKDAY, SATURDAY, SUNDAY)",
    ),
    season: Optional[str] = Query(
        None,
        description="Estação do ano (SUMMER, SPRING, AUTUMN, WINTER)",
    ),
    weather: Optional[str] = Query(
        None,
        description="Fator climático (SUNNY, LIGHT_RAIN, HEAVY_RAIN)",
    ),
    manual_gamma: Optional[float] = Query(
        None,
        ge=0.0,
        le=100.0,
        description="Override manual de gamma",
    ),
) -> MacroFlowResponse:
    """Consulta rápida via GET do estado do macro-fluxo instantâneo."""
    _require_finite(time_hours, "time_hours")
    _require_finite(gamma, "gamma")
    _require_finite(step_minutes, "step_minutes")
    _require_finite(manual_gamma, "manual_gamma")
    parsed_dow = _parse_day_of_week(day_of_week)
    effective_regime = regime if regime is not None else ("trimodal" if parsed_dow is not None else None)
    try:
        result = _DEFAULT_SIMULATOR.evaluate(
            t_hours=time_hours,
            gamma=gamma,
            step_minutes=step_minutes,
            regime=effective_regime,
            day_of_week=parsed_dow,
            season=season,
            weather=weather,
            manual_gamma=manual_gamma,
        )
        return result.to_response()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/macroflow/curve", response_model=MacroFlowCurveResponse)
def get_macro_flow_24h_curve(
    step_minutes: float = Query(
        15.0,
        ge=1.0,
        le=60.0,
        description="Intervalo amostral da curva em minutos (padrão: 15 min)",
    ),
    gamma: float = Query(
        1.0,
        ge=0.1,
        le=10.0,
        description="Fator sazonal multiplicador",
    ),
    regime: Optional[str] = Query(
        None,
        description="Regime circadiano: 'unimodal', 'trimodal' ou 'fourier' (Doc 01 v2.0)",
    ),
    day_of_week: Optional[str] = Query(
        None,
        description="Preset por dia da semana (0..6 ou WEEKDAY, SATURDAY, SUNDAY)",
    ),
    season: Optional[str] = Query(
        None,
        description="Estação do ano (SUMMER, SPRING, AUTUMN, WINTER)",
    ),
    weather: Optional[str] = Query(
        None,
        description="Fator climático (SUNNY, LIGHT_RAIN, HEAVY_RAIN)",
    ),
    manual_gamma: Optional[float] = Query(
        None,
        ge=0.0,
        le=100.0,
        description="Override manual de gamma",
    ),
) -> MacroFlowCurveResponse:
    """Retorna a série temporal completa de 24 horas para renderização em gráficos."""
    _require_finite(step_minutes, "step_minutes")
    _require_finite(gamma, "gamma")
    _require_finite(manual_gamma, "manual_gamma")
    parsed_dow = _parse_day_of_week(day_of_week)
    effective_regime = regime if regime is not None else ("trimodal" if parsed_dow is not None else None)

    step_hours = step_minutes / 60.0
    try:
        curve_data = _DEFAULT_SIMULATOR.generate_24h_curve(
            step_hours=step_hours,
            gamma=gamma,
            regime=effective_regime,
            day_of_week=parsed_dow,
            season=season,
            weather=weather,
            manual_gamma=manual_gamma,
        )
        points = [MacroFlowCurvePoint(**p) for p in curve_data]

        cfg = _DEFAULT_SIMULATOR.config
        eff_N_max = cfg.N_max_bairro
        eff_N_min = cfg.N_min_bairro
        regime_lower = (effective_regime or cfg.regime or "").lower().strip()
        if regime_lower not in ("unimodal", "gaussian"):
            if parsed_dow is not None:
                preset = get_day_preset(parsed_dow)
                eff_N_max = preset.get("N_max", eff_N_max)
                eff_N_min = preset.get("N_min", eff_N_min)
            elif regime_lower in ("weekday", "saturday", "sunday", "util", "sabado", "domingo", "semana"):
                preset = get_day_preset(regime_lower)
                eff_N_max = preset.get("N_max", eff_N_max)
                eff_N_min = preset.get("N_min", eff_N_min)

        if season is not None or weather is not None:
            base_g = manual_gamma if manual_gamma is not None else gamma
            eff_gamma = calculate_gamma_seasonality(season=season, weather=weather, manual_gamma=base_g)
        elif manual_gamma is not None:
            eff_gamma = float(manual_gamma)
        else:
            eff_gamma = gamma

        return MacroFlowCurveResponse(
            step_hours=step_hours,
            gamma_seasonality=eff_gamma,
            N_max_bairro=eff_N_max,
            N_min_bairro=eff_N_min,
            t_peak=cfg.t_peak,
            sigma=cfg.sigma,
            curve=points,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ==============================================================================
# Endpoints do Subsistema de Circulação de Markov & POIs (Doc 03)
# ==============================================================================

@router.get("/markov/config", response_model=MarkovCirculationConfig)
def get_markov_config() -> MarkovCirculationConfig:
    """
    Retorna a calibração espacial ativa da rede de Markov e coordenadas dos nós (Doc 03).
    """
    return _DEFAULT_MARKOV_SIMULATOR.config


@router.get("/markov/matrix")
def get_markov_transition_matrix(
    time_hours: Optional[float] = Query(
        None,
        description="Hor?rio cont?nuo em horas (ex: 16.5). Se omitido, usa hora atual.",
    ),
    day_of_week: Optional[int] = Query(
        None,
        ge=0,
        le=6,
        description="Dia da semana (0=Segunda, 5=S?bado, 6=Domingo) para modula??o de POIs.",
    ),
) -> Dict[str, Any]:
    """
    Retorna a matriz de transição estocástica P(t) e os pesos atratores alpha(t) para o horário (Doc 03).
    """
    _require_finite(time_hours, "time_hours")
    dow = day_of_week if day_of_week is not None else 0
    p_mat, alphas = _DEFAULT_MARKOV_SIMULATOR.evaluate_transition_matrix(t_hours=time_hours, day_of_week=dow)
    return {
        "time_hours": time_hours,
        "sensor_ids": _DEFAULT_MARKOV_SIMULATOR.sensor_ids,
        "node_names": _DEFAULT_MARKOV_SIMULATOR.node_names,
        "attraction_alphas": [round(float(a), 3) for a in alphas.tolist()],
        "transition_matrix": [[round(float(p), 4) for p in row] for row in p_mat.tolist()],
        "distance_matrix_meters": [
            [round(float(d), 1) for d in row] for row in _DEFAULT_MARKOV_SIMULATOR.distance_matrix.tolist()
        ],
    }


@router.post("/markov/propagate", response_model=MarkovCirculationResponse)
def propagate_markov_network(
    payload: MarkovCirculationRequest,
) -> MarkovCirculationResponse:
    """
    Executa a propagação estocástica de pedestres na rede de Markov (Doc 03).
    
    Se current_state_N for omitido, consome o vetor N_rotina do Doc 01 como ponto de partida.
    Retorna N_propagado(t+1) = P(t)^T * N(t).
    """
    try:
        sim = _DEFAULT_MARKOV_SIMULATOR
        if payload.config:
            sim = MarkovCirculationSimulator(config=payload.config)

        response = sim.propagate(
            current_state_N=payload.current_state_N,
            t_hours=payload.current_time_hours,
            gamma=payload.gamma_seasonality,
            alpha_override=payload.alpha_override,
            step_minutes=payload.step_minutes,
            enable_egress=payload.enable_egress,
            use_inertia=payload.use_inertia,
            include_raw_flow=payload.include_raw_flow,
            delta_N_rotina=payload.delta_N_rotina,
            vector_E_eventos=payload.vector_E_eventos,
            day_of_week=payload.day_of_week,
        )
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na circulação de Markov: {str(e)}")


# ==============================================================================
# Endpoints do Subsistema de Injeção de Eventos & Padrões Culturais (Doc 02)
# ==============================================================================

_DEFAULT_EVENTS_SIMULATOR = EventsInjectionSimulator()


@router.get("/events/config", response_model=EventsInjectionConfig)
def get_events_config() -> EventsInjectionConfig:
    """
    Retorna os parâmetros de calibração do Subsistema de Eventos (Doc 02).
    """
    return _DEFAULT_EVENTS_SIMULATOR.config


@router.post("/events", response_model=EventsInjectionResponse)
@router.post("/events/calculate", response_model=EventsInjectionResponse)
def calculate_events_injection_endpoint(
    payload: EventsInjectionRequest,
) -> EventsInjectionResponse:
    """
    Calcula o acréscimo pontual de público E(t) em R^J injetado por eventos culturais,
    shows e manifestações espontâneas no Pelourinho (Doc 02).
    
    Conforme a nota de engenharia (Doc 02, Seção 3.2.B), este endpoint permite
    à interface gráfica enviar/atualizar eventos dinâmicos via POST /api/v1/simulation/events.
    """
    try:
        cfg = EventsInjectionConfig(
            enable_mode1=payload.enable_mode1,
            enable_mode2=payload.enable_mode2,
            enable_mode3=payload.enable_mode3,
        )
        sim = EventsInjectionSimulator(config=cfg)
        response = sim.evaluate(
            current_time_hours=payload.current_time_hours,
            day_of_week=payload.day_of_week,
            node_capacities=payload.node_capacities,
            events_registry=payload.events_registry,
        )
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro na injeção de eventos: {str(e)}")


# ==============================================================================
# Endpoints do Subsistema de Saturação, Ruído Instrumental e Telemetria (Doc 04)
# ==============================================================================

@router.get("/saturation/config", response_model=SensorSaturationConfig)
def get_sensor_saturation_config() -> SensorSaturationConfig:
    """
    Retorna os parâmetros de calibração ativa de Richards, ruído instrumental e nós (Doc 04).
    """
    return _DEFAULT_SATURATION_SIMULATOR.config


@router.post("/saturation/evaluate", response_model=SensorTelemetryResponse)
@router.post("/saturation/calculate", response_model=SensorTelemetryResponse)
def evaluate_sensor_saturation_endpoint(
    payload: SensorSaturationRequest,
    mgr: TableManagerDep = None,
) -> SensorTelemetryResponse:
    """
    Executa a transformação analítica completa do Doc 04:
    1. Integra fluxos brutos N_bruto(t+1) = N_propagado + Delta N_rotina + E;
    2. Aplica barreira logística de Richards (capacidade física);
    3. Injeta ruído instrumental IoT (Uniforme, Gaussiano ou Ornstein-Uhlenbeck);
    4. Discretiza e aplica trava estrita clip(., 0, N_max);
    5. Formata o payload de telemetria e opcionalmente persiste no Datalake GeoPackage.
    """
    try:
        response = simulate_sensor_telemetry(
            request=payload,
            config=payload.config,
            table_manager=mgr,
        )
        return response
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro no processamento de sensoriamento: {str(e)}")


@router.get("/telemetry/latest", response_model=SensorTelemetryResponse)
def get_latest_telemetry_endpoint(
    mgr: TableManagerDep = None,
) -> SensorTelemetryResponse:
    """
    Retorna o payload consolidado de telemetria IoT emitido para o Leaflet e GeoPackage (Doc 04 / Doc 00).
    """
    try:
        return _DEFAULT_SATURATION_SIMULATOR.get_latest_telemetry()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao obter telemetria instantânea: {str(e)}")



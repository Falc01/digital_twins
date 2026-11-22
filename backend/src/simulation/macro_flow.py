"""
Motor Matemático do Macro-Fluxo Circadiano & Distribuição por Portões (Doc 01).

Implementação de alta performance (NumPy float64, O(1)) da curva do Sino Gaussiano 
e alocação proporcional de pedestres nos portões de entrada do Pelourinho.

Classificação: Subsistema de Macro-Fluxo (Doc 01)
Complexidade Temporal: O(1)
"""

from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
import numpy as np
import yaml

from src.simulation.schemas import (
    MacroFlowConfig,
    MacroFlowResponse,
    SensorAllocation,
    SensorGateWeight,
    UrbanGateNode,
)

logger = logging.getLogger("simulation.macro_flow")

DEFAULT_CONFIG_YAML_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "shared", "config_simulacao.yaml")
)


@dataclass(frozen=True)
class CircadianPeak:
    """Parâmetros de um pico circadiano em uma mistura multimodal (Doc 01 v2.0 e Doc 01-A)."""
    tau: float
    sigma: float
    weight: float = 1.0
    amplitude: Optional[float] = None


DEFAULT_TRIMODAL_PEAKS = (
    # (tau, sigma, weight_fraction) calibrados para Salvador:
    (9.5, 1.8, 0.35),   # Pico 1: Abertura comercial e missas matinais (09h30)
    (12.5, 1.2, 0.55),  # Pico 2: Almoço e gastronomia histórica (12h30)
    (16.8, 2.2, 0.90),  # Pico 3: Ápice turístico e cultural / pôr do sol (16h48)
)


# -----------------------------------------------------------------------------
# Doc 01-A: Presets Nativos por Dia da Semana (WEEKDAY, SATURDAY, SUNDAY)
# -----------------------------------------------------------------------------
DAY_OF_WEEK_PROFILES: Dict[str, Dict[str, Any]] = {
    "WEEKDAY": {
        "name": "Dias Úteis (Segunda a Sexta)",
        "N_min": 15,
        "N_max": 300,
        "peaks": [
            CircadianPeak(tau=12.5, sigma=1.2, weight=0.65),  # Almoço / Serviços
            CircadianPeak(tau=17.2, sigma=1.8, weight=0.90),  # Saída do Trabalho / Comércio
        ],
    },
    "SATURDAY": {
        "name": "Sábado",
        "N_min": 25,
        "N_max": 420,
        "peaks": [
            CircadianPeak(tau=10.5, sigma=1.5, weight=0.50),  # Feira e Comércio matinal
            CircadianPeak(tau=16.0, sigma=1.8, weight=0.75),  # Passeio Turístico da Tarde
            CircadianPeak(tau=21.5, sigma=2.2, weight=0.95),  # Noite Cultural / Bares
        ],
    },
    "SUNDAY": {
        "name": "Domingo",
        "N_min": 10,
        "N_max": 320,
        "peaks": [
            CircadianPeak(tau=10.0, sigma=1.2, weight=0.70),  # Missa do Rosário / São Francisco
            CircadianPeak(tau=16.0, sigma=1.5, weight=0.85),  # Pôr do Sol na Sé e Mirantes
        ],
    },
}


def get_day_preset(day_of_week: Union[int, str]) -> Dict[str, Any]:
    """
    Retorna o perfil calibrado para o dia da semana (Doc 01-A).
    
    Args:
        day_of_week: Inteiro (0=Segunda, ..., 4=Sexta, 5=Sábado, 6=Domingo) ou
                     string ('WEEKDAY', 'SATURDAY', 'SUNDAY', 'UTIL', 'SABADO', 'DOMINGO').
                     
    Returns:
        Dict contendo 'name', 'N_min', 'N_max' e 'peaks'.
    """
    if isinstance(day_of_week, int):
        if 0 <= day_of_week <= 4:
            return DAY_OF_WEEK_PROFILES["WEEKDAY"]
        elif day_of_week == 5:
            return DAY_OF_WEEK_PROFILES["SATURDAY"]
        elif day_of_week == 6:
            return DAY_OF_WEEK_PROFILES["SUNDAY"]
    elif isinstance(day_of_week, str):
        key = day_of_week.upper().strip()
        if key in ("WEEKDAY", "UTIL", "DIAS_UTEIS", "SEMANA"):
            return DAY_OF_WEEK_PROFILES["WEEKDAY"]
        if key in ("SATURDAY", "SABADO", "SÁBADO"):
            return DAY_OF_WEEK_PROFILES["SATURDAY"]
        if key in ("SUNDAY", "DOMINGO"):
            return DAY_OF_WEEK_PROFILES["SUNDAY"]
        days_map = {
            "MONDAY": "WEEKDAY", "SEGUNDA": "WEEKDAY",
            "TUESDAY": "WEEKDAY", "TERCA": "WEEKDAY", "TERÇA": "WEEKDAY",
            "WEDNESDAY": "WEEKDAY", "QUARTA": "WEEKDAY",
            "THURSDAY": "WEEKDAY", "QUINTA": "WEEKDAY",
            "FRIDAY": "WEEKDAY", "SEXTA": "WEEKDAY",
        }
        if key in days_map:
            return DAY_OF_WEEK_PROFILES[days_map[key]]
    return DAY_OF_WEEK_PROFILES["WEEKDAY"]


# -----------------------------------------------------------------------------
# Doc 01-B: Sazonalidade das 4 Estações e Fatores Climáticos
# -----------------------------------------------------------------------------
SEASON_FACTORS: Dict[str, float] = {
    "SUMMER": 1.50,
    "VERAO": 1.50,
    "SPRING": 1.10,
    "PRIMAVERA": 1.10,
    "AUTUMN": 0.90,
    "OUTONO": 0.90,
    "WINTER": 0.75,
    "INVERNO": 0.75,
}

WEATHER_FACTORS: Dict[str, float] = {
    "SUNNY": 1.00,
    "SOL": 1.00,
    "LIGHT_RAIN": 0.80,
    "CHUVA_FRACA": 0.80,
    "GAROA": 0.80,
    "HEAVY_RAIN": 0.40,
    "TEMPESTADE": 0.40,
    "CHUVA_FORTE": 0.40,
}

_FACTORS_CACHE: Dict[str, Tuple[Dict[str, float], Dict[str, float]]] = {}


def load_season_weather_factors(
    config_path: Optional[str] = None,
    use_cache: bool = True,
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """
    Carrega dinamicamente os fatores de sazonalidade e clima a partir de config_simulacao.yaml (Doc 01-B).
    
    Caso o arquivo YAML não exista ou ocorra erro de leitura/chaves ausentes, recorre aos
    dicionários padrão SEASON_FACTORS e WEATHER_FACTORS preservando retrocompatibilidade total
    e aliases em português (VERAO, PRIMAVERA, OUTONO, INVERNO, CHUVA_FRACA, etc.).
    
    Args:
        config_path: Caminho alternativo para o arquivo YAML de configuração.
        use_cache: Se True, reutiliza leituras em cache quando o path for o padrão.
        
    Returns:
        Tuple[Dict[str, float], Dict[str, float]]: (season_factors, weather_factors) com chaves normalizadas.
    """
    target_path = config_path if config_path is not None else DEFAULT_CONFIG_YAML_PATH

    if use_cache and config_path is None and "default" in _FACTORS_CACHE:
        return _FACTORS_CACHE["default"]

    season_dict = dict(SEASON_FACTORS)
    weather_dict = dict(WEATHER_FACTORS)

    if os.path.exists(target_path):
        try:
            with open(target_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if isinstance(data, dict):
                sim_data = data.get("simulation", {})
                mf_data = sim_data.get("macro_flow", {}) if isinstance(sim_data, dict) else {}

                # 1. Sazonalidade
                raw_seasons = mf_data.get("seasonality", {}) if isinstance(mf_data, dict) else {}
                if isinstance(raw_seasons, dict):
                    season_alias_map = {
                        "SUMMER": ["SUMMER", "VERAO"],
                        "VERAO": ["SUMMER", "VERAO"],
                        "SPRING": ["SPRING", "PRIMAVERA"],
                        "PRIMAVERA": ["SPRING", "PRIMAVERA"],
                        "AUTUMN": ["AUTUMN", "OUTONO"],
                        "OUTONO": ["AUTUMN", "OUTONO"],
                        "WINTER": ["WINTER", "INVERNO"],
                        "INVERNO": ["WINTER", "INVERNO"],
                    }
                    for k, val in raw_seasons.items():
                        try:
                            f_val = float(val)
                            if not math.isfinite(f_val) or f_val < 0.0:
                                continue
                            k_upper = str(k).upper().strip()
                            season_dict[k_upper] = f_val
                            if k_upper in season_alias_map:
                                for alias in season_alias_map[k_upper]:
                                    season_dict[alias] = f_val
                        except (ValueError, TypeError):
                            continue

                # 2. Clima
                raw_weather = mf_data.get("weather", {}) if isinstance(mf_data, dict) else {}
                if isinstance(raw_weather, dict):
                    weather_alias_map = {
                        "SUNNY": ["SUNNY", "SOL"],
                        "SOL": ["SUNNY", "SOL"],
                        "LIGHT_RAIN": ["LIGHT_RAIN", "CHUVA_FRACA", "GAROA"],
                        "CHUVA_FRACA": ["LIGHT_RAIN", "CHUVA_FRACA", "GAROA"],
                        "GAROA": ["LIGHT_RAIN", "CHUVA_FRACA", "GAROA"],
                        "HEAVY_RAIN": ["HEAVY_RAIN", "TEMPESTADE", "CHUVA_FORTE"],
                        "TEMPESTADE": ["HEAVY_RAIN", "TEMPESTADE", "CHUVA_FORTE"],
                        "CHUVA_FORTE": ["HEAVY_RAIN", "TEMPESTADE", "CHUVA_FORTE"],
                    }
                    for k, val in raw_weather.items():
                        try:
                            f_val = float(val)
                            if not math.isfinite(f_val) or f_val < 0.0:
                                continue
                            k_upper = str(k).upper().strip()
                            weather_dict[k_upper] = f_val
                            if k_upper in weather_alias_map:
                                for alias in weather_alias_map[k_upper]:
                                    weather_dict[alias] = f_val
                        except (ValueError, TypeError):
                            continue
        except Exception as e:
            logger.warning(f"Erro ao carregar fatores sazonais/climáticos de {target_path}: {e}")

    result = (season_dict, weather_dict)
    if config_path is None:
        _FACTORS_CACHE["default"] = result
    return result


def calculate_gamma_seasonality(
    season: Optional[str] = None,
    weather: Optional[str] = None,
    manual_gamma: float = 1.0,
    config_path: Optional[str] = None,
) -> float:
    """
    Calcula o multiplicador gamma efetivo integrando sazonalidade, clima e override manual (Doc 01-B).
    
    Formula: gamma_efetivo = gamma_manual * gamma_estacao * omega_clima
    
    Args:
        season: Estação do ano ('SUMMER', 'SPRING', 'AUTUMN', 'WINTER', ou PT-BR).
        weather: Intempérie climática ('SUNNY', 'LIGHT_RAIN', 'HEAVY_RAIN', ou PT-BR).
        manual_gamma: Ajuste fino do gestor (padrão: 1.0).
        config_path: Caminho opcional para arquivo YAML de calibração.
        
    Returns:
        float: Multiplicador global gamma_efetivo >= 0.0.
    """
    s_factors, w_factors = load_season_weather_factors(config_path=config_path, use_cache=(config_path is None))

    gamma_season = 1.0
    if season:
        s_key = season.upper().strip()
        gamma_season = s_factors.get(s_key, 1.0)

    omega_weather = 1.0
    if weather:
        w_key = weather.upper().strip()
        omega_weather = w_factors.get(w_key, 1.0)

    try:
        m_gamma = float(manual_gamma)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"manual_gamma inválido: {manual_gamma!r}") from exc
    if not math.isfinite(m_gamma):
        raise ValueError("manual_gamma deve ser um número finito.")

    effective_gamma = m_gamma * float(gamma_season) * float(omega_weather)
    if not math.isfinite(effective_gamma):
        raise ValueError("gamma efetivo deve ser um número finito.")
    return max(0.0, float(effective_gamma))


def calculate_circadian_hour(current_time_hours: float) -> float:
    """
    Calcula a hora equivalente no relógio circadiano contínuo [0, 24).
    
    Formula: h(t) = t mod 24 (RF05)
    
    Args:
        current_time_hours (float): Timestamp contínuo acumulado em horas (t >= 0).
        
    Returns:
        float: Hora do dia h(t) em [0, 24).
    """
    if not math.isfinite(current_time_hours):
        raise ValueError("current_time_hours deve ser um número finito.")
    return float(current_time_hours % 24.0)


def _circular_hour_diff(h: float, tau: float) -> float:
    """Distância angular mínima no relógio circular de 24h em [-12.0, 12.0)."""
    return ((h - tau + 12.0) % 24.0) - 12.0


def circadian_hour(t_hours: float) -> float:
    """Alias para calculate_circadian_hour (RF05)."""
    return calculate_circadian_hour(t_hours)


def current_system_hour() -> float:
    """
    Obtém o horário atual do sistema operacional em horas fracionárias (Canal C).
    
    Exemplo: 16h30 -> 16.5
    """
    now = datetime.now()
    return now.hour + (now.minute / 60.0) + (now.second / 3600.0) + (now.microsecond / 3.6e9)


class BairroPopulation(tuple):
    """
    Estrutura matemática que unifica a lotação global N_bairro(t) e a taxa diferencial ΔN (Item 1 e 2).
    
    Herda de tuple de 2 elementos (N_bairro, circadian_hour) para preservar 100% de
    retrocompatibilidade com chamadas do tipo:
        N_bairro, h_t = calculate_bairro_population(...)
        
    Ao mesmo tempo, expõe propriedades ricas para acoplamento dinâmico (Doc 00 e Doc 03):
        pop.delta_N, pop.rate_per_minute, pop.step_minutes, pop.slope.
    """
    def __new__(
        cls,
        N_bairro: float,
        circadian_hour: float,
        delta_N: float = 0.0,
        rate_per_minute: float = 0.0,
        step_minutes: float = 5.0,
        slope: float = 0.0,
    ):
        instance = super().__new__(cls, (float(N_bairro), float(circadian_hour)))
        instance._delta_N = float(delta_N)
        instance._rate_per_minute = float(rate_per_minute)
        instance._step_minutes = float(step_minutes)
        instance._slope = float(slope)
        return instance

    @property
    def N_bairro(self) -> float:
        """Volume total absoluto instantâneo no bairro N_bairro(t)."""
        return self[0]

    @property
    def circadian_hour(self) -> float:
        """Hora circadiana h(t) em [0, 24)."""
        return self[1]

    @property
    def delta_N(self) -> float:
        """Taxa diferencial de novos ingressos ΔN no intervalo [t, t + Δt]."""
        return self._delta_N

    @property
    def rate_per_minute(self) -> float:
        """Fluxo incremental médio de passagem por minuto (indivíduos/min)."""
        return self._rate_per_minute

    @property
    def step_minutes(self) -> float:
        """Duração do passo de tempo Δt em minutos."""
        return self._step_minutes

    @property
    def slope(self) -> float:
        """Derivada analítica instantânea dN/dt da curva gaussiana (indivíduos/hora)."""
        return self._slope


def calculate_multimodal_bairro_population(
    current_time_hours: float,
    N_max: int = 300,
    N_min: int = 15,
    gamma_seasonality: float = 1.0,
    step_minutes: float = 5.0,
    peaks: Optional[Sequence[Union[dict, Tuple[float, float, float], CircadianPeak]]] = None,
    regime: str = "trimodal",
    fourier_harmonics: Optional[Sequence[Tuple[float, float]]] = None,
    fourier_beta0: Optional[float] = None,
    day_of_week: Optional[Union[int, str]] = None,
    season: Optional[str] = None,
    weather: Optional[str] = None,
    manual_gamma: Optional[float] = None,
    config_path: Optional[str] = None,
) -> BairroPopulation:
    """
    Calcula o volume global de pedestres no Pelourinho N_bairro(t) e a taxa diferencial
    de novos ingressos ΔN sob regimes multimodais e presets de dias da semana (Doc 01 v2.0 e Doc 01-A/B).

    Regimes e Presets suportados:
      - 'weekday' / 'util': Preset calibrado para dias úteis (2 picos).
      - 'saturday' / 'sabado': Preset calibrado para sábado (3 picos, turismo/noite).
      - 'sunday' / 'domingo': Preset calibrado para domingo (2 picos, sacro/mirantes).
      - 'trimodal' (Regime A): Mistura Trimodal Urbana padrão de Salvador.
      - 'fourier' (Regime B): Decomposição harmônica espectral contínua com K=3 harmônicos.

    Args:
        current_time_hours (float): Tempo contínuo acumulado em horas (t >= 0).
        N_max (int): Capacidade de pico de circulação (padrão: 300).
        N_min (int): Piso basal residual da madrugada (padrão: 15).
        gamma_seasonality (float): Multiplicador sazonal basal (padrão: 1.0).
        step_minutes (float): Intervalo temporal Δt do ciclo em minutos (padrão: 5.0).
        peaks: Lista de picos arbitrária (M picos com tau, sigma, peso/amplitude).
        regime (str): 'trimodal', 'fourier', 'weekday', 'saturday', 'sunday', etc.
        fourier_harmonics: Lista de tuplas (a_k, b_k) para k in {1, 2, 3}.
        fourier_beta0: Termo médio independente beta_0 para Fourier.
        day_of_week: Dia da semana (0..6 ou WEEKDAY, SATURDAY, SUNDAY).
        season: Estação do ano (SUMMER, SPRING, AUTUMN, WINTER).
        weather: Fator climático pluviométrico (SUNNY, LIGHT_RAIN, HEAVY_RAIN).
        manual_gamma: Override manual de gamma pelo gestor.
        config_path: Caminho opcional do arquivo YAML de configuração.

    Returns:
        BairroPopulation: Tupla enriquecida com (N_bairro, h(t), delta_N, rate_per_minute, step_minutes, slope).
    """
    # Integração Doc 01-B: Sazonalidade e Clima
    if season is not None or weather is not None:
        base_g = manual_gamma if manual_gamma is not None else gamma_seasonality
        gamma_seasonality = calculate_gamma_seasonality(
            season=season, weather=weather, manual_gamma=base_g, config_path=config_path
        )
    elif manual_gamma is not None:
        gamma_seasonality = float(manual_gamma)

    regime_lower = (regime or "trimodal").lower().strip()

    # Integração Doc 01-A: Presets por Dia da Semana se peaks não foi fornecido explicitamente
    if peaks is None:
        if day_of_week is not None:
            preset = get_day_preset(day_of_week)
            peaks = preset["peaks"]
            if N_max == 300 and "N_max" in preset:
                N_max = preset["N_max"]
            if N_min == 15 and "N_min" in preset:
                N_min = preset["N_min"]
        elif regime_lower in ("weekday", "saturday", "sunday", "util", "sabado", "domingo", "semana"):
            preset = get_day_preset(regime_lower)
            peaks = preset["peaks"]
            if N_max == 300 and "N_max" in preset:
                N_max = preset["N_max"]
            if N_min == 15 and "N_min" in preset:
                N_min = preset["N_min"]

    if not math.isfinite(current_time_hours):
        raise ValueError("current_time_hours deve ser um número finito.")
    if not math.isfinite(gamma_seasonality):
        raise ValueError("gamma_seasonality deve ser um número finito.")
    if not math.isfinite(step_minutes) or step_minutes <= 0.0:
        raise ValueError("step_minutes deve ser finito e estritamente positivo (> 0).")

    h_t = calculate_circadian_hour(current_time_hours)
    dt_hours = step_minutes / 60.0
    h_next = calculate_circadian_hour(current_time_hours + dt_hours)
    span = float(max(0, N_max - N_min))

    if regime_lower == "fourier":
        # Regime B: Decomposição Harmônica de Fourier K=3
        if fourier_harmonics is None:
            harmonics = [
                (-0.30 * span, -0.25 * span),   # k=1 (onda de 24h)
                (-0.15 * span, 0.10 * span),    # k=2 (onda de 12h - almoço/tarde)
                (0.05 * span, -0.08 * span),    # k=3 (onda de 8h - modulação de transição)
            ]
        else:
            harmonics = list(fourier_harmonics)

        beta0 = (
            float(fourier_beta0)
            if fourier_beta0 is not None
            else float(N_min + 0.50 * span)
        )
        if not math.isfinite(beta0):
            raise ValueError("fourier_beta0 deve ser um número finito.")
        for a_k, b_k in harmonics:
            if not (math.isfinite(float(a_k)) and math.isfinite(float(b_k))):
                raise ValueError("Coeficientes de fourier_harmonics devem ser finitos.")

        def eval_fourier(h: float) -> Tuple[float, float]:
            val = beta0
            dval_dh = 0.0
            two_pi = 2.0 * math.pi
            for k_idx, (a_k, b_k) in enumerate(harmonics, start=1):
                angle = (two_pi * k_idx * h) / 24.0
                cos_val = math.cos(angle)
                sin_val = math.sin(angle)
                val += float(a_k) * cos_val + float(b_k) * sin_val
                omega = (two_pi * k_idx) / 24.0
                dval_dh += omega * (-float(a_k) * sin_val + float(b_k) * cos_val)
            return val, dval_dh

        raw_t, dN_dt_norm = eval_fourier(h_t)
        raw_next, _ = eval_fourier(h_next)
        if not (math.isfinite(raw_t) and math.isfinite(raw_next)):
            raise ValueError("Resultado de Fourier não finito.")

        scaled_t = gamma_seasonality * raw_t
        scaled_next = gamma_seasonality * raw_next
        if not (math.isfinite(scaled_t) and math.isfinite(scaled_next)):
            raise ValueError("N_bairro excedeu o limite finito float64.")

        N_bairro = float(max(0.0, scaled_t))
        N_bairro_next = float(max(0.0, scaled_next))
        slope = 0.0 if gamma_seasonality <= 0.0 else float(gamma_seasonality * dN_dt_norm)

    else:
        # Regime A: Mistura Trimodal Urbana (padrão histórico para Salvador)
        peak_list: List[Tuple[float, float, float]] = []
        if peaks is not None and len(peaks) > 0:
            for p in peaks:
                if isinstance(p, CircadianPeak):
                    tau = float(p.tau)
                    sig = float(p.sigma)
                    if not math.isfinite(tau):
                        raise ValueError("tau do pico deve ser um número finito.")
                    if not math.isfinite(sig) or sig <= 0.0:
                        raise ValueError("sigma do pico deve ser finito e estritamente positivo (> 0).")
                    amp = float(p.amplitude) if p.amplitude is not None else float(p.weight) * span
                    if not math.isfinite(amp) or amp < 0.0:
                        raise ValueError("amplitude/weight do pico deve ser finito e não-negativo (>= 0).")
                    peak_list.append((tau, sig, amp))
                elif isinstance(p, dict):
                    tau = float(p.get("tau", 16.5))
                    sig = float(p.get("sigma", 3.0))
                    if not math.isfinite(tau):
                        raise ValueError("tau do pico deve ser um número finito.")
                    if not math.isfinite(sig) or sig <= 0.0:
                        raise ValueError("sigma do pico deve ser finito e estritamente positivo (> 0).")
                    if p.get("amplitude") is not None:
                        amp = float(p["amplitude"])
                    else:
                        weight = float(p.get("weight", p.get("amplitude_fraction", 1.0)))
                        amp = weight * span
                    if not math.isfinite(amp) or amp < 0.0:
                        raise ValueError("amplitude/weight do pico deve ser finito e não-negativo (>= 0).")
                    peak_list.append((tau, sig, amp))
                elif isinstance(p, (tuple, list)):
                    tau = float(p[0])
                    sig = float(p[1])
                    if not math.isfinite(tau):
                        raise ValueError("tau do pico deve ser um número finito.")
                    if not math.isfinite(sig) or sig <= 0.0:
                        raise ValueError("sigma do pico deve ser finito e estritamente positivo (> 0).")
                    val = float(p[2])
                    if not math.isfinite(val) or val < 0.0:
                        raise ValueError("amplitude/weight do pico deve ser finito e não-negativo (>= 0).")
                    amp = val * span if val <= 1.0 else val
                    peak_list.append((tau, sig, amp))
        else:
            for tau, sig, w in DEFAULT_TRIMODAL_PEAKS:
                peak_list.append((float(tau), float(sig), float(w * span)))

        def eval_mixture(h: float) -> Tuple[float, float]:
            sum_terms = 0.0
            sum_slopes = 0.0
            for tau, sig, amp in peak_list:
                diff = _circular_hour_diff(h, tau)
                two_sig_sq = 2.0 * (sig ** 2)
                exp_arg = -(diff * diff) / two_sig_sq
                if exp_arg >= -50.0:
                    term = amp * math.exp(exp_arg)
                    sum_terms += term
                    sum_slopes += term * (-(diff) / (sig ** 2))
            return sum_terms, sum_slopes

        sum_t, dsum_dt = eval_mixture(h_t)
        sum_next, _ = eval_mixture(h_next)

        scaled_t = gamma_seasonality * (N_min + sum_t)
        scaled_next = gamma_seasonality * (N_min + sum_next)
        if not (math.isfinite(scaled_t) and math.isfinite(scaled_next)):
            raise ValueError("N_bairro excedeu o limite finito float64.")

        N_bairro = float(max(0.0, scaled_t))
        N_bairro_next = float(max(0.0, scaled_next))
        slope = 0.0 if gamma_seasonality <= 0.0 else float(gamma_seasonality * dsum_dt)

    delta_N = float(max(0.0, N_bairro_next - N_bairro))
    rate_per_minute = delta_N / step_minutes if step_minutes > 0.0 else 0.0

    return BairroPopulation(
        N_bairro=N_bairro,
        circadian_hour=h_t,
        delta_N=delta_N,
        rate_per_minute=rate_per_minute,
        step_minutes=step_minutes,
        slope=slope,
    )


def calculate_bairro_population(
    current_time_hours: float,
    N_max: int = 300,
    N_min: int = 15,
    t_peak: float = 16.5,
    sigma: float = 3.0,
    gamma_seasonality: float = 1.0,
    step_minutes: float = 5.0,
    regime: Optional[str] = None,
    peaks: Optional[Sequence[Union[dict, Tuple[float, float, float], CircadianPeak]]] = None,
    fourier_harmonics: Optional[Sequence[Tuple[float, float]]] = None,
    fourier_beta0: Optional[float] = None,
    day_of_week: Optional[Union[int, str]] = None,
    season: Optional[str] = None,
    weather: Optional[str] = None,
    manual_gamma: Optional[float] = None,
    config_path: Optional[str] = None,
) -> BairroPopulation:
    """
    Calcula o volume global diário de pedestres no Pelourinho N_bairro(t)
    aplicando a curva fechada do Sino Gaussiano (RF01, RF04) e a taxa diferencial
    de novos ingressos no ciclo Δt (Item 1 e 2).

    Mantém 100% de compatibilidade retroativa com chamadas unimodais (v1.0),
    enquanto suporta delegação transparente para regimes multimodais (v2.0 e Doc 01-A/B).
    """
    # Se estação ou clima foram fornecidos, avalia o multiplicador de sazonalidade
    if season is not None or weather is not None:
        base_g = manual_gamma if manual_gamma is not None else gamma_seasonality
        gamma_seasonality = calculate_gamma_seasonality(
            season=season, weather=weather, manual_gamma=base_g, config_path=config_path
        )
    elif manual_gamma is not None:
        gamma_seasonality = float(manual_gamma)

    regime_norm = (regime or "").lower().strip()
    is_multimodal = (
        regime_norm in ("trimodal", "fourier", "multimodal", "weekday", "saturday", "sunday", "util", "sabado", "domingo", "semana")
        or (day_of_week is not None and regime_norm not in ("unimodal", "gaussian"))
        or (peaks is not None and len(peaks) >= 1)
    )

    if is_multimodal:
        return calculate_multimodal_bairro_population(
            current_time_hours=current_time_hours,
            N_max=N_max,
            N_min=N_min,
            gamma_seasonality=gamma_seasonality,
            step_minutes=step_minutes,
            peaks=peaks,
            regime="trimodal" if regime_norm in ("multimodal", "") else regime_norm,
            fourier_harmonics=fourier_harmonics,
            fourier_beta0=fourier_beta0,
            day_of_week=day_of_week,
            season=None,
            weather=None,
            manual_gamma=None,
            config_path=config_path,
        )

    if not math.isfinite(current_time_hours):
        raise ValueError("current_time_hours deve ser um número finito.")
    if not math.isfinite(gamma_seasonality):
        raise ValueError("gamma_seasonality deve ser um número finito.")
    if not math.isfinite(t_peak):
        raise ValueError("t_peak deve ser um número finito.")
    if not math.isfinite(sigma) or sigma <= 0.0:
        raise ValueError("sigma deve ser finito e estritamente positivo (> 0).")
    if not math.isfinite(step_minutes) or step_minutes <= 0.0:
        raise ValueError("step_minutes deve ser finito e estritamente positivo (> 0).")
    h_t = calculate_circadian_hour(current_time_hours)
    two_sigma_sq = 2.0 * (sigma ** 2)
    
    # Avaliação analítica da Gaussiana circular 24h no instante t
    diff = _circular_hour_diff(h_t, t_peak)
    exponent = -(diff * diff) / two_sigma_sq
    
    if exponent < -50.0:
        gaussian_term = 0.0
    else:
        gaussian_term = math.exp(exponent)
    
    amplitude = max(0, N_max - N_min)
    scaled_t = gamma_seasonality * (N_min + amplitude * gaussian_term)
    if not math.isfinite(scaled_t):
        raise ValueError("N_bairro excedeu o limite finito float64.")
    N_bairro = float(max(0.0, scaled_t))
    
    # Avaliação analítica no próximo instante t + dt para influxo diferencial ΔN (Item 1 e 2)
    dt_hours = step_minutes / 60.0
    h_next = calculate_circadian_hour(current_time_hours + dt_hours)
    diff_next = _circular_hour_diff(h_next, t_peak)
    exponent_next = -(diff_next * diff_next) / two_sigma_sq
    
    if exponent_next < -50.0:
        gaussian_next = 0.0
    else:
        gaussian_next = math.exp(exponent_next)
        
    scaled_next = gamma_seasonality * (N_min + amplitude * gaussian_next)
    if not math.isfinite(scaled_next):
        raise ValueError("N_bairro excedeu o limite finito float64.")
    N_bairro_next = float(max(0.0, scaled_next))
    
    # Variação positiva (apenas novos ingressos através dos portões)
    delta_N = float(max(0.0, N_bairro_next - N_bairro))
    rate_per_minute = delta_N / step_minutes if step_minutes > 0.0 else 0.0
    
    # Inclinação analítica da curva dN/dt (pessoas/hora)
    slope = (
        0.0
        if gamma_seasonality <= 0.0
        else float(gamma_seasonality * amplitude * gaussian_term * (-(diff) / (sigma ** 2)))
    )
    
    return BairroPopulation(
        N_bairro=N_bairro,
        circadian_hour=h_t,
        delta_N=delta_N,
        rate_per_minute=rate_per_minute,
        step_minutes=step_minutes,
        slope=slope,
    )


def calculate_multimodal_bairro_volume(
    t_hours: float,
    gamma: float = 1.0,
    N_min: float = 15.0,
    N_max: float = 300.0,
    regime: str = "trimodal",
    peaks: Optional[Sequence[Any]] = None,
    step_minutes: float = 5.0,
) -> float:
    """Avalia o volume de pedestres N_bairro(t) no regime multimodal (Doc 01 v2.0)."""
    pop = calculate_multimodal_bairro_population(
        current_time_hours=t_hours,
        N_max=int(N_max),
        N_min=int(N_min),
        gamma_seasonality=gamma,
        step_minutes=step_minutes,
        peaks=peaks,
        regime=regime,
    )
    return pop.N_bairro


def calculate_multimodal_bairro_influx(
    current_time_hours: float,
    step_minutes: float = 5.0,
    N_max: int = 300,
    N_min: int = 15,
    gamma_seasonality: float = 1.0,
    regime: str = "trimodal",
    peaks: Optional[Sequence[Any]] = None,
) -> Tuple[float, float]:
    """Calcula a taxa diferencial de novos ingressos ΔN no regime multimodal (Doc 01 v2.0)."""
    pop = calculate_multimodal_bairro_population(
        current_time_hours=current_time_hours,
        N_max=N_max,
        N_min=N_min,
        gamma_seasonality=gamma_seasonality,
        step_minutes=step_minutes,
        peaks=peaks,
        regime=regime,
    )
    return pop.delta_N, pop.rate_per_minute


def calculate_bairro_volume(
    t_hours: float,
    gamma: float = 1.0,
    N_min: float = 15.0,
    N_max: float = 300.0,
    t_peak: float = 16.5,
    sigma: float = 3.0,
    step_minutes: float = 5.0,
    regime: Optional[str] = None,
    peaks: Optional[Sequence[Any]] = None,
) -> float:
    """
    Avalia analiticamente a fórmula fechada da curva circadiana.
    Retorna apenas N_bairro(t) em indivíduos.
    """
    vol, _ = calculate_bairro_population(
        current_time_hours=t_hours,
        N_max=int(N_max),
        N_min=int(N_min),
        t_peak=t_peak,
        sigma=sigma,
        gamma_seasonality=gamma,
        step_minutes=step_minutes,
        regime=regime,
        peaks=peaks,
    )
    return vol


def calculate_bairro_influx(
    current_time_hours: float,
    step_minutes: float = 5.0,
    N_max: int = 300,
    N_min: int = 15,
    t_peak: float = 16.5,
    sigma: float = 3.0,
    gamma_seasonality: float = 1.0,
    regime: Optional[str] = None,
    peaks: Optional[Sequence[Any]] = None,
) -> Tuple[float, float]:
    """
    Calcula a taxa diferencial de novos ingressos no bairro Pelourinho no intervalo [t, t + dt] (Item 1 e 2).
    
    Formula:
        Delta_N = max(0, N_bairro(t + dt) - N_bairro(t))
        rate_per_minute = Delta_N / step_minutes
        
    Returns:
        Tuple[float, float]: (Delta_N, rate_per_minute) em indivíduos e indivíduos/minuto.
    """
    pop = calculate_bairro_population(
        current_time_hours=current_time_hours,
        N_max=N_max,
        N_min=N_min,
        t_peak=t_peak,
        sigma=sigma,
        gamma_seasonality=gamma_seasonality,
        step_minutes=step_minutes,
        regime=regime,
        peaks=peaks,
    )
    return pop.delta_N, pop.rate_per_minute


def normalize_gate_weights(w_weights: Union[np.ndarray, Sequence[float]]) -> np.ndarray:
    """
    Valida e normaliza o vetor de pesos dos portões de entrada w para garantir
    a restrição física de conservação de fluxo: sum(w_j) == 1.0 (RF03).
    
    Args:
        w_weights: Vetor de pesos dos portões.
        
    Returns:
        np.ndarray: Vetor float64 de dimensão (J,) com soma estritamente unitária.
    """
    w_arr = np.array(w_weights, dtype=np.float64)
    if w_arr.ndim != 1 or w_arr.size == 0:
        raise ValueError("O vetor de pesos w_weights deve ser 1D e não vazio.")

    if not np.all(np.isfinite(w_arr)):
        raise ValueError("Pesos de portão w_j devem ser números finitos.")

    if np.any(w_arr < 0.0):
        raise ValueError("Pesos de portão w_j não podem conter valores negativos.")
        
    w_sum = float(np.sum(w_arr))
    if w_sum <= 0.0:
        raise ValueError("A soma dos pesos dos portões deve ser estritamente maior que zero.")
        
    if not np.isclose(w_sum, 1.0, rtol=0.0, atol=1e-4):
        logger.warning(
            f"Soma dos pesos dos portões ({w_sum:.6f}) difere de 1.0. "
            "Aplicando normalização defensiva para conservação de fluxo."
        )
    if abs(w_sum - 1.0) > 1e-12:
        w_arr = w_arr / w_sum

    return w_arr


def distribute_to_gates(
    N_bairro: float,
    w_weights: Union[np.ndarray, Sequence[float]]
) -> np.ndarray:
    """
    Pondera o volume global N_bairro(t) entre os J sensores de portão através
    do vetor de pesos w_j (RF02).
    
    Formula:
        N_rotina,j(t) = w_j * N_bairro(t)
        N_rotina(t) = w * N_bairro(t)
        
    Args:
        N_bairro (float): Lotação global do bairro ou taxa incremental em indivíduos.
        w_weights: Vetor de pesos dos portões.
        
    Returns:
        np.ndarray: Vetor (J,) float64 com contagem de pessoas por portão (indivíduos).
    """
    w_norm = normalize_gate_weights(w_weights)
    return w_norm * float(N_bairro)


def allocate_gates(
    N_bairro: float,
    weights: Sequence[float],
) -> np.ndarray:
    """Alias para distribute_to_gates (RF02)."""
    return distribute_to_gates(N_bairro, weights)


def distribute_influx_to_gates(
    delta_N: float,
    w_weights: Union[np.ndarray, Sequence[float]],
) -> np.ndarray:
    """
    Distribui a taxa diferencial de novos ingressos delta_N entre os portões de entrada (Item 1).
    
    Formula:
        delta_N_rotina,j(t) = w_j * delta_N(t)
    """
    return distribute_to_gates(delta_N, w_weights)


@dataclass
class MacroFlowResult:
    """Estrutura em memória RAM intermediária para transmissão ao barramento (Canal D)."""
    t_hours: float
    circadian_h: float
    gamma: float
    N_bairro: float
    vector_N_rotina: List[float]
    allocations: List[SensorAllocation]
    timestamp_iso: str
    step_minutes: float = 5.0
    delta_N_bairro: float = 0.0
    rate_pedestrians_per_minute: float = 0.0
    vector_delta_N_rotina: List[float] = field(default_factory=list)
    delta_N_rotina: List[float] = field(default_factory=list)
    regime: str = "unimodal"
    node_ids: Optional[List[str]] = None

    def __post_init__(self):
        if not self.delta_N_rotina and self.vector_delta_N_rotina:
            self.delta_N_rotina = self.vector_delta_N_rotina
        elif not self.vector_delta_N_rotina and self.delta_N_rotina:
            self.vector_delta_N_rotina = self.delta_N_rotina
        if not self.node_ids and self.allocations:
            self.node_ids = [getattr(a, "node_id", None) or a.sensor_id for a in self.allocations]

    def to_response(self) -> MacroFlowResponse:
        """Converte para modelo Pydantic para serialização na API FastAPI."""
        return MacroFlowResponse(
            timestamp_iso=self.timestamp_iso,
            current_time_hours=self.t_hours,
            circadian_hour=round(self.circadian_h, 4),
            step_minutes=round(self.step_minutes, 2),
            gamma_seasonality=self.gamma,
            regime=self.regime,
            N_bairro_total=round(self.N_bairro, 2),
            total_bairro_volume=round(self.N_bairro, 2),
            delta_N_bairro=round(self.delta_N_bairro, 2),
            rate_pedestrians_per_minute=round(self.rate_pedestrians_per_minute, 4),
            allocations=self.allocations,
            vector_N_rotina=[round(v, 2) for v in self.vector_N_rotina],
            N_rotina=[round(v, 2) for v in self.vector_N_rotina],
            vector_delta_N_rotina=[round(v, 2) for v in self.vector_delta_N_rotina],
            delta_N_rotina=[round(v, 2) for v in self.vector_delta_N_rotina],
            sensor_ids=[a.sensor_id for a in self.allocations] if self.allocations else None,
            node_ids=self.node_ids or ([getattr(a, "node_id", None) or a.sensor_id for a in self.allocations] if self.allocations else None),
        )


def _resolve_active_regime(
    regime: Optional[str],
    config: MacroFlowConfig,
    day_of_week: Optional[Union[int, str]],
) -> str:
    if regime is not None and str(regime).strip():
        return str(regime).lower().strip()
    cfg_regime = (getattr(config, "regime", "unimodal") or "unimodal").lower().strip()
    fields_set = getattr(config, "model_fields_set", set())
    if day_of_week is not None and "regime" not in fields_set and cfg_regime in ("unimodal", "gaussian"):
        return "trimodal"
    return cfg_regime


class MacroFlowSimulator:
    """
    Simulador de Macro-Fluxo de Pedestres do Pelourinho (Doc 01).
    
    Gerencia a configuração dos nós de sensoriamento, validação de conservação
    de fluxo (RF03) e avaliações contínuas em O(1).
    Suporta v1.0 (unimodal) e v2.0 (trimodal / Fourier K=3).
    """

    def __init__(self, config: Optional[MacroFlowConfig] = None) -> None:
        self.config = config or MacroFlowConfig()
        self._validate_weights()
        self._weights_cache = np.array(self.gate_weights, dtype=np.float64)

    def _validate_weights(self) -> None:
        """Garante a conservação de fluxo sum(w_j) == 1.0 (RF03)."""
        total = sum(g.gate_weight for g in self.config.gates)
        if abs(total - 1.0) > 1e-4:
            raise ValueError(
                f"Conservação de fluxo violada (RF03): soma dos pesos = {total:.4f} != 1.0"
            )

    @property
    def gate_weights(self) -> List[float]:
        return [g.gate_weight for g in self.config.gates]

    @property
    def sensor_ids(self) -> List[str]:
        return [g.sensor_id for g in self.config.gates]

    @property
    def node_ids(self) -> List[str]:
        return [getattr(g, "node_id", None) or g.sensor_id for g in self.config.gates]

    def evaluate(
        self,
        t_hours: Optional[float] = None,
        gamma: float = 1.0,
        step_minutes: Optional[float] = None,
        regime: Optional[str] = None,
        day_of_week: Optional[Union[int, str]] = None,
        season: Optional[str] = None,
        weather: Optional[str] = None,
        manual_gamma: Optional[float] = None,
        config_path: Optional[str] = None,
    ) -> MacroFlowResult:
        """Executa um ciclo completo de cálculo analítico e diferencial em O(1) (RNF01, Itens 1 e 2)."""
        if t_hours is None:
            t_hours = current_system_hour()
            
        dt_minutes = step_minutes if step_minutes is not None else getattr(self.config, "step_minutes", 5.0)
        h = calculate_circadian_hour(t_hours)
        active_day = day_of_week if day_of_week is not None else getattr(self.config, "day_of_week", None)
        active_regime = _resolve_active_regime(regime, self.config, active_day)
        active_season = season if season is not None else getattr(self.config, "season", None)
        active_weather = weather if weather is not None else getattr(self.config, "weather", None)
        active_manual_gamma = manual_gamma if manual_gamma is not None else getattr(self.config, "manual_gamma", None)

        if active_season is not None or active_weather is not None:
            base_g = active_manual_gamma if active_manual_gamma is not None else gamma
            gamma = calculate_gamma_seasonality(
                season=active_season, weather=active_weather, manual_gamma=base_g, config_path=config_path
            )
        elif active_manual_gamma is not None:
            gamma = float(active_manual_gamma)
        
        pop = calculate_bairro_population(
            current_time_hours=t_hours,
            N_max=self.config.N_max,
            N_min=self.config.N_min,
            t_peak=self.config.t_peak,
            sigma=self.config.sigma,
            gamma_seasonality=gamma,
            step_minutes=dt_minutes,
            regime=active_regime,
            peaks=getattr(self.config, "peaks", None),
            fourier_harmonics=getattr(self.config, "fourier_harmonics", None),
            fourier_beta0=getattr(self.config, "fourier_beta0", None),
            day_of_week=active_day,
            season=None,
            weather=None,
            manual_gamma=None,
            config_path=config_path,
        )
        N_bairro = pop.N_bairro
        delta_N = pop.delta_N
        rate_min = pop.rate_per_minute
        
        raw_allocated = self._weights_cache * N_bairro
        raw_delta = self._weights_cache * delta_N
        vec_list = raw_allocated.tolist()
        delta_vec_list = raw_delta.tolist()
            
        allocations: List[SensorAllocation] = []
        for gate, val, d_val in zip(self.config.gates, vec_list, delta_vec_list):
            node_id_val = getattr(gate, "node_id", None) or gate.sensor_id
            allocations.append(
                SensorAllocation(
                    node_id=node_id_val,
                    sensor_id=gate.sensor_id,
                    nome_local=gate.nome_local,
                    gate_weight=gate.gate_weight,
                    count_pedestrians=round(val, 2),
                    incremental_pedestrians=round(d_val, 2),
                    delta_pedestrians=round(d_val, 2),
                )
            )
            
        return MacroFlowResult(
            t_hours=t_hours,
            circadian_h=h,
            gamma=gamma,
            N_bairro=N_bairro,
            vector_N_rotina=vec_list,
            allocations=allocations,
            timestamp_iso=datetime.now().isoformat(),
            step_minutes=dt_minutes,
            delta_N_bairro=delta_N,
            rate_pedestrians_per_minute=rate_min,
            vector_delta_N_rotina=delta_vec_list,
            delta_N_rotina=delta_vec_list,
            regime=active_regime,
            node_ids=self.node_ids,
        )

    def generate_24h_curve(
        self,
        step_hours: float = 0.25,
        gamma: float = 1.0,
        regime: Optional[str] = None,
        day_of_week: Optional[Union[int, str]] = None,
        season: Optional[str] = None,
        weather: Optional[str] = None,
        manual_gamma: Optional[float] = None,
    ) -> List[dict]:
        """Gera os pontos amostrais de 00h00 a 23h45 da curva circadiana contínua."""
        if not math.isfinite(step_hours) or step_hours <= 0.0:
            raise ValueError("step_hours deve ser finito e estritamente positivo (> 0).")

        curve = []
        active_day = day_of_week if day_of_week is not None else getattr(self.config, "day_of_week", None)
        active_regime = _resolve_active_regime(regime, self.config, active_day)
        n_steps = int(math.ceil((24.0 - 1e-9) / step_hours))

        for k in range(n_steps):
            t = k * step_hours
            if t >= 24.0 - 1e-9:
                break
            h_int = int(t)
            m_int = int(round((t - h_int) * 60))
            if m_int >= 60:
                h_int = (h_int + 1) % 24
                m_int = 0
            time_str = f"{h_int:02d}:{m_int:02d}"

            res = self.evaluate(
                t_hours=t,
                gamma=gamma,
                regime=active_regime,
                day_of_week=day_of_week,
                season=season,
                weather=weather,
                manual_gamma=manual_gamma,
            )

            curve.append({
                "hour": round(t, 2),
                "hour_formatted": time_str,
                "total_bairro_volume": round(res.N_bairro, 2),
            })

        return curve


def calculate_macro_flow(
    current_time_hours: float,
    gamma_seasonality: float = 1.0,
    config: Optional[MacroFlowConfig] = None,
    sensor_ids: Optional[list[str]] = None,
    step_minutes: Optional[float] = None,
    use_incremental: bool = False,
    regime: Optional[str] = None,
    day_of_week: Optional[Union[int, str]] = None,
    season: Optional[str] = None,
    weather: Optional[str] = None,
    manual_gamma: Optional[float] = None,
    config_path: Optional[str] = None,
) -> MacroFlowResponse:
    """
    Função principal do Subsistema de Macro-Fluxo (Doc 01, Doc 01-A e Doc 01-B).
    Recebe os parâmetros de entrada (Canais A, B, C) e calcula a distribuição de pessoas
    na rotina dos portões (Canal D), oferecendo tanto o volume global absoluto quanto
    o fluxo diferencial incremental de novos ingressos ΔN (Item 1 e 2), suportando
    regimes unimodal (v1.0), multimodal trimodal/Fourier (v2.0) e presets de dias da semana.
    """
    if config is None:
        config = MacroFlowConfig()
        
    dt_minutes = step_minutes if step_minutes is not None else getattr(config, "step_minutes", 5.0)
    active_day = day_of_week if day_of_week is not None else getattr(config, "day_of_week", None)
    active_regime = _resolve_active_regime(regime, config, active_day)
    active_season = season if season is not None else getattr(config, "season", None)
    active_weather = weather if weather is not None else getattr(config, "weather", None)
    active_manual_gamma = manual_gamma if manual_gamma is not None else getattr(config, "manual_gamma", None)

    if active_season is not None or active_weather is not None:
        base_g = active_manual_gamma if active_manual_gamma is not None else gamma_seasonality
        gamma_seasonality = calculate_gamma_seasonality(
            season=active_season, weather=active_weather, manual_gamma=base_g, config_path=config_path
        )
    elif active_manual_gamma is not None:
        gamma_seasonality = float(active_manual_gamma)
    
    pop = calculate_bairro_population(
        current_time_hours=current_time_hours,
        N_max=config.N_max,
        N_min=config.N_min,
        t_peak=config.t_peak,
        sigma=config.sigma,
        gamma_seasonality=gamma_seasonality,
        step_minutes=dt_minutes,
        regime=active_regime,
        peaks=getattr(config, "peaks", None),
        fourier_harmonics=getattr(config, "fourier_harmonics", None),
        fourier_beta0=getattr(config, "fourier_beta0", None),
        day_of_week=active_day,
        season=None,
        weather=None,
        manual_gamma=None,
        config_path=config_path,
    )
    
    N_bairro = pop.N_bairro
    delta_N = pop.delta_N
    
    # Otimização O(1) de multiplicação direta em lista
    w_list = config.w_weights
    vec_list = [w * N_bairro for w in w_list]
    delta_vec_list = [w * delta_N for w in w_list]
    
    allocations = []
    if config.gates and len(config.gates) == len(vec_list):
        for gate, val, d_val in zip(config.gates, vec_list, delta_vec_list):
            node_id_val = getattr(gate, "node_id", None) or gate.sensor_id
            allocations.append(
                SensorAllocation(
                    node_id=node_id_val,
                    sensor_id=gate.sensor_id,
                    nome_local=gate.nome_local,
                    gate_weight=gate.gate_weight,
                    count_pedestrians=round(val, 2),
                    incremental_pedestrians=round(d_val, 2),
                    delta_pedestrians=round(d_val, 2),
                )
            )
            
    active_N_rotina = delta_vec_list if use_incremental else vec_list
    final_node_ids = [getattr(g, "node_id", None) or g.sensor_id for g in config.gates] if config.gates else None
    final_sensor_ids = sensor_ids or ([g.sensor_id for g in config.gates] if config.gates else None)
    
    return MacroFlowResponse(
        current_time_hours=current_time_hours,
        circadian_hour=pop.circadian_hour,
        step_minutes=dt_minutes,
        gamma_seasonality=gamma_seasonality,
        regime=active_regime,
        N_bairro_total=N_bairro,
        total_bairro_volume=N_bairro,
        delta_N_bairro=delta_N,
        rate_pedestrians_per_minute=pop.rate_per_minute,
        N_rotina=active_N_rotina,
        vector_N_rotina=active_N_rotina,
        delta_N_rotina=delta_vec_list,
        vector_delta_N_rotina=delta_vec_list,
        allocations=allocations,
        sensor_ids=final_sensor_ids,
        node_ids=final_node_ids,
    )

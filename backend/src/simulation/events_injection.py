"""
Motor Matemático para Injeção Dinâmica de Eventos e Padrões Culturais (Doc 02).

Calcula o vetor nodal E(t) em R^J de acréscimo pontual de público gerado por
atrações culturais, celebrações agendadas e manifestações espontâneas no Pelourinho,
sem dependência de datasets históricos prévios.

Classificação: Container de API / Subsistema de Eventos (Doc 02)
Complexidade Temporal: O(M) onde M é o número de eventos ativos (< 20 us)
"""

from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np

from src.simulation.schemas import (
    EventNodeBonus,
    EventRule,
    EventsInjectionConfig,
    EventsInjectionRequest,
    EventsInjectionResponse,
)

logger = logging.getLogger("simulation.events_injection")

# Caminhos padrão para arquivos de configuração JSON de eventos (Modo 1 e Modo 2)
DEFAULT_CALENDAR_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "shared", "calendario_cultural.json"
)
DEFAULT_AGENDA_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "shared", "agenda_eventos.json"
)


def calculate_gaussian_pulse(
    current_time_hours: float,
    peak_hour: float,
    duration_hours: float,
    magnitude: float,
) -> float:
    """
    Calcula a contribuição de um pulso Gaussiano individual no tempo t (RF01, RF02).

    Fórmula: E_jm(t) = A_jm * exp( - (t - tau_jm)^2 / (2 * sigma_jm^2) )

    Args:
        current_time_hours (float): Horário contínuo t em horas.
        peak_hour (float): Horário de pico tau_jm em horas fracionárias.
        duration_hours (float): Dispersão temporal sigma_jm em horas.
        magnitude (float): Amplitude A_jm em número de indivíduos.

    Returns:
        float: Volume de público injetado pelo pulso no instante t.
    """
    if not (
        math.isfinite(current_time_hours)
        and math.isfinite(peak_hour)
        and math.isfinite(duration_hours)
        and math.isfinite(magnitude)
    ):
        raise ValueError("Parâmetros de calculate_gaussian_pulse devem ser finitos.")

    if duration_hours <= 0.0 or magnitude <= 0.0:
        return 0.0

    delta_t = ((current_time_hours - peak_hour + 12.0) % 24.0) - 12.0
    exponent = -(delta_t * delta_t) / (2.0 * duration_hours * duration_hours)

    if exponent < -40.0:
        return 0.0

    return float(magnitude * math.exp(exponent))



def clip_event_magnitude(
    magnitude: float,
    node_capacity: int,
    min_ratio: float = 0.30,
    max_ratio: float = 0.95,
) -> float:
    """
    Aplica a calibração de magnitude por capacidade física do nó (RF04, Section 3.3).

    Fórmula: A_jm = clip(A_jm, min_ratio * N_j_max, max_ratio * N_j_max)

    Args:
        magnitude (float): Amplitude bruta desejada A_jm.
        node_capacity (int): Capacidade máxima física N_j_max do nó.
        min_ratio (float): Piso mínimo de proporcionalidade (default 0.30).
        max_ratio (float): Teto máximo de proporcionalidade (default 0.95).

    Returns:
        float: Amplitude A_jm calibrada dentro dos limites físicos do logradouro.
    """
    if node_capacity <= 0:
        return max(0.0, magnitude)

    min_cap = min_ratio * node_capacity
    max_cap = max_ratio * node_capacity

    return float(np.clip(magnitude, min_cap, max_cap))


def apply_collective_saturation_damping(
    vector_E: np.ndarray,
    node_capacities: Union[np.ndarray, Sequence[int]],
    damping_factor: float = 1.5,
) -> np.ndarray:
    """
    Aplica amortecimento logístico de aglomeração física em nós com eventos simultâneos.

    Fundamentação Científica (Doc 02):
      - John Fruin (1971): Pedestrian Planning and Design (Nível de Serviço LOS F sob saturação);
      - Dirk Helbing (Nature, 2000): Escape Panic e transição para sólido viscoso granular;
      - Ulrich Weidmann (1993): Diagrama Fundamental do Pedestre com colapso de escoamento.

    Fórmula:
      E_j_calibrado(t) = E_j(t) / (1.0 + E_j(t) / (damping_factor * N_j_max))
    """
    if not math.isfinite(damping_factor) or damping_factor <= 0.0:
        raise ValueError("damping_factor deve ser finito e estritamente positivo (> 0).")
    caps = np.asarray(node_capacities, dtype=np.float64)
    result = np.copy(np.asarray(vector_E, dtype=np.float64))
    if not np.all(np.isfinite(result)) or not np.all(np.isfinite(caps)):
        raise ValueError("vector_E e node_capacities devem conter apenas valores finitos.")
    for j in range(len(result)):
        if j < len(caps) and caps[j] > 0 and result[j] > 0.0:
            denom = 1.0 + (result[j] / (damping_factor * caps[j]))
            result[j] = result[j] / denom
    return result


# -----------------------------------------------------------------------------
# Contrato Operacional do Modo Carnaval (Doc 02, Seção 2.3)
# -----------------------------------------------------------------------------
CARNAVAL_PRESET_CONTRACT: Dict[str, Any] = {
    "name": "Aplicar Evento Carnaval",
    "gamma_seasonality": 2.50,               # Multiplicador sazonal calibrado para megacomemoração (Doc 02)
    "damping_factor": 1.20,                  # Amortecimento coletivo ativo de Fruin / Helbing / Weidmann
    "gate_inflow_cap": 120.0,                # Teto/limitador de vazão de entrada nos portões externos (portais de revista da PMBA)
    "curfew_hours": 4.0,                     # Janela e ápice estendidos para a madrugada (até as 04h00)
    "peak_window": [20.0, 4.0],              # Janela ativa contínua da folia (20h00 às 04h00)
    "pmba_security_checkpoints": True,       # Simulação de portais de segurança e revista com controle de escoamento
    "description": "Preset Carnaval: Blindagem de Saturação, Amortecimento Fruin/Helbing, Portais de Revista PMBA e Madrugada Ativa (até 04h00).",
}


def get_carnaval_preset_contract() -> Dict[str, Any]:
    """Retorna o contrato explícito de parâmetros e calibrações para o modo Carnaval (Doc 02)."""
    return dict(CARNAVAL_PRESET_CONTRACT)


def apply_carnaval_gate_inflow_limit(
    inflow_vector: Union[np.ndarray, Sequence[float]],
    gate_cap: float = 120.0,
) -> np.ndarray:
    """
    Aplica o teto de vazão de entrada nos portões externos simulando os portais de revista da PMBA (Doc 02).
    
    Args:
        inflow_vector: Vetor de ingressos (Delta_N ou N_rotina) nos portões.
        gate_cap: Teto máximo de vazão de pedestres por portão no ciclo.
        
    Returns:
        np.ndarray: Ingressos limitados pela capacidade física dos portais de segurança.
    """
    if not math.isfinite(gate_cap) or gate_cap < 0.0:
        raise ValueError("gate_cap deve ser finito e não-negativo (>= 0).")
    arr = np.asarray(inflow_vector, dtype=np.float64)
    return np.clip(arr, 0.0, gate_cap)


def calculate_itinerant_pulses(
    current_time_hours: float,
    rule: EventRule,
    node_capacities: Sequence[int],
    min_ratio: float = 0.30,
    max_ratio: float = 0.95,
    distance_per_step_m: float = 100.0,
    distance_matrix: Optional[np.ndarray] = None,
) -> List[Tuple[int, float, float, float]]:
    """
    Calcula os pulsos Gaussianos defasados no tempo para cortejos itinerantes em movimento (Doc 02).

    Fórmula:
      tau_n_k = tau_inicio + sum_{i=1}^{k-1} distancia(n_i, n_{i+1}) / v_marcha
      v_marcha ~ 2.0 km/h (33.3 m/min = 2000.0 m/h)

    Args:
        current_time_hours: Horário contínuo t em horas.
        rule: Regra do evento itinerante com waypoints e march_velocity_kmh.
        node_capacities: Vetor de capacidades dos nós da rede.
        min_ratio: Piso de calibração de magnitude (0.30).
        max_ratio: Teto de calibração de magnitude (0.95).
        distance_per_step_m: Distância fallback entre waypoints se distance_matrix for omitida (100.0 m).
        distance_matrix: Matriz opcional de distâncias reais do grafo D[i, j] em metros.

    Returns:
        List[Tuple[int, float, float, float]]: (node_index, pulse_value, calibrated_A, tau_node).
    """
    pulses: List[Tuple[int, float, float, float]] = []
    waypoints = rule.waypoints or ([rule.sensor_index] if rule.sensor_index is not None else [])
    if not waypoints:
        return pulses

    v_marcha_mh = max(100.0, rule.march_velocity_kmh * 1000.0)  # 2000.0 m/h padrão
    accum_dist_m = 0.0

    for k, node_j in enumerate(waypoints):
        if node_j < 0:
            raise ValueError(f"Waypoint inválido (índice negativo): {node_j}")
        if k > 0:
            step_dist = distance_per_step_m
            if distance_matrix is not None:
                prev_node = waypoints[k - 1]
                if prev_node < 0:
                    raise ValueError(f"Waypoint inválido (índice negativo): {prev_node}")
                try:
                    step_dist = float(distance_matrix[prev_node][node_j])
                except (IndexError, TypeError, KeyError):
                    step_dist = distance_per_step_m
            if not math.isfinite(step_dist) or step_dist < 0.0:
                raise ValueError(f"Distância inválida entre waypoints: {step_dist}")
            accum_dist_m += step_dist
        tau_k = rule.peak_hour + (accum_dist_m / v_marcha_mh)

        cap_j = node_capacities[node_j] if 0 <= node_j < len(node_capacities) else 150
        if rule.mode.upper() == "RELATIVE" and rule.capacity_ratio is not None:
            raw_mag = rule.capacity_ratio * cap_j
        else:
            raw_mag = rule.magnitude

        calibrated_A = clip_event_magnitude(
            magnitude=raw_mag,
            node_capacity=cap_j,
            min_ratio=min_ratio,
            max_ratio=max_ratio,
        )

        pulse = calculate_gaussian_pulse(
            current_time_hours=current_time_hours,
            peak_hour=tau_k,
            duration_hours=rule.duration_hours,
            magnitude=calibrated_A,
        )
        if pulse > 0.001:
            pulses.append((node_j, pulse, calibrated_A, tau_k))

    return pulses


class EventsInjectionSimulator:
    """
    Simulador de Injeção Dinâmica de Eventos e Padrões Culturais (Doc 02).

    Suporta os 3 Modos de Ingestão:
      - Modo 1: Calendário Cultural Fixo (Recorrente por dia da semana)
      - Modo 2: Agenda Externa Pontual (Tabela/JSON de eventos agendados)
      - Modo 3: Monte Carlo Estocástico Espontâneo (Sorteio probabilístico p=0.15 à tarde)
    """

    def __init__(
        self,
        config: Optional[EventsInjectionConfig] = None,
        default_node_capacities: Optional[List[int]] = None,
        calendar_path: str = DEFAULT_CALENDAR_PATH,
        agenda_path: str = DEFAULT_AGENDA_PATH,
        seed: Optional[int] = None,
    ) -> None:
        """
        Inicializa o simulador de eventos com configurações e tabelas padrão.
        """
        self.config = config or EventsInjectionConfig()
        self.calendar_path = calendar_path
        self.agenda_path = agenda_path
        self._seed = seed
        self._rng = np.random.default_rng(seed)

        # Capacidades padrão de nós caso Canal A não seja fornecido (J = 5 nós oficiais do Pelourinho)
        # Index 0: Elevador Lacerda (150)
        # Index 1: Praça da Sé (120)
        # Index 2: Ladeira do Carmo / Rosário (80)
        # Index 3: Largo do Pelourinho (250)
        # Index 4: Terreiro de Jesus (200)
        self.default_node_capacities = (
            default_node_capacities
            if default_node_capacities is not None
            else [150, 120, 80, 250, 200]
        )

        self._calendar_rules: List[EventRule] = self._load_calendar_rules()
        self._agenda_events: List[EventRule] = self._load_agenda_events()
        self._spontaneous_events: List[Dict[str, Any]] = []

    def reset_rng(self, seed: Optional[int] = None) -> None:
        """Reinicializa o gerador aleatório interno para reprodutibilidade determinística."""
        active_seed = self._seed if seed is None else seed
        self._seed = active_seed
        self._rng = np.random.default_rng(active_seed)

    def _load_calendar_rules(self) -> List[EventRule]:
        """Carrega regras do Modo 1 (Calendário Cultural Fixo) de arquivo JSON se existir."""
        rules = []
        if os.path.exists(self.calendar_path):
            try:
                with open(self.calendar_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        item["is_recurring"] = True
                        rules.append(EventRule.model_validate(item))
            except Exception as e:
                logger.warning(f"Não foi possível carregar {self.calendar_path}: {e}")
        return rules

    def _load_agenda_events(self) -> List[EventRule]:
        """Carrega eventos do Modo 2 (Agenda Externa Pontual) de arquivo JSON se existir."""
        events = []
        if os.path.exists(self.agenda_path):
            try:
                with open(self.agenda_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data:
                        item["is_recurring"] = False
                        events.append(EventRule.model_validate(item))
            except Exception as e:
                logger.warning(f"Não foi possível carregar {self.agenda_path}: {e}")
        return events

    def evaluate(
        self,
        current_time_hours: Optional[float] = None,
        day_of_week: Optional[int] = None,
        node_capacities: Optional[List[int]] = None,
        events_registry: Optional[List[EventRule]] = None,
        distance_matrix: Optional[np.ndarray] = None,
        seed: Optional[int] = None,
    ) -> EventsInjectionResponse:
        """
        Executa o cálculo vetorial de injeção de eventos E(t) em R^J (RF01 - RF05).

        Args:
            current_time_hours (float, opcional): Hora contínua t em [0, 24).
            day_of_week (int, opcional): Dia da semana 0..6.
            node_capacities (List[int], opcional): Vetor de capacidade N_j_max.
            events_registry (List[EventRule], opcional): Lista customizada de eventos.
            distance_matrix (np.ndarray, opcional): Matriz de distâncias reais entre nós em metros.
            seed (int, opcional): Semente aleatória para reprodutibilidade no Modo 3.

        Returns:
            EventsInjectionResponse: Payload contendo vetor E(t), nó a nó, eventos ativos e metadados.
        """
        use_system_clock = current_time_hours is None
        now = datetime.now()
        if use_system_clock:
            current_time_hours = now.hour + (now.minute / 60.0) + (now.second / 3600.0)

        t_hours = float(current_time_hours % 24.0)

        if day_of_week is None:
            day_of_week = now.weekday() if use_system_clock else 0

        caps = (
            np.array(node_capacities, dtype=np.int32)
            if node_capacities is not None
            else np.array(self.default_node_capacities, dtype=np.int32)
        )
        J = len(caps)

        # RNF02: Vetorização e Memória - Array NumPy float64 pré-alocado
        vector_E = np.zeros(J, dtype=np.float64)
        active_events_list: List[Dict[str, Any]] = []
        node_active_counts = np.zeros(J, dtype=np.int32)

        # ======================================================================
        # MODO 1: Calendário Cultural Fixo (Recorrente por Dia da Semana)
        # ======================================================================
        if self.config.enable_mode1:
            base_rules = list(self._calendar_rules)
            if events_registry is not None:
                base_rules.extend(
                    [e for e in events_registry if e.is_recurring or e.day_of_week is not None]
                )
            for rule in base_rules:
                if rule.day_of_week is not None and rule.day_of_week != day_of_week:
                    continue

                is_itinerant = (getattr(rule, "event_type", "STATIC").upper() == "ITINERANT") and bool(rule.waypoints)
                if is_itinerant:
                    it_pulses = calculate_itinerant_pulses(
                        current_time_hours=t_hours,
                        rule=rule,
                        node_capacities=caps,
                        min_ratio=self.config.min_capacity_ratio,
                        max_ratio=self.config.max_capacity_ratio,
                        distance_matrix=distance_matrix,
                    )
                    for target_j, pulse, cal_A, tau_k in it_pulses:
                        if 0 <= target_j < J:
                            vector_E[target_j] += pulse
                            node_active_counts[target_j] += 1
                            active_events_list.append(
                                {
                                    "mode": "Mode 1 (Calendar Itinerant)",
                                    "event_id": f"{rule.event_id}_wp_{target_j}",
                                    "sensor_index": target_j,
                                    "pulse_value": round(pulse, 4),
                                    "calibrated_magnitude": round(cal_A, 2),
                                    "peak_hour": round(tau_k, 2),
                                    "duration_hours": rule.duration_hours,
                                }
                            )
                else:
                    j = int(rule.sensor_index)
                    if 0 <= j < J:
                        if getattr(rule, "mode", "ABSOLUTE").upper() == "RELATIVE" and getattr(rule, "capacity_ratio", None) is not None:
                            raw_mag = float(rule.capacity_ratio) * float(caps[j])
                        else:
                            raw_mag = float(rule.magnitude)

                        calibrated_A = clip_event_magnitude(
                            magnitude=raw_mag,
                            node_capacity=caps[j],
                            min_ratio=self.config.min_capacity_ratio,
                            max_ratio=self.config.max_capacity_ratio,
                        )
                        pulse = calculate_gaussian_pulse(
                            current_time_hours=t_hours,
                            peak_hour=rule.peak_hour,
                            duration_hours=rule.duration_hours,
                            magnitude=calibrated_A,
                        )
                        if pulse > 0.001:
                            vector_E[j] += pulse
                            node_active_counts[j] += 1
                            active_events_list.append(
                                {
                                    "mode": "Mode 1 (Calendar)",
                                    "event_id": rule.event_id,
                                    "sensor_index": j,
                                    "pulse_value": round(pulse, 4),
                                    "calibrated_magnitude": round(calibrated_A, 2),
                                    "peak_hour": rule.peak_hour,
                                    "duration_hours": rule.duration_hours,
                                }
                            )

        # ======================================================================
        # MODO 2: Agenda de Eventos Pontuais (JSON / GeoPackage)
        # ======================================================================
        if self.config.enable_mode2:
            base_agenda = list(self._agenda_events)
            if events_registry is not None:
                base_agenda.extend(
                    [e for e in events_registry if (not e.is_recurring) and (e.day_of_week is None)]
                )
            for event in base_agenda:
                is_itinerant = (getattr(event, "event_type", "STATIC").upper() == "ITINERANT") and bool(event.waypoints)
                if is_itinerant:
                    it_pulses = calculate_itinerant_pulses(
                        current_time_hours=t_hours,
                        rule=event,
                        node_capacities=caps,
                        min_ratio=self.config.min_capacity_ratio,
                        max_ratio=self.config.max_capacity_ratio,
                        distance_matrix=distance_matrix,
                    )
                    for target_j, pulse, cal_A, tau_k in it_pulses:
                        if 0 <= target_j < J:
                            vector_E[target_j] += pulse
                            node_active_counts[target_j] += 1
                            active_events_list.append(
                                {
                                    "mode": "Mode 2 (Agenda Itinerant)",
                                    "event_id": f"{event.event_id}_wp_{target_j}",
                                    "sensor_index": target_j,
                                    "pulse_value": round(pulse, 4),
                                    "calibrated_magnitude": round(cal_A, 2),
                                    "peak_hour": round(tau_k, 2),
                                    "duration_hours": event.duration_hours,
                                }
                            )
                else:
                    j = int(event.sensor_index)
                    if 0 <= j < J:
                        if getattr(event, "mode", "ABSOLUTE").upper() == "RELATIVE" and getattr(event, "capacity_ratio", None) is not None:
                            raw_mag = float(event.capacity_ratio) * float(caps[j])
                        else:
                            raw_mag = float(event.magnitude)

                        calibrated_A = clip_event_magnitude(
                            magnitude=raw_mag,
                            node_capacity=caps[j],
                            min_ratio=self.config.min_capacity_ratio,
                            max_ratio=self.config.max_capacity_ratio,
                        )
                        pulse = calculate_gaussian_pulse(
                            current_time_hours=t_hours,
                            peak_hour=event.peak_hour,
                            duration_hours=event.duration_hours,
                            magnitude=calibrated_A,
                        )
                        if pulse > 0.001:
                            vector_E[j] += pulse
                            node_active_counts[j] += 1
                            active_events_list.append(
                                {
                                    "mode": "Mode 2 (Agenda)",
                                    "event_id": event.event_id,
                                    "sensor_index": j,
                                    "pulse_value": round(pulse, 4),
                                    "calibrated_magnitude": round(calibrated_A, 2),
                                    "peak_hour": event.peak_hour,
                                    "duration_hours": event.duration_hours,
                                }
                            )

        # ======================================================================
        # MODO 3: Monte Carlo Estocástico Espontâneo (Pelourinho Afternoon)
        # ======================================================================
        self._spontaneous_events = [
            event for event in self._spontaneous_events
            if abs(((t_hours - event["peak_hour"] + 12.0) % 24.0) - 12.0) <= 3.0 * event["duration_hours"]
        ]

        for spontaneous_event in self._spontaneous_events:
            target_j = int(spontaneous_event["sensor_index"])
            if 0 <= target_j < J:
                pulse = calculate_gaussian_pulse(
                    current_time_hours=t_hours,
                    peak_hour=spontaneous_event["peak_hour"],
                    duration_hours=spontaneous_event["duration_hours"],
                    magnitude=spontaneous_event["magnitude"],
                )
                if pulse > 0.001:
                    vector_E[target_j] += pulse
                    node_active_counts[target_j] += 1
                    active_events_list.append(
                        {
                            "mode": "Mode 3 (Monte Carlo)",
                            "event_id": spontaneous_event["event_id"],
                            "sensor_index": target_j,
                            "pulse_value": round(pulse, 4),
                            "calibrated_magnitude": round(spontaneous_event["magnitude"], 2),
                            "peak_hour": spontaneous_event["peak_hour"],
                            "duration_hours": spontaneous_event["duration_hours"],
                        }
                    )

        if self.config.enable_mode3 and J > 0 and (14.0 <= t_hours <= 18.0):
            active_now = any(
                abs(((t_hours - event["peak_hour"] + 12.0) % 24.0) - 12.0) <= 3.0 * event["duration_hours"]
                for event in self._spontaneous_events
            )
            if not active_now:
                rng = np.random.default_rng(seed) if seed is not None else self._rng
                u = rng.random()
                if u <= self.config.monte_carlo_prob:
                    target_j = int(rng.integers(0, J))
                    raw_A = float(rng.normal(35.0, 10.0))
                    duration = float(rng.uniform(0.5, 1.2))

                    calibrated_A = clip_event_magnitude(
                        magnitude=max(5.0, raw_A),
                        node_capacity=caps[target_j],
                        min_ratio=self.config.min_capacity_ratio,
                        max_ratio=self.config.max_capacity_ratio,
                    )
                    event = {
                        "event_id": f"mc_spontaneous_node_{target_j}_{len(self._spontaneous_events)}",
                        "sensor_index": target_j,
                        "peak_hour": t_hours,
                        "duration_hours": duration,
                        "magnitude": calibrated_A,
                    }
                    self._spontaneous_events.append(event)

                    pulse = calculate_gaussian_pulse(
                        current_time_hours=t_hours,
                        peak_hour=t_hours,
                        duration_hours=duration,
                        magnitude=calibrated_A,
                    )
                    if pulse > 0.001:
                        vector_E[target_j] += pulse
                        node_active_counts[target_j] += 1
                        active_events_list.append(
                            {
                                "mode": "Mode 3 (Monte Carlo)",
                                "event_id": event["event_id"],
                                "sensor_index": target_j,
                                "pulse_value": round(pulse, 4),
                                "calibrated_magnitude": round(calibrated_A, 2),
                                "peak_hour": t_hours,
                                "duration_hours": round(duration, 2),
                            }
                        )

        # ======================================================================
        # Blindagem de Saturação Física e Amortecimento Coletivo (Fruin / Helbing / Weidmann)
        # ======================================================================
        carnaval_applied = bool(self.config.apply_carnaval_preset)
        if carnaval_applied:
            dfactor = (
                float(self.config.damping_factor)
                if "damping_factor" in self.config.model_fields_set
                else 1.2
            )
            carnaval_meta = get_carnaval_preset_contract()
            carnaval_meta["gamma_seasonality"] = float(self.config.carnaval_gamma_multiplier)
            carnaval_meta["gate_inflow_cap"] = float(self.config.carnaval_gate_inflow_cap)
            carnaval_meta["curfew_hours"] = float(self.config.carnaval_curfew_hours)
            carnaval_meta["damping_factor"] = dfactor
            carnaval_meta["peak_window"] = [20.0, float(self.config.carnaval_curfew_hours)]
        else:
            dfactor = float(self.config.damping_factor)
            carnaval_meta = None

        if self.config.enable_collective_damping or carnaval_applied:
            vector_E = apply_collective_saturation_damping(vector_E, caps, damping_factor=dfactor)

        # Prepara bônus detalhado nó a nó
        node_bonuses = [
            EventNodeBonus(
                sensor_id=f"sensor_{j}",
                sensor_index=j,
                event_bonus=float(vector_E[j]),
                node_capacity=int(caps[j]),
                active_events_count=int(node_active_counts[j]),
            )
            for j in range(J)
        ]

        return EventsInjectionResponse(
            timestamp_iso=now.isoformat(),
            current_time_hours=t_hours,
            day_of_week=day_of_week,
            vector_E_eventos=[float(val) for val in vector_E],
            node_bonuses=node_bonuses,
            active_events=active_events_list,
            carnaval_preset_applied=carnaval_applied,
            carnaval_metadata=carnaval_meta,
        )


def calculate_events_injection(
    current_time_hours: Optional[float] = None,
    day_of_week: Optional[int] = None,
    node_capacities: Optional[List[int]] = None,
    events_registry: Optional[List[EventRule]] = None,
    enable_mode1: bool = True,
    enable_mode2: bool = True,
    enable_mode3: bool = True,
    apply_carnaval_preset: bool = False,
    distance_matrix: Optional[np.ndarray] = None,
    seed: Optional[int] = None,
) -> np.ndarray:
    """
    Função funcional de alto nível para obter diretamente o array NumPy float64 (Doc 02).

    Args:
        current_time_hours (float, opcional): Hora contínua t.
        day_of_week (int, opcional): Dia da semana 0..6.
        node_capacities (List[int], opcional): Capacidades dos nós J.
        events_registry (List[EventRule], opcional): Lista de eventos.
        enable_mode1 (bool): Ativar Calendário Cultural Fixo.
        enable_mode2 (bool): Ativar Agenda de Eventos Pontuais.
        enable_mode3 (bool): Ativar Monte Carlo Estocástico.
        apply_carnaval_preset (bool): Ativar Preset com Blindagem e limites de Carnaval.
        distance_matrix (np.ndarray, opcional): Matriz de distâncias reais do grafo.
        seed (int, opcional): Semente aleatória.

    Returns:
        np.ndarray: Array 1D de shape (J,), dtype=np.float64 com o vetor E_eventos(t).
    """
    cfg = EventsInjectionConfig(
        enable_mode1=enable_mode1,
        enable_mode2=enable_mode2,
        enable_mode3=enable_mode3,
        apply_carnaval_preset=apply_carnaval_preset,
    )
    sim = EventsInjectionSimulator(config=cfg)
    resp = sim.evaluate(
        current_time_hours=current_time_hours,
        day_of_week=day_of_week,
        node_capacities=node_capacities,
        events_registry=events_registry,
        distance_matrix=distance_matrix,
        seed=seed,
    )
    return np.array(resp.vector_E_eventos, dtype=np.float64)

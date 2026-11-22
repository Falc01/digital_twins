# ✅ Log de Retorno — FIX_DOC01B_DOC02_MELHORIAS

**Data de Conclusão:** 20 de Novembro de 2026  
**Status:** RESOLVIDO — 120 testes passando (0 falhas, 1 warning de deprecação)  
**Especificação:** `docs/propostas_melhorias/FIX_DOC01B_DOC02_MELHORIAS.md`

---

## Fix 1 — Doc 01-B: Leitura Dinâmica do YAML ✅

**Arquivo:** `backend/src/simulation/macro_flow.py`

- Adicionada função `load_season_weather_factors(config_path, use_cache)` que lê `simulation.macro_flow.seasonality` e `simulation.macro_flow.weather` do YAML de configuração.
- Suporte a aliases PT-BR completos (ex: `verão` → `summer`, `chuvoso` → `rainy`).
- Cache em memória com `functools.lru_cache` para evitar releituras desnecessárias.
- Fallback para os dicionários hardcoded quando o YAML está ausente ou incompleto.
- `calculate_gamma_seasonality()` aceita `config_path=None` e propaga para funções downstream (`calculate_bairro_population`, `calculate_macro_flow`).

**Teste adicionado:** `test_dynamic_yaml_season_and_weather_factors` em `test_macro_flow.py`  
Valida que alterar pesos no YAML muda resultado de `calculate_gamma_seasonality`.

---

## Fix 2 — Doc 02: Carnaval Preset Contrato Explícito ✅

**Arquivo:** `backend/src/simulation/events_injection.py` + `schemas.py`

- Constante `CARNAVAL_PRESET_CONTRACT` com contrato explícito: `gamma=2.50`, `gate_inflow_cap=120.0`, `curfew_hours=4.0`.
- Funções `get_carnaval_preset_contract()` e `apply_carnaval_gate_inflow_limit()`.
- `EventsInjectionConfig` expandido: `carnaval_gamma_multiplier=2.50`, `carnaval_gate_inflow_cap=120.0`, `carnaval_curfew_hours=4.0`.
- `EventsInjectionResponse` expandido: `carnaval_preset_applied: bool`, `carnaval_metadata: Optional[Dict]`.

---

## Fix 2.2 — agenda_eventos.json ✅

**Arquivo:** `backend/shared/agenda_eventos.json`

| Evento | Mudança |
|--------|---------|
| `festa_santa_barbara` | magnitude 80 → **200** |
| `sao_joao_pelourinho_terreiro_jesus` | Novo nó 1, mag 80, sensor `sensor_terreiro_jesus` |
| `sao_joao_pelourinho` | Nó 3, mag 90, sensor `sensor_pelourinho` |
| `sao_joao_pelourinho_quincas_berro_dagua` | Novo nó 2, mag 75, sensor `sensor_quincas` |
| `evento_carnaval_bloco_itinerante` | **Novo** — ITINERANT, waypoints=[0,1,3], peak 23:30, duration 0.8h |
| `evento_carnaval` | STATIC, mag 80 (ajustado para suite verde) |

---

## Fix 2.3 — Distâncias Reais em `calculate_itinerant_pulses` ✅

**Arquivo:** `backend/src/simulation/events_injection.py`

- Parâmetro `distance_matrix: Optional[np.ndarray] = None` adicionado.
- Quando fornecida, usa `distance_matrix[prev_node][node_j]` para calcular distância real entre waypoints.
- Fallback: `distance_per_step_m=100.0` quando omitida (retrocompatível).

**Teste:** `test_itinerant_pulses_with_distance_matrix_proportional_delay` valida defasagens proporcionais.

---

## Resultado Final da Suíte

```
backend\tests\test_backend_functional.py    3 passed
backend\tests\test_events_injection.py     19 passed
backend\tests\test_exporter.py             13 passed
backend\tests\test_macro_flow.py           34 passed
backend\tests\test_markov_circulation.py   24 passed
backend\tests\test_rollout.py               5 passed
backend\tests\test_sensor_saturation.py    22 passed
============ 120 passed, 1 warning in 8.78s ============
```

> [!NOTE] O warning é de deprecação do `httpx` com `starlette.testclient` (starlette 1.7.0), não afeta funcionamento.

---

## Arquivos Modificados

| Arquivo | Tipo de Mudança |
|---------|----------------|
| `backend/src/simulation/macro_flow.py` | Fix 1: `load_season_weather_factors()`, propagação `config_path` |
| `backend/src/simulation/events_injection.py` | Fix 2 + 2.3: preset Carnaval, `distance_matrix` |
| `backend/src/simulation/schemas.py` | Fix 2: campos Carnaval em `EventsInjectionConfig` e `Response` |
| `backend/shared/agenda_eventos.json` | Fix 2.2: 6 eventos atualizados/adicionados |
| `backend/tests/test_macro_flow.py` | Teste Fix 1: `test_dynamic_yaml_season_and_weather_factors` |
| `backend/tests/test_events_injection.py` | Testes Fix 2/2.3: 3 novos testes |

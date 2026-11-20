# ðŸ”§ Fix Spec â€” Ajustes PÃ³s-RevisÃ£o (Doc 01-B e Doc 02)

**ReferÃªncias:**
- [`docs/propostas_melhorias/MELHORIA_DOC01B_SAZONALIDADE_E_CLIMA.md`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/docs/propostas_melhorias/MELHORIA_DOC01B_SAZONALIDADE_E_CLIMA.md)
- [`docs/propostas_melhorias/MELHORIA_DOC02_INJECAO_EVENTOS.md`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/docs/propostas_melhorias/MELHORIA_DOC02_INJECAO_EVENTOS.md)
- **Commits de referÃªncia no GitHub (`origin/main`):** `84702a64`, `158e1f48`
- **Status:** Pendente de CorreÃ§Ã£o (Apenas EspecificaÃ§Ã£o â€” Sem AlteraÃ§Ã£o de CÃ³digo)

---

## ðŸ“Œ Objetivo

Registrar objetivamente **o que deve ser ajustado** nos mÃ³dulos **Doc 01-B** e **Doc 02** para alinhar a implementaÃ§Ã£o do `origin/main` Ã s especificaÃ§Ãµes originais de melhoria.

---

## 1. Fix Doc 01-B â€” Sazonalidade, Clima e Override de $\gamma$

**Arquivos envolvidos:**
- [`backend/src/simulation/macro_flow.py`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/src/simulation/macro_flow.py)
- [`backend/shared/config_simulacao.yaml`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/shared/config_simulacao.yaml)
- [`backend/tests/test_macro_flow.py`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/tests/test_macro_flow.py)

### âŒ Desvio Atual
As seÃ§Ãµes `seasonality` e `weather` foram adicionadas em `config_simulacao.yaml`, porÃ©m `SEASON_FACTORS` e `WEATHER_FACTORS` em `macro_flow.py` estÃ£o **hardcoded**. Editar o YAML nÃ£o altera o comportamento do motor.

### âœ… O que deve mudar
1. **Leitura dinÃ¢mica do YAML em `macro_flow.py`:**
   - Criar helper (ex.: `load_season_weather_factors(config_path=...)`) que leia `simulation.macro_flow.seasonality` e `simulation.macro_flow.weather` de `backend/shared/config_simulacao.yaml`.
   - Manter os dicionÃ¡rios atuais (`SEASON_FACTORS`, `WEATHER_FACTORS`) apenas como **fallback** caso o arquivo YAML nÃ£o exista ou alguma chave esteja ausente, preservando aliases em portuguÃªs (`VERAO`, `CHUVA_FRACA`, etc.).
2. **IntegraÃ§Ã£o em `calculate_gamma_seasonality`:**
   - Consultar os fatores carregados do YAML (com cache ou recarga explÃ­cita), garantindo que alteraÃ§Ãµes nos pesos do `config_simulacao.yaml` reflitam diretamente no $\gamma_{\text{efetivo}}$.
3. **Teste unitÃ¡rio em `test_macro_flow.py`:**
   - Adicionar teste usando arquivo YAML temporÃ¡rio (ou override de caminho) comprovando que alterar um peso em `seasonality` ou `weather` no YAML muda o resultado de `calculate_gamma_seasonality`.

---

## 2. Fix Doc 02 â€” InjeÃ§Ã£o de Eventos, Cortejos e Blindagem de Carnaval

**Arquivos envolvidos:**
- [`backend/src/simulation/events_injection.py`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/src/simulation/events_injection.py)
- [`backend/shared/agenda_eventos.json`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/shared/agenda_eventos.json)
- [`backend/tests/test_events_injection.py`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/tests/test_events_injection.py)

### 2.1. Completar o Preset `"Aplicar Evento Carnaval"` (`apply_carnaval_preset`)
* **Desvio Atual:** Ativar `apply_carnaval_preset=True` em `EventsInjectionConfig` apenas reduz `damping_factor` de `1.5` para `1.2`.
* **O que deve mudar:**
  1. Definir um contrato explÃ­cito de parÃ¢metros para o modo Carnaval (ex.: helper ou bloco de preset acoplÃ¡vel ao rollout/macro-fluxo) que:
     - Ajuste automaticamente o multiplicador sazonal $\gamma$ para regime de megacomemoraÃ§Ã£o (conforme SeÃ§Ã£o 2.3 do Doc 02);
     - Aplique **teto/limitador de vazÃ£o de entrada nos portÃµes externos** (simulando os portais de revista da PMBA);
     - Estenda a janela/Ã¡pice de movimentaÃ§Ã£o de eventos e fluxo para a **madrugada (atÃ© as 04h00)**.
  2. Garantir que `apply_carnaval_preset=True` continue mantendo o amortecimento coletivo ativo e exportando metadados claros no resultado para consumo pelo motor de rollout/dashboard.

### 2.2. Completar [`backend/shared/agenda_eventos.json`](file:///c:/Users/joaof/Documents/Unifacs/ICs/digital_twins/backend/shared/agenda_eventos.json)
* **Desvio Atual:** Os eventos foram simplificados em relaÃ§Ã£o Ã  SeÃ§Ã£o 3.2 do Doc 02 (`festa_santa_barbara` com magnitude `80.0`, `sao_joao_pelourinho` em apenas 1 nÃ³ e `evento_carnaval` como evento `STATIC` Ãºnico).
* **O que deve mudar:**
  1. **`festa_santa_barbara`:** Atualizar `magnitude` para `200.0` (conforme spec $A = 200$).
  2. **`sao_joao_pelourinho`:** Expandir para **palcos simultÃ¢neos** nos Largos **Terreiro de Jesus**, **Largo do Pelourinho** e **Quincas Berro d'Ãgua** (mÃºltiplas entradas ou registros por palco no mesmo dia/horÃ¡rio).
  3. **`evento_carnaval`:** Cadastrar pelo menos um bloco/cortejo usando `event_type: "ITINERANT"` com sequÃªncia ordenada de `waypoints` pelos nÃ³s do Pelourinho (alÃ©m de eventuais palcos estÃ¡ticos).

### 2.3. Usar DistÃ¢ncias Reais do Grafo em `calculate_itinerant_pulses`
* **Desvio Atual:** `calculate_itinerant_pulses` em `events_injection.py` soma `distance_per_step_m = 100.0` fixo entre quaisquer waypoints consecutivos.
* **O que deve mudar:**
  1. Adicionar parÃ¢metro opcional `distance_matrix: Optional[np.ndarray] = None` (ou `node_coords`) em `calculate_itinerant_pulses` e `EventsInjectionSimulator.evaluate`.
  2. Quando `distance_matrix` for fornecida, calcular $\tau_{n_k} = \tau_{\text{inÃ­cio}} + \sum_{i=1}^{k-1} \frac{d(n_i, n_{i+1})}{v_{\text{marcha}}}$ usando `distance_matrix[waypoints[k-1], waypoints[k]]`.
  3. Manter `distance_per_step_m=100.0` apenas como **fallback** quando nenhuma matriz de distÃ¢ncias for passada (preservando retrocompatibilidade com chamadas/testes existentes).
  4. Adicionar teste em `test_events_injection.py` validando que distÃ¢ncias diferentes entre pares de waypoints produzem defasagens temporais proporcionais Ã  distÃ¢ncia real.


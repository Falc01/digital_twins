# 💡 Cofre Local de Ideias — digital_twins

## 📌 Ideias Pendentes & Features

- **18/08/2026**: Cofre local de ideias inicializado para o projeto digital_twins.
- **27/08/2026**: [Ideia] Implementar um gerador CLI/API que consuma os parâmetros do artigo `modelo_matematico_dados_sinteticos.md` para popular dinamicamente tabelas do GeoPackage e testar estresse de visualização no QGIS Server e Leaflet.
- **06/10/2026**: ✅ **[CONCLUÍDO EM 09/10]** [Organização de Docs] Realizada faxina e estruturação na pasta de documentação (`docs/` e `docs/explanation/dados_sinteticos/`). Criada camada fria `docs/archive/` e `docs/logs_retorno/archive/`, criado `docs/README.md` central e mantida apenas a documentação canônica ativa.
- **06/10/2026**: [Ideia - Futuro Pós-IC / Mestrado] Doc 05 (Protocolos de Validação & Langevin): manter no cofre para futura fase acadêmica de calibração microscópica de bancada e laudo KS/KL contra séries observacionais reais.
- **31/10/2026**: [Ideia - Verificação Formal & Testes de Invariantes] **Lean 4 Proofs + Property-Based Testing com Hypothesis**:
  - *Conceito:* Formalizar o Teorema da Conservação Estocástica de Linhas e Absorção Finita com Egress em um arquivo Lean 4 (`PelourinhoMarkovProof.lean`) para figurar como prova formal no apêndice do paper internacional da UNIFACS. Em paralelo, adotar a biblioteca Python `Hypothesis` para fuzzing formal das matrizes e funções contínuas contra milhares de casos de borda.
  - *Impacto:* Garantia matemática absoluta (teórica no Lean 4 e prática no Python) e peso acadêmico sem precedentes para um projeto de IC.
  - *Status:* Agendado para execução em conjunto com o agente assim que as 4 melhorias modulares forem concluídas pela equipe.
- **21/11/2026 (22:53)**: [Ideia - Simulação Doc 01 & Periodicidade Lean 4] **Gaussiana Circular de 24h em `macro_flow.py`**:
  - *Conceito:* Substituir a distância linear `diff = h - tau` pela distância mínima no relógio de 24h (`((h - tau + 12.0) % 24.0) - 12.0`) em `calculate_multimodal_bairro_population` (`macro_flow.py:519`) e `calculate_bairro_population` (`macro_flow.py:614, 628`), alinhando o Doc 01 à continuidade circular já aplicada no Doc 02 (`events_injection.py:64`) e ao modo periódico `fourier`.
  - *Impacto:* Elimina a descontinuidade/degrau artificial na virada da meia-noite (ex.: perfil `SATURDAY`, `tau=21.5`, cai de `221.87` às `23:59` para `25.00` às `00:00`) e habilita continuidade estrita em R/24Z para futuras provas no Lean 4. Requer revisar 2 asserts de valor linear às `03:00` em `backend/tests/test_macro_flow.py:93,221` (onde o unimodal padrão passa de `15.00` para `15.62`).
  - *Status:* Pendente de validação/aprovação após conferência em chat limpo (relacionado ao único item restante em `AUD-018`).

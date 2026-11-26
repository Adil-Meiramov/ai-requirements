# 🛡️ SpecGuard AI — LangGraph Multi-Agent Requirements Validator

> **BCC-HUB x MNU FinTech Hackathon** | Задача: *ИИ-агент статической проверки требований*  
> **Репозиторий проекта:** [Adil-Meiramov/ai-requirements-validator](https://github.com/Adil-Meiramov/ai-requirements-validator)  
> **Проверяемый документ:** [`docs/requirements.md`](./docs/requirements.md)  
> **Сгенерированный отчёт:** [`reports/requirements_validation_report.md`](./reports/requirements_validation_report.md)  
> **Интерактивный HTML-дашборд:** [`reports/requirements_validation_report.html`](./reports/requirements_validation_report.html)  

![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python) 
![Orchestration](https://img.shields.io/badge/Orchestrator-LangGraph%20StateGraph-1C3C3C?logo=langchain) 
![Standards](https://img.shields.io/badge/Standards-ISO%2FIEC%2FIEEE%2029148%20%7C%20IEEE%20830-success) 
![FinTech](https://img.shields.io/badge/Security-PCI--DSS%20%7C%20RFC%207231-critical)

---

## 📑 Оглавление
1. [О проекте](#-о-проекте)
2. [Итоговая архитектура на LangGraph](#-итоговая-архитектура-на-langgraph)
3. [Ключевые модули защиты качества](#-ключевые-модули-защиты-качества)
4. [Методология расчёта RQI и Go/No-Go](#-методология-расчёта-rqi-и-gono-go)
5. [База знаний (Knowledge Base)](#-база-знаний-knowledge-base)
6. [Быстрый старт и установка](#-быстрый-старт-и-установка)
7. [Запуск валидатора одной командой](#-запуск-валидатора-одной-командой)
8. [Состав сгенерированного отчёта](#-состав-сгенерированного-отчёта)
9. [Структура репозитория](#-структура-репозитория)

---

## 🎯 О проекте

**SpecGuard AI** — производственная мультиагентная система на базе **LangGraph StateGraph** для статической проверки и аудита качества технических заданий цифрового банкинга. 

Система выявляет дефекты формулировок, взаимные логические противоречия между разделами, нарушение спецификаций REST API и уязвимости безопасности (PCI DSS, утечка идентификаторов карт) ещё **до передачи ТЗ в разработку**.

---

## 🧠 Итоговая архитектура на LangGraph

Пайплайн реализован в виде циклического направленного графа состояний (`StateGraph`) с параллельным ветвлением (Fan-Out/Fan-In), верификацией доказательств и арбитражем:

```
                      [Input: PDF / MD / DOCX]
                                  │
                                  ▼
                          [Document Parser]
                                  │
                                  ▼
                     [AI Requirement Extractor] ◄───┐
                     (Структурированный JSON)       │ Retry
                                  │                 │ (max 2)
                                  ▼                 │
                       [Extraction Validator] ──────┘
                      (Полнота, уникальность ID)
                                  │
         ┌────────────────────────┼────────────────────────┐
         ▼                        ▼                        ▼
  [Quality Agent]           [Logic Agent]           [Domain Agent]
(Формулировки ISO)        (Набор требований)       (FinTech / REST / PCI)
         │                        │                        │
         └────────────────────────┼────────────────────────┘
                                  │
                                  ▼
                         [Evidence Validator]
                    (Проверка цитат в оригинале)
                                  │
                                  ▼
                              [AI Judge] ◄──────────────────┐
                   (Обоснованность и дедупликация)          │ Retry
                                  │                         │ (max 2)
                        Дефекты подтверждены? ──────────────┘
                                  │ Да
                                  ▼
                        [Final Evidence Check]
                    (Подтверждённые / отклоненные)
                                  │
                                  ▼
                           [Scoring Engine]
                     (Нормализованный RQI + Gate)
                                  │
                                  ▼
                         [Report & Dashboard]
                           (MD / HTML / JSON)
                                  │
                                 END
```

---

## 🛡️ Ключевые модули защиты качества

1. **Extraction Validator (Защита от пропусков):**
   * Проверяет полноту извлечения требований, уникальность сгенерированных ID и текстовое соответствие исходному документу.
   * При обнаружении пропусков делает контролируемый повтор извлечения (до 2 попыток).

2. **Evidence Validator (Защита от галлюцинаций цитат):**
   * Проверяет каждый дефект: существует ли процитированный текст в оригинальном документе буквально.
   * Если LLM выдумала цитату — дефект бракуется и не попадает в итоговые штрафы.

3. **AI Judge (Арбитраж и дедупликация с защитой от бесконечных циклов):**
   * Оценивает, действительно ли цитата доказывает заявленный дефект.
   * Объединяет дублирующиеся находки от разных параллельных агентов.
   * Цикл перепроверки жестко ограничен **максимум 2 итерациями**.

4. **Logic Agent (Аудит всего документа целиком):**
   * Анализирует матрицу взаимных противоречий между требованиями, зависимости, пропущенные сценарии сбоев и несогласованность терминологии.

---

## 📊 Методология расчёта RQI и Go/No-Go

В отличие от упрощенных формул, метрика **RQI (Requirements Quality Index)** в SpecGuard AI нормализована на объем требований ($N$):

$$DefectScore = 15 \times C + 6 \times M + 2 \times m$$

$$RQI = \max\left(0.0, \; 100 \times \left(1.0 - \frac{DefectScore}{15.0 \times N}\right)\right)$$

Где $C$ — критические дефекты, $M$ — существенные, $m$ — незначительные, $N$ — число требований.

### Строгий шлюз допуска (FinTech Quality Gate):
* 🔴 **REJECTED (В разработку брать нельзя):** если подтверждён хотя бы $1$ критический дефект ($C > 0$) или есть неразрешённые противоречия.
* 🟡 **CONDITIONAL PASS:** если $C = 0$, но $RQI < 80.0\%$.
* 🟢 **READY FOR SPRINT:** если $C = 0$ и $RQI \ge 80.0\%$.

---

## 📚 База знаний (Knowledge Base)

Модуль `validator/knowledge_base.py` содержит формализованные правила:
* **ISO/IEC/IEEE 29148:2018** (п. 5.2.5 — однозначность, проверяемость, полнота, осуществимость; п. 5.2.6 — согласованность набора).
* **IEEE Std 830-1998** (корректность, модифицируемость, ранжирование).
* **RFC 7231** (безопасность метода GET, идемпотентность, статус-коды 200/201/400/422).
* **PCI DSS v4.0 (Req 4.2)** (запрет передачи чувствительных данных карт в URL Query).

---

## ⚙️ Быстрый старт и установка

```bash
git clone https://github.com/Adil-Meiramov/ai-requirements-validator.git
cd ai-requirements-validator

pip install -r requirements.txt
cp .env.example .env
```

В `.env` укажите ваш бесплатный ключ Google Gemini (или OpenAI / Groq):
```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIzaSy...ваш_ключ...
GEMINI_MODEL=gemini-2.5-flash
```

---

## ▶️ Запуск валидатора одной командой

```bash
python main.py docs/requirements.md reports/requirements_validation_report.md
```

### Экспорт со всеми форматами:
```bash
python main.py docs/requirements.md reports/requirements_validation_report.md --html reports/dashboard.html --json reports/report.json
```

---

## 📁 Структура репозитория

```
ai-requirements-validator/
├── .env.example                     # Шаблон переменных окружения
├── .gitignore                       # Исключения Git
├── requirements.txt                 # Зависимости (langgraph, pydantic, rich и др.)
├── README.md                        # Полная документация
├── main.py                          # Точка входа CLI
│
├── validator/                       # Ядро валидатора
│   ├── __init__.py
│   ├── config.py                    # Настройки и ключи моделей
│   ├── knowledge_base.py            # Стандарты ISO 29148, IEEE 830, PCI DSS
│   ├── models.py                    # Pydantic-модели и AgentState для LangGraph
│   ├── loader.py                    # Парсер файлов (MD, TXT, PDF)
│   ├── extractor.py                 # AI Extractor + Extraction Validator
│   ├── evidence.py                  # Evidence Validator (верификация цитат)
│   ├── scoring.py                   # Нормализованный расчет RQI и Go/No-Go Gate
│   ├── graph.py                     # Оркестрация LangGraph StateGraph
│   ├── llm_client.py                # Клиент Gemini, OpenAI, Groq
│   │
│   ├── agents/                      # Ролевые агенты
│   │   ├── quality_agent.py         # Quality Agent (ISO 29148)
│   │   ├── logic_agent.py           # Logic Agent (Кросс-анализ набора)
│   │   ├── domain_agent.py          # Domain Agent (FinTech / API / PCI DSS)
│   │   └── judge_agent.py           # AI Judge (Арбитраж и дедупликация)
│   │
│   └── generator/
│       └── reporter.py              # Генераторы Markdown и HTML
│
├── docs/
│   └── requirements.md              # Проверяемое ТЗ хакатона
│
└── reports/                         # Сформированные отчёты
    ├── requirements_validation_report.md
    └── requirements_validation_report.html
```

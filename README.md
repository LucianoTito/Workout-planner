<h1 align="center">🏋️ Workout Planner</h1>

<p align="center">
  <strong>Generador de planes de entrenamiento periodizados en Excel — data-driven, desde la consola.</strong><br/>
  <em>Data-driven CLI that generates periodized training plans as polished Excel files.</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/openpyxl-3.1%2B-1D6F42" alt="openpyxl"/>
  <img src="https://img.shields.io/badge/PyYAML-6.0%2B-CB171E" alt="PyYAML"/>
  <img src="https://img.shields.io/badge/rich-13%2B-B8860B" alt="rich"/>
  <img src="https://img.shields.io/badge/tests-617%20passing-2EA44F" alt="617 tests passing"/>
  <img src="https://img.shields.io/badge/Google%20Drive-API-4285F4?logo=googledrive&logoColor=white" alt="Google Drive API"/>
</p>

<p align="center">
  <a href="#-español">🇦🇷 Español</a> · <a href="#-english">🇬🇧 English</a>
</p>

<p align="center">
  <img src="assets/crossfit_semana.png" alt="Semana de entrenamiento generada en Excel" width="90%"/>
</p>

---

## 📸 Capturas / Screenshots

| Ciclo CrossFit (tema *rosa*) | Bloque Reconstrucción · S1 (tema *arena*) | Bloque Reconstrucción · S4 *deload* |
|:---:|:---:|:---:|
| <img src="assets/crossfit_semana.png" width="320"/> | <img src="assets/reconstruccion_s1.png" width="320"/> | <img src="assets/reconstruccion_s4_deload.png" width="320"/> |
| 5 días · fuerza por %RM · skills + pacing | 4 días · cargas por semana · foco rodilla | misma semana en descarga (menos volumen) |

### La consola / The CLI

Interfaz de terminal con [`rich`](https://github.com/Textualize/rich) y una **paleta dorada** uniforme. *Terminal UI powered by `rich` with a consistent golden palette.*

| Menú principal / Main menu | Ver ciclo completo / Full cycle | RM y pesos / 1RM & loads |
|:---:|:---:|:---:|
| <img src="assets/cli_menu.png" width="320"/> | <img src="assets/cli_ciclo.png" width="320"/> | <img src="assets/cli_pesos.png" width="320"/> |
| paneles y tablas · color por rol | panel + tabla por semana | pesos por %RM · TEST en rojo |

---

## 🧩 Arquitectura / Architecture

```mermaid
flowchart LR
    CLI["main.py · CLI"] -->|"macrociclo"| WB["WeekBuilder<br/>ciclo CrossFit · 8 sem"]
    CLI -->|"mesociclo"| BB["BloqueBuilder<br/>data/bloques · hasta 4 sem"]
    WB --> WS["WodSelector<br/>WOD de cada día"]
    WS --> EX["ExcelExporter"]
    BB --> BEX["BloqueExporter"]
    EX --> XLSX[("archivo .xlsx")]
    BEX --> XLSX
    XLSX -->|"opcional"| DRIVE["Google Drive<br/>pestaña del maestro"]

    subgraph Datos["Datos (YAML)"]
      PROG["data/progresiones/<ciclo>/*.yaml"]
      RM["config/atletas/*.yaml"]
      BLK["data/bloques/*.yaml"]
      WOD["data/wod_*.yaml"]
      VID["data/videos.yaml"]
    end
    PROG --> WB
    RM --> WB
    BLK --> BB
    WOD --> WS
    VID --> WS
    VID --> BEX
```

El proyecto tiene **dos motores independientes** que comparten el mismo estilo de exportación a Excel. *Two independent engines share the same Excel export style.*

---

## 🗂️ Estructura / Project structure

```text
Workout-planner/
├── main.py                          # CLI (menú principal · UI con rich: paneles, tablas, paleta dorada)
├── requirements.txt
├── config/
│   └── atletas/                     # Perfiles de atleta (RM o mejores marcas, RPM crucero)
│       ├── novia.yaml               # Brisa
│       └── yo.yaml                  # Luciano
├── data/
│   ├── core_bloques.yaml            # Biblioteca de bloques de core (contexto + fase)
│   ├── videos.yaml                  # Video de cada ejercicio (la usan los dos motores)
│   ├── wod_movimientos.yaml         # Ejercicios para los WODs: dosis, pesos y ritmos
│   ├── wod_reglas.yaml              # Criterios para armarlos, con su porqué y su fuente
│   ├── wod_biblioteca.yaml          # WODs ya hechos en 2026
│   ├── wod_historial.yaml           # WODs elegidos en el CLI (se escribe solo)
│   ├── progresiones/                # Progresiones del ciclo CrossFit, por ciclo
│   │   ├── ciclo_2026_08/           #   ciclo cerrado (histórico)
│   │   ├── ciclo_2026_10/           #   ciclo cerrado (histórico)
│   │   └── ciclo_2026_12/           #   ciclo vigente
│   │       ├── ciclo.yaml           #     metadata: fechas, títulos de día
│   │       ├── strength.yaml        #     fuerza base por %RM (+ por_ejercicio) + olímpico
│   │       ├── hip_thrust.yaml
│   │       ├── acompanantes.yaml    #     copenhague / step-ups / búlgara
│   │       ├── accesorios.yaml
│   │       ├── brazos.yaml          #     tren superior: ring dips + dominadas estrictas
│   │       ├── gimnasticos.yaml     #     T2B / C2B / HSW
│   │       ├── pliometria.yaml
│   │       └── pacing.yaml          #     zona 2 / EMOM
│   └── bloques/                     # Bloques data-driven
│       └── reconstruccion.yaml      #   Bloque Reconstrucción (4 semanas)
├── src/
│   ├── models.py                    # Dataclasses del ciclo CrossFit
│   ├── week_builder.py              # Motor del ciclo CrossFit
│   ├── core_selector.py             # Elige el bloque de core según el día y la fase
│   ├── wod_selector.py              # Elige el WOD de cada día según las reglas
│   ├── wod_formatos.py              # Arma, cronometra y escribe los 17 formatos de WOD
│   ├── videos.py                    # Biblioteca de videos y su buscador
│   ├── planes.py                    # Lista de planes por atleta y sus cargas (menú)
│   ├── rm_calculator.py             # %RM → kg (redondeo a 2.5 kg)
│   ├── progression_loader.py        # Carga de los YAML de progresión
│   ├── excel_exporter.py            # Exportador Excel + temas de color
│   ├── bloque_models.py             # Dataclasses de bloques
│   ├── bloque_builder.py            # Motor de bloques (data-driven)
│   ├── bloque_exporter.py           # Exportador de bloques (reutiliza estilos)
│   └── drive_uploader.py            # Subida a Google Drive como pestaña
├── tests/
│   ├── test_week_builder.py         # motor del ciclo (contra ciclo_2026_08)
│   ├── test_ciclo_2026_10.py        # ciclo cerrado: brazos, finishers, HSW x2
│   ├── test_ciclo_2026_12.py        # ciclo vigente: tren superior, test de BS en S8
│   ├── test_rm_calculator.py        # %RM → kg
│   └── test_bloque_reconstruccion.py# bloque data-driven
└── output/                          # Excels generados (git-ignored)
```

---

## ⚙️ Instalación / Installation

```bash
# 1. Clonar / Clone
git clone https://github.com/LucianoTito/Workout-planner.git
cd Workout-planner

# 2. (opcional) entorno virtual / virtual env
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 3. Dependencias / Dependencies
pip install -r requirements.txt

# 4. Ejecutar / Run
python main.py
```

> La subida a Google Drive es **opcional**. Requiere `credentials.json` (OAuth) y solo se activa si elegís subir. Sin eso, el Excel igual se genera localmente en `output/`.
> Google Drive upload is **optional** — it needs `credentials.json` and only runs on demand. Without it, the Excel is still generated locally.

---

## 🇦🇷 Español

### ¿Qué es?

**Workout Planner** es una herramienta de línea de comandos que arma planes de entrenamiento **periodizados** y los exporta a Excel con formato profesional, listos para compartir. Nació para automatizar la planificación semanal de dos personas reales y evitar armar cada planilla a mano.

Toda la lógica de entrenamiento vive en **archivos YAML** (progresiones, cargas, catálogos), así que ajustar el plan no requiere tocar código: se edita el YAML y listo.

### ✨ Características

- **Dos programas en una sola app:**
  - 🔴 **Ciclo CrossFit (8 semanas):** fuerza calculada por **% de RM** (redondeo automático a 2,5 kg), skills gimnásticos (T2B / C2B / HSW), *pacing* de zona 2, pliometría y batería de accesorios.
  - 🟤 **Bloque Reconstrucción (4 semanas):** rehabilitación con cargas fijas por semana y **descarga (*deload*) en la S4**, pensado para volver de una lesión de rodilla.
- **Core por bloques verificados:** elige un bloque completo según lo que trabaja el día (sumo, front squat, gimnasia, pacing…) y la fase de la semana (normal, pico, test o descarga). Ningún ejercicio se repite más de 3 semanas seguidas en el mismo día, los días con T2B llevan Hollow, L-sit o Half T2B, y valida dosis, Tabatas, unilaterales y largo de línea.
- **Generador de WODs:** propone el WOD de cada día según lo que se entrenó ese día, el anterior y el siguiente, con 17 formatos y 151 ejercicios. Desde la consola se acepta, se pide otro, se modifica línea por línea, se escribe uno nuevo o se repite uno viejo para comparar la marca.
- **Biblioteca de videos:** 304 ejercicios con su demostración. El Excel sale con el link en cada ejercicio y se puede buscar desde el menú.
- **Exportación a Excel prolija:** temas de color por atleta (*rosa* / *arena*), combinación vertical automática para textos largos, bloques vacíos omitidos y un área de **NOTAS** libre.
- **Consola con estilo:** interfaz de terminal con [`rich`](https://github.com/Textualize/rich) — paneles, tablas y una **paleta dorada** uniforme, con color por rol (títulos, opciones, %RM, avisos y errores).
- **Distribución flexible:** el ciclo se adapta a **3, 4 o 5 días** por semana.
- **Ciclos versionados:** cada ciclo vive en su propia carpeta (`data/progresiones/ciclo_2026_10/`), así el histórico no se pisa y se puede comparar la progresión de RM entre períodos.
- **Integración con Google Drive:** sube la semana como una **pestaña** dentro del Sheets "maestro" del atleta, con red de seguridad para no pisar pestañas editadas a mano.
- **617 tests** que cubren cálculos, progresiones, secciones nuevas y exportación.

#### Ciclos versionados

Las progresiones no se editan en el lugar: cada ciclo es una carpeta autocontenida y el motor carga el vigente por defecto.

```python
WeekBuilder()                          # ciclo vigente (ProgressionLoader.CICLO_ACTUAL)
WeekBuilder(ciclo="ciclo_2026_08")     # un ciclo histórico, tal como se corrió
ProgressionLoader.ciclos_disponibles() # ["ciclo_2026_08", "ciclo_2026_10", "ciclo_2026_12"]
```

Un ciclo puede sumar secciones que los anteriores no tenían (`brazos.yaml`, `finishers.yaml`, `ciclo.yaml`): si el archivo no existe, el loader devuelve `{}` y el ciclo viejo sigue cargando igual.

Ajustes opcionales por semana, para no tocar el modelo:
- `fuerza_base.por_ejercicio` pisa series, reps o % de **un** ejercicio esa semana (porcentaje 0 = ese ejercicio no va). Así el test de back squat cae en S8 y el de sumo en S7.
- `fuerza_base.texto_test` cambia el "¡Testeo de 1 RM Absoluto!" de las semanas de test por otro formato (en el ciclo 2026-12: single a RPE 9, porque se testea en déficit). También vale dentro de `por_ejercicio`.
- En `brazos.yaml`, `titulo` cambia el header de la sección y `por_ejercicio` le da a cada ejercicio su propio texto esa semana (progresiones por variante, como los dips: negativos → estrictos). Texto vacío = no va esa semana.

### Los dos programas

| | Ciclo CrossFit | Bloque Reconstrucción |
|---|---|---|
| Duración | 8 semanas | 4 semanas (deload en S4) |
| Cargas | calculadas por %RM del atleta | literales por semana (YAML) |
| Días | A · B · C · D · E (3-5 días) | A · B · C · D |
| Datos | `data/progresiones/<ciclo>/*.yaml` + `config/atletas/*.yaml` | `data/bloques/*.yaml` |
| Motor | `week_builder.py` | `bloque_builder.py` |

> El bloque se implementó como **carril data-driven aparte** para no tocar el motor CrossFit ni sus tests.

### ▶️ Uso

Al ejecutar `python main.py`:

```text
  1 │ Generar semana de entrenamiento      → mesociclo (4 semanas) o macrociclo (más de 4)
  2 │ Ver plan completo (todas las semanas)
  3 │ Ver RM y pesos por semana
  4 │ Buscar el video de un ejercicio
  5 │ Salir
```

El menú, las tablas y los *previews* se dibujan con `rich` en una **paleta dorada** uniforme. El flujo te pide el atleta, la semana y la fecha de inicio, muestra un *preview* en consola, donde se elige el WOD de cada día, y ofrece exportar a Excel (y, si querés, subir a Drive).

Si una respuesta no sirve, la pregunta se repite. Con `v` volvés a la pregunta anterior, sin perder los WODs que ya elegiste, y con Ctrl+C, al menú.

### ✏️ Editar o agregar ejercicios

Todo el bloque de reconstrucción se define en `data/bloques/reconstruccion.yaml`. Para cambiar cargas o sumar ejercicios **no hace falta tocar código**:

```yaml
- header: "FUERZA · bisagra de cadera"
  ejercicios:
    - nombre: "Hip thrust"
      nota: "2s pausa · RPE 7 · igualar/superar"   # corta; la técnica va en el video
      semanas:                                       # una carga por semana
        - "60 kg · 3×12"     # S1
        - "62,5 kg · 3×12"   # S2
        - "65 kg · 3×10-12"  # S3
        - "60 kg · 3×10"     # S4 (deload)
```

- `items:` → líneas fijas (calentamiento, core, notas).
- `ejercicios:` → líneas que cambian por semana (`semanas: [S1, S2, S3, S4]`).

### 🧪 Tests

```bash
python tests/test_week_builder.py          # motor CrossFit
python tests/test_rm_calculator.py         # cálculo de %RM → kg
python tests/test_bloque_reconstruccion.py # bloque data-driven
python tests/test_core_selector.py         # bloques de core
python tests/test_wod_datos.py             # datos y reglas de los WODs
python tests/test_wod_selector.py          # generador de WODs (tarda medio minuto)
python tests/test_cli_wods.py              # elegir los WODs desde la consola
python tests/test_cli_planes.py            # menú: planes, plan completo, RM y pesos
python tests/test_cli_entradas.py          # respuestas equivocadas y volver atrás
python tests/test_videos.py                # biblioteca de videos y links
python tests/test_lineas_cortas.py         # poco texto en las planillas
```

### 🛣️ Ideas a futuro

- Más bloques data-driven (hipertrofia, fuerza pura) reusando el mismo motor.
- Perfiles de atleta editables desde el propio CLI.
- Export a PDF además de Excel.

---

## 🇬🇧 English

### What is it?

**Workout Planner** is a command-line tool that builds **periodized** training plans and exports them to polished Excel files, ready to share. It was born to automate weekly planning for two real people and avoid building each spreadsheet by hand.

All training logic lives in **YAML files** (progressions, loads, catalogs), so tweaking a plan never requires touching code — you edit the YAML and you're done.

### ✨ Features

- **Two programs in one app:**
  - 🔴 **CrossFit cycle (8 weeks):** strength driven by **% of 1RM** (auto-rounded to 2.5 kg), gymnastic skills (T2B / C2B / HSW), zone-2 *pacing*, plyometrics and an accessory battery.
  - 🟤 **Reconstruction block (4 weeks):** rehab-oriented, fixed weekly loads with a **deload on week 4**, designed to come back from a knee injury.
- **Verified core blocks:** picks a whole core block based on what the day trains (sumo, front squat, gymnastics, pacing…) and the week's phase (normal, peak, test or deload). No exercise repeats more than 3 weeks in a row on the same day, T2B days always include Hollow, L-sit or Half T2B, and it validates dosage, Tabatas, unilateral pairs and line length.
- **WOD generator:** suggests each day's WOD based on what that day, the previous one and the next one train, with 17 formats and 151 movements. From the console you can accept it, ask for another, edit it line by line, write your own or repeat an old one to compare results.
- **Video library:** 304 exercises with a demo. The Excel links every exercise to its video, and you can search them from the menu.
- **Clean Excel export:** per-athlete color themes (*rosa* / *arena*), automatic vertical merging for long text, empty blocks skipped and a free **NOTES** area.
- **Styled console:** [`rich`](https://github.com/Textualize/rich)-powered terminal UI — panels, tables and a consistent **golden palette**, color-coded by role (titles, options, %RM, warnings and errors).
- **Flexible split:** the cycle adapts to **3, 4 or 5 days** per week.
- **Google Drive integration:** uploads the week as a **tab** inside the athlete's "master" Sheet, with a safety net so hand-edited tabs aren't overwritten.
- **617 tests** covering calculations, progressions, new sections and export.

### The two programs

| | CrossFit cycle | Reconstruction block |
|---|---|---|
| Length | 8 weeks | 4 weeks (deload on W4) |
| Loads | computed from athlete's %RM | literal per week (YAML) |
| Days | A · B · C · D · E (3-5 days) | A · B · C · D |
| Data | `data/progresiones/<ciclo>/*.yaml` + `config/atletas/*.yaml` | `data/bloques/*.yaml` |
| Engine | `week_builder.py` | `bloque_builder.py` |

> The block was implemented as a **separate data-driven track** so the CrossFit engine and its tests stay untouched.

### ▶️ Usage

Running `python main.py`:

```text
  1 │ Generate training week            → mesocycle (4 weeks) or macrocycle (more than 4)
  2 │ View full plan (every week)
  3 │ View 1RM and weekly loads
  4 │ Find an exercise video
  5 │ Exit
```

The menu, tables and previews are rendered with `rich` in a consistent **golden palette**. The flow asks for the athlete, the week and the start date, shows a console preview where you pick each day's WOD, and offers to export to Excel (and optionally upload to Drive).

A wrong answer just repeats the question. `v` goes back to the previous one, keeping the WODs you already picked, and Ctrl+C returns to the menu.

### ✏️ Editing or adding exercises

The whole reconstruction block is defined in `data/bloques/reconstruccion.yaml`. Changing loads or adding exercises **requires no code changes**:

```yaml
- header: "FUERZA · bisagra de cadera"
  ejercicios:
    - nombre: "Hip thrust"
      nota: "2s pausa · RPE 7 · igualar/superar"   # keep it short; technique is in the video
      semanas:                                       # one load per week
        - "60 kg · 3×12"     # W1
        - "62,5 kg · 3×12"   # W2
        - "65 kg · 3×10-12"  # W3
        - "60 kg · 3×10"     # W4 (deload)
```

- `items:` → fixed lines (warm-up, core, notes).
- `ejercicios:` → lines that change per week (`semanas: [W1, W2, W3, W4]`).

### 🧪 Tests

```bash
python tests/test_week_builder.py          # CrossFit engine
python tests/test_rm_calculator.py         # %RM → kg calculation
python tests/test_bloque_reconstruccion.py # data-driven block
python tests/test_core_selector.py         # core blocks
python tests/test_wod_datos.py             # WOD data and rules
python tests/test_wod_selector.py          # WOD generator (takes half a minute)
python tests/test_cli_wods.py              # picking WODs from the console
python tests/test_cli_planes.py            # menu: plans, full plan, 1RM and loads
python tests/test_cli_entradas.py          # wrong answers and going back
python tests/test_videos.py                # video library and links
python tests/test_lineas_cortas.py         # keeps the printed text short
```

### 🛣️ Roadmap

- More data-driven blocks (hypertrophy, pure strength) reusing the same engine.
- Athlete profiles editable straight from the CLI.
- PDF export in addition to Excel.

---

## 👤 Autor / Author

**Luciano Facundo Tito Cedrón** — Backend Developer Jr. (.NET · C# · SQL Server) & Python enthusiast.

<p>
  <a href="https://github.com/LucianoTito"><img src="https://img.shields.io/badge/GitHub-LucianoTito-181717?logo=github&logoColor=white" alt="GitHub"/></a>
  <a href="https://linkedin.com/in/luciano-tito-cedron"><img src="https://img.shields.io/badge/LinkedIn-luciano--tito--cedron-0A66C2?logo=linkedin&logoColor=white" alt="LinkedIn"/></a>
  <a href="https://portfolio-luciano-tito-cedron.netlify.app"><img src="https://img.shields.io/badge/Portfolio-online-FF7139?logo=firefox&logoColor=white" alt="Portfolio"/></a>
  <a href="mailto:lucianotitocedron@gmail.com"><img src="https://img.shields.io/badge/Email-contacto-EA4335?logo=gmail&logoColor=white" alt="Email"/></a>
</p>

---

## 📄 Licencia / License

Proyecto personal con fines educativos y de portfolio. *Personal project for educational / portfolio purposes.*

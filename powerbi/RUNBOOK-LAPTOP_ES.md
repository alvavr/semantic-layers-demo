# Runbook: evaluar la capa semántica de Power BI en el laptop (Windows)

[English](RUNBOOK-LAPTOP.md)

Instrucciones para una sesión de **Claude Code en el laptop con Windows de Álvaro**. Objetivo: abrir el modelo
semántico `SwellCo` en Power BI Desktop, comprobar que funciona y lanzar la evaluación de las 30 preguntas con el
agente aislado, para después subir los resultados en una rama.

Contexto: es la parte 3/4 de una serie de blog que compara capas semánticas (dbt, Cube y Power BI) con el mismo
agente y las mismas preguntas. dbt y Cube se evaluaron en Linux (30/30 cada una); Power BI Desktop solo
funciona en Windows, por eso esta parte se hace aquí.

## Reglas

- **Trabaja en una rama** y abre una pull request; no hagas push directamente a `main`.
- **No respondas tú las 30 preguntas ni consultes el modelo para ayudar al agente.** La evaluación la hace un agente
  aislado que lanza `eval/run_agent.py`; tú solo preparas el entorno, lo ejecutas y subes los resultados.
- **No modifiques `questions/` ni los resultados de otras capas** (`eval/results/dbt*`, `eval/results/cube`).
- Solo puedes tocar el modelo (`powerbi/SwellCo.SemanticModel/...`) **si Power BI Desktop da un error al abrirlo o al
  actualizarlo**. En ese caso, corrige lo mínimo, explica el cambio en el commit y avisa a Álvaro.
- **Nada del trabajo de Álvaro:** usa solo su cuenta personal y estos datos sintéticos. Ni tenants ni datos de la
  empresa.
- Hay pasos que requieren clics en Power BI Desktop: **pídeselos a Álvaro** y espera a que confirme.
- Si algo falla y no está en la sección de problemas, para y pregunta.

## Paso 0: requisitos

Comprueba en PowerShell:

```powershell
git --version
node --version      # Node.js (para npx y el MCP de Power BI)
uv --version        # gestor de Python
claude --version    # Claude Code en línea de comandos (el agente aislado)
```

Si falta alguno, propón a Álvaro instalarlo (no lo instales sin preguntar):

- Node.js: `winget install OpenJS.NodeJS.LTS`
- uv: `winget install --id=astral-sh.uv -e`
- Claude Code: según la documentación oficial de Claude Code para Windows. Debe responder a `claude --version` en una
  terminal nueva.

Tras instalar, abre una terminal nueva para que se actualice el `PATH`. Ojo: el instalador oficial de Claude Code
deja `claude.exe` en `%USERPROFILE%\.local\bin` pero **no siempre lo añade al PATH**; si `claude --version` no
responde, añade esa carpeta al PATH de usuario (`run_agent.py` lo busca con `shutil.which("claude")`).

## Paso 1: clonar el repositorio

```powershell
git clone https://github.com/alvavr/semantic-layers-demo.git C:\semantic-layers-demo
cd C:\semantic-layers-demo
git switch -c powerbi-eval
```

Si ya existe, actualízalo con `git switch main` y `git pull`, y crea la rama.

El modelo lee los datos de `C:\semantic-layers-demo\data\parquet\` (parámetro `ParquetFolder` en
`powerbi/SwellCo.SemanticModel/definition/expressions.tmdl`). Si el repo está en otra ruta, cambia ese valor
(terminado en barra invertida) o pide a Álvaro que lo cambie en *Transformar datos → Editar parámetros*.

## Paso 2: abrir el modelo en Power BI Desktop

```powershell
Start-Process "C:\semantic-layers-demo\powerbi\SwellCo.pbip"
```

Pide a Álvaro que, cuando cargue, pulse **Inicio → Actualizar** y que te diga si aparece algún error.

- **Sin errores:** sigue al paso 3.
- **Con errores:** pide el texto exacto o una captura. Errores probables y qué revisar:
  - *No se puede abrir el proyecto / error de TMDL:* sintaxis en `powerbi/SwellCo.SemanticModel/definition/` (tablas en
    `tables/*.tmdl`, relaciones en `relationships.tmdl`). La indentación de TMDL es con **tabulaciones**.
  - *Error en una columna calculada o medida (DAX):* revisa la expresión del objeto que indique el mensaje.
  - *No se encuentra el archivo `.parquet`:* el parámetro `ParquetFolder` (ver paso 1).
  - *Tipo de datos:* las columnas `month` son fechas, `net_sales` y `budget_net_sales` números decimales, `units`
    entero.

  Corrige, haz commit con un mensaje que explique el error y la corrección, y pide a Álvaro que cierre
  Desktop **sin guardar** y repita este paso.

## Paso 3: comprobación rápida

Pide a Álvaro que cree una **tarjeta** con la medida **Net Sales** filtrada por **Date → Year = 2025**. Debe dar
**15.297.534,74 €** (15,297,534.74). Que después lo deshaga sin guardar.

Si no coincide, para y avisa: los datos o una medida están mal.

## Paso 4: prueba del agente con una pregunta

Con **SwellCo abierto en Power BI Desktop**:

```powershell
cd C:\semantic-layers-demo
uv run eval/run_agent.py powerbi --only q02
```

- La primera vez, uv descarga Python 3.12 y npx descarga el MCP de Microsoft (`@microsoft/powerbi-modeling-mcp`, en
  modo **solo lectura** con `--readonly`; el flag `--accepteula` acepta su EULA, que Álvaro ya conoce).
- Resultado esperado: una línea `q02 ...` con una respuesta que incluya **15,297,534.74**.
- Revisa `eval/results/powerbi/q02.json`: `is_error` debe ser `false` y `tool_calls` debe contener llamadas a
  herramientas `mcp__powerbi__...` (conexión, metadatos y consultas DAX).

Problemas habituales:

- *`claude` no encontrado:* el script usa `shutil.which("claude")`; asegúrate de que `claude --version` funciona en
  esa misma terminal.
- *El agente no encuentra el modelo:* Power BI Desktop debe estar abierto con `SwellCo` cargado; el MCP se conecta a
  la instancia local de Desktop.
- *Errores de permisos de herramientas:* el agente solo puede usar el servidor MCP `powerbi` (configurado en
  `eval/sandbox/powerbi/mcp.json`); no amplíes esos permisos.
- *Codificación:* los scripts leen y escriben en UTF-8 de forma explícita (antes, en Windows, los JSON quedaban en
  cp1252 y el símbolo € se estropeaba; se esquivaba con `PYTHONUTF8=1`, ya no hace falta).

## Paso 5: evaluación completa

```powershell
uv run eval/run_agent.py powerbi
```

Son 30 preguntas, unos 10–15 minutos. Power BI Desktop debe seguir abierto. Al terminar, comprueba que existen
`eval/results/powerbi/q01.json` … `q30.json` y que ninguno tiene `is_error: true`. Si alguno falló por un problema de
entorno (no por una respuesta equivocada), repítelo con `--only qNN`; las preguntas de seguimiento (q21, q22, q24)
necesitan que su pregunta anterior exista.

Opcional, para dar una primera idea: `uv run eval/grade.py powerbi` (corrección automática; Álvaro y Claude en el
mini PC harán la revisión manual).

## Paso 6: subir los resultados

```powershell
git add eval/results/powerbi
git commit -m "Power BI: resultados de la evaluación (30 preguntas)"
git push -u origin powerbi-eval
```

Si hubo correcciones del modelo en el paso 2, ya deberían estar en sus propios commits. En **PowerShell 5.1**, los
mensajes de `git commit -m` con comillas se rompen: escribe el mensaje en un archivo y usa `git commit -F archivo`. Si `git push` pide
credenciales y no se puede resolver fácilmente, comprime `eval\results\powerbi` y díselo a Álvaro para que lo envíe.

## Al terminar, resume para Álvaro

- Si hubo que corregir el modelo, qué y por qué.
- El resultado de la comprobación del paso 3.
- Cuántas preguntas se completaron sin error de entorno y el resumen de `eval/grade.py` si lo ejecutaste.
- La rama y los commits subidos.

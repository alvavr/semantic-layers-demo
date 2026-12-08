# Guía: Fabric Apps frente a un informe de Power BI, en el portátil

[English](RUNBOOK-LAPTOP.md)

Para **la persona en el portátil y una sesión de Claude Code en Windows**. Objetivo: publicar el modelo semántico
`SwellCo` en un área de trabajo de prueba de Fabric personal, construir **el mismo dashboard dos veces** (una Fabric
App con Rayfin y un informe de Power BI) y apuntar lo que costó cada uno. Los resultados alimentan un post que compara
los dos.

Los datos de esta guía salen de Microsoft Learn (prueba de Fabric, Fabric Apps: overview, create app, data app
template, licensing y CLI reference, leídos el 2026-12-08). Fabric Apps está en preview: si una pantalla o un comando
no coincide, fíate de lo que ves, apúntalo en `fabric/NOTES.md` y sigue.

## Reglas

- **Solo el tenant personal.** Nunca un tenant, una cuenta ni datos de empresa. Los datos son los sintéticos de
  Swell Co. de este repo.
- **La prueba dura 60 días desde que se activa.** Empieza la parte A solo cuando haya un bloque de tiempo para hacer
  A–D.
- **Nada de secretos en el repo:** ni tokens, ni archivos `.env`, ni IDs del tenant, ni correos. Revisa `git status`
  antes de cada commit.
- **Las capturas** van en `fabric/screenshots/`. Recorta correos, nombres de tenant e IDs.
- **Toma notas sobre la marcha** en `fabric/NOTES.md`: tiempo de cada parte, qué funcionó, qué no y los mensajes de
  error. Esas notas son la materia prima del post.
- Trabaja en la rama `fabric-eval` y abre una pull request al terminar.

## Parte A: tenant y prueba (persona, navegador, ~20 min)

1. **Licencia Fabric (Free).** Inicia sesión en <https://app.fabric.microsoft.com> con la cuenta de administrador del
   tenant. El primer inicio de sesión concede una licencia Fabric (Free), que la prueba necesita.
2. **Configuración del tenant.** Abre el portal de administración (<https://app.fabric.microsoft.com/admin-portal>) →
   **Tenant settings**. Usa el buscador para encontrar y activar, para toda la organización, y después **Apply**:
   - **Users can try Microsoft Fabric paid features** (en *Help and support settings*).
   - **Users can create Fabric items**.
   - **Fabric Apps**.
   - **Semantic Model Execute Queries REST API** (la necesita la plantilla de dashboards).

   Si el portal dice que no eres administrador: en el centro de administración de Microsoft 365, comprueba que la
   cuenta tiene el rol *Global Administrator* o *Fabric Administrator*, espera unos minutos y vuelve a intentarlo.
   Los cambios pueden tardar unos minutos en aplicarse.
3. **Región principal.** En Fabric, **?** (Ayuda) → **About** → "Your data is stored in". Apunta la región en las
   notas. Fabric Apps no está disponible en todas las regiones; si es una región "solo Power BI", para y díselo al
   agente.
4. **Iniciar la prueba.** Inicio de Fabric → foto de la cuenta (arriba a la derecha, *Account manager*) → **Start
   trial** → aceptar → **Activate your 60-day free Fabric trial** → deja la región por defecto → **Activate**.
   - Apunta el tamaño de la capacidad si aparece (los tenants nuevos pueden recibir **F4** en lugar de F64; F4 basta)
     y la fecha de fin.
   - La prueba incluye una **prueba individual de Power BI** (equivalente a PPU), que debería permitir publicar desde
     Desktop.
   - Si no aparece **Start trial**, las pruebas están bloqueadas: revisa el paso 2.
5. **Área de trabajo.** **Workspaces** → **New workspace** → nombre `SwellCo Fabric Apps` → en las opciones avanzadas,
   tipo de área de trabajo (antes *license mode*) **Fabric Trial** → **Apply**.

## Parte B: publicar el modelo (persona, Power BI Desktop, ~10 min)

1. Abre `powerbi/SwellCo.pbip` (el parámetro `ParquetFolder` tiene que apuntar a `data\parquet\` de este repo, como en
   la guía de Power BI). **Inicio → Actualizar.**
2. Inicia sesión en Power BI Desktop con la **cuenta del tenant** (arriba a la derecha).
3. **Inicio → Publicar** → elige `SwellCo Fabric Apps`. Si falla con un error de licencia, apúntalo: puede que haya
   que activar antes la prueba individual (Account manager en el navegador).
4. En el navegador, abre el área de trabajo y comprueba que está el modelo semántico `SwellCo`. No configures una
   actualización programada: los datos se importaron al publicar y no cambian.

## Parte C: la Fabric App (sesión de Claude Code en el portátil, con la persona para los inicios de sesión)

Requisitos: Node.js (última LTS: `node --version`), git y el repo clonado en la rama `fabric-eval`.

1. **Crear la app con la plantilla de dashboards** (`dataapp`) dentro de `fabric/`:
   ```powershell
   cd C:\semantic-layers-demo\fabric
   npm create @microsoft/rayfin@latest -- "swellco-dashboard" --template dataapp --workspace "SwellCo Fabric Apps"
   cd swellco-dashboard
   npx rayfin login            # la persona completa el inicio de sesión en el navegador
   npx rayfin login status
   ```
   Si el comando o el nombre de la plantilla no coinciden, usa `npx rayfin init --list-templates` y `--help`.
2. **Conectar el modelo semántico** (solo lectura, solo consultas DAX):
   ```powershell
   npx rayfin connector search --workspace-id <workspace-id> --type fabric-semanticmodel --json
   npx rayfin connector add --type fabric-semanticmodel --workspace-id <workspace-id> --item-id <model-id> --name swellco --operations executeQuery
   ```
   Ejecuta el `npm install` que indique la CLI. El ID del área de trabajo está en su URL. No subas IDs al repo: si la
   configuración generada los contiene, pregunta a la persona cómo dejarlos fuera (variable de entorno o archivo
   ignorado).
3. **Ejecutar en local:** `npm run dev`, abre la URL que muestre y comprueba que funciona una consulta de prueba, p.
   ej. `EVALUATE ROW("Net Sales 2025", CALCULATE([Net Sales], 'Date'[Year] = 2025))` → **15.297.534,74**.
4. **Construir el dashboard** descrito abajo con los componentes de la plantilla. Apunta cuánto tarda y cada
   limitación que encuentres.
5. **Desplegar:** `npx rayfin up --workspace "SwellCo Fabric Apps"` y después `npx rayfin up status`. Abre la app en
   Fabric y haz capturas.
6. **Commit** del código de la app (sin `node_modules`, `.env` ni IDs) y de las notas.

## Parte D: el informe de Power BI (persona, Power BI Desktop, ~30–60 min)

Construye el mismo dashboard como una página de informe en `powerbi/SwellCo.pbip`, guarda (el PBIP guarda el informe
como archivos), apunta el tiempo y haz capturas. Opcional: publícalo en la misma área de trabajo para comparar la
experiencia de quien lo consulta.

## El dashboard (idéntico en C y D)

Una página, con filtros por **Year** y **Channel Group** (DTC / Sell-in):

| # | Visual | Contenido |
|---|---|---|
| 1 | 4 tarjetas KPI | Net Sales, Budget Attainment, Net Sales YoY Growth, E-commerce Share |
| 2 | Gráfico de líneas | Net Sales y Budget por mes |
| 3 | Gráfico de barras | Net Sales por región |
| 4 | Gráfico de barras | Net Sales por línea de producto |
| 5 | Tabla | País, Net Sales, Budget, Budget Attainment |

Pinchar en una barra debería filtrar los demás visuales (filtrado cruzado), si la herramienta lo permite.

## Al terminar, resume en `fabric/NOTES.md`

- Región, tamaño de la capacidad (F4/F64) y fecha de fin de la prueba.
- Si publicar desde Desktop funcionó con la prueba, o qué hizo falta.
- Tiempo de la parte C y de la parte D, y lo que no se pudo hacer en cada una.
- Errores y cómo se resolvieron.
- Rama y commits subidos.

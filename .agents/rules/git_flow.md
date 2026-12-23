# Regla de Workspace: Protocolo de Flujo de Trabajo (Git Flow & Modos Operativos)

Todo agente que interactúe con este repositorio debe clasificar el requerimiento del usuario y actuar estrictamente bajo una de las dos modalidades definidas en [GIT_FLOW.md](file:///c:/General/MarkdownToHTML_App/GIT_FLOW.md):

---

## 1. MODO CONSULTIVO / PROPUESTA PREVIA (Si el usuario pregunta, consulta o pide evaluar)
*Gatilladores:* "¿Podríamos...?", "Analiza si...", "Quiero ver primero...", "Cómo se vería...", "Evalúa...".

**Comportamiento Obligatorio:**
- **PROHIBIDO:** Modificar código fuente, crear ramas de Git o realizar commits.
- **ACCIONES:**
  1. Inspeccionar la base de código sin alterarla.
  2. Redactar una propuesta técnica clara (arquitectura Zero-Bloatware, alternativas, maquetas/snippets de interfaz o API).
  3. Indicar el impacto esperado (archivos involucrados y pruebas a diseñar).
  4. Preguntar al usuario si desea proceder con la implementación mediante el Flujo Grande.

---

## 2. EL FLUJO GRANDE DE EJECUCIÓN (Si el usuario ordena hacer una mejora directamente o aprueba una propuesta)
*Gatilladores:* "Hazlo", "Implementa...", "Corrige...", "Agrega...", "Procede".

> [!CAUTION]
> ### REGLA DE ORO INVIOLABLE: NUNCA DESARROLLAR DIRECTAMENTE EN `develop` NI EN `master`
> 1. **Ramificación Obligatoria:** Antes de escribir una sola línea de código, crear un archivo nuevo o modificar una prueba, el agente **DEBE OBLIGATORIAMENTE crear y posicionarse en la rama de trabajo correspondiente**. No se tolerará código huérfano ni commits directos en ramas principales.
> 2. **Aislamiento de `master`:** La rama `master` representa código de producción y solo se modifica mediante releases oficiales (`release/*`) o revisiones de emergencia (`hotfix/*`) con tags semánticos (`vX.Y.Z`). Ningún feature ni bugfix ordinario debe fusionarse a `master`.
> 3. **Prohibición de `git merge master` en `develop`:** En ningún caso se debe ejecutar `git merge master` ni `git merge origin/master` dentro de `develop` si `master` contiene commits que no provienen de un release tag oficial. Si `develop` requiere sincronizarse con un release, se debe hacer referencia explícita al tag semántico (`git merge vX.Y.Z`).

### Ciclo de 8 Fases Obligatorio del Desarrollador Profesional:

1. **Fase 1: Planificar y Diseñar:**
   - Desglosar requisitos, contratos de interfaz y estrategia TDD.
   - Presentar o validar el plan técnico.

2. **Fase 2: Ramificar en Git Flow (ANTES DE CUALQUIER CAMBIO):**
   - Verificar estado limpio en `develop`: `git checkout develop`.
   - Crear rama de trabajo específica:
     - Nuevas características: `git checkout -b feature/<nombre-descriptivo>`
     - Corrección de errores: `git checkout -b bugfix/<nombre-descriptivo>`
     - Refactorizaciones: `git checkout -b refactor/<nombre-descriptivo>`
     - Mejoras de pruebas: `git checkout -b test/<nombre-descriptivo>`

3. **Fase 3: Desarrollo Cíclico e Incremental:**
   - Implementación limpia, modular y desacoplada.
   - Respetar estándar Zero-Bloatware (Python stdlib y Vanilla JS/CSS puro) e higiene corporativa EDR (cero `powershell.exe -EncodedCommand`, `-ExecutionPolicy Bypass` ni `.vbs` en producción).

4. **Fase 4: Testing Exhaustivo (Quality Gate):**
   - Diseñar e implementar pruebas unitarias y de sistema en `tests/`.
   - Ejecutar suite integral: `python run_tests.py` (100% de éxito requerido, 0 fallos).

5. **Fase 5: Sincronización de Reglas y Contexto .md (OBLIGATORIO):**
   - Documentar de inmediato las nuevas reglas de negocio, endpoints, patrones o decisiones en:
     - `.agents/AGENTS.md`
     - `.agents/rules/*.md`
     - `README.md`
     - `GIT_FLOW.md`

6. **Fase 6: Commits Atómicos y Progresivos (Conventional Commits):**
   - **Prohibido realizar un único commit genérico con todo mezclado.**
   - Separar lógicamente los commits:
     - `feat(<scope>): ...` para código fuente nuevo o modificado.
     - `test(<scope>): ...` para pruebas unitarias e integración.
     - `docs(<scope>): ...` para documentación, manuales y reglas de contexto.
     - `refactor(<scope>): ...` para reestructuraciones sin cambio de funcionalidad.

7. **Fase 7: Merge Limpio con `--no-ff`, Push y Limpieza de Ramas:**
   - Asegurar que la suite completa pase al 100% en la rama de trabajo.
   - Cambiar a `develop`: `git checkout develop`.
   - Integrar sin fast-forward: `git merge --no-ff feature/<nombre> -m "merge: feature/<nombre> into develop"`.
   - Re-ejecutar `python run_tests.py` sobre `develop` para certificar la integración.
   - Publicar los cambios en el remoto: `git push origin develop` (y `git push origin master` si es un release/hotfix).
   - Eliminar la rama local de trabajo: `git branch -d feature/<nombre>`.

8. **Fase 8: Cierre de Ticket, Resumen Estandarizado y Comandos Git:**
   - De acuerdo con [closing_protocol.md](file:///c:/General/MarkdownToHTML_App/.agents/rules/closing_protocol.md), cada tarea es un **Ticket**.
   - **Entrega Inmediata Obligatoria:** En la **misma respuesta** donde se entrega la solución implementada o corregida, proporcionar de forma obligatoria el **Resumen Estandarizado de Cierre de Ticket** (Cambios realizados, Cosas nuevas, Pruebas existentes, Pruebas nuevas, Archivos modificados y Creados) y el bloque completo de **Comandos Estandarizados de Git** (commits semánticos atómicos, merge `--no-ff` a `develop`, push, borrado de rama y verificación de árbol limpio).
   - **Consciencia de Flujo Humano:** El agente debe entregar este bloque estando plenamente consciente de que el usuario primero probará la funcionalidad y la revisará. Si todo está correcto, el usuario ejecutará los comandos; si hay errores o ajustes, no los ejecutará y lo reportará al agente. Queda prohibido esperar a que el usuario pida los comandos para entregarlos.
   - Presentar la **Retrospectiva de Auto-mejora**: si no hay mejoras al contexto mencionarlo explícitamente; si se identificó una mejora, indicar archivo, cambios propuestos y formular una pregunta de confirmación esperando un "SÍ" explícito del usuario antes de aplicar cambios en archivos de contexto.

---

## 3. Versionado Semántico (SemVer) y Bloque Independiente de Release

- **Separación obligatoria:** El cierre de tickets ordinarios en `develop` y la publicación de una release oficial (`release/vX.Y.Z` → `master`) son bloques **siempre independientes**. En un ticket ordinario solo se entrega una sugerencia breve de incremento SemVer (`PATCH` / `MINOR` / `MAJOR`) sin mezclar tags ni merges a `master`.
- **Criterios SemVer (`MAJOR.MINOR.PATCH`):**
  - `PATCH` (`X.Y.Z+1`): `fix`, `bugfix/*`, `hotfix/*` sin nuevas funcionalidades.
  - `MINOR` (`X.Y+1.0`): `feat`, `feature/*` retrocompatibles, mejoras de UI/UX o nuevas opciones.
  - `MAJOR` (`X+1.0.0`): cambios incompatibles (*breaking changes*) o reescrituras mayores.
- **Sincronización atómica de versión** (verificada por `test_app_version_synchronized_across_all_distribution_files`): `md2html/__init__.py` (heredada automáticamente por `windows_installer.py` y `notifications.py`), `MarkdownToHTML.cs`, `assets/app.manifest`, `CHANGELOG.md` y badge en `README.md` (y opcionalmente `IT_SECURITY_OVERVIEW.md`).
- **Publicación de release:** usar `git push origin master --follow-tags`, sincronizar de vuelta a `develop` con `git merge --no-ff release/vX.Y.Z` y borrar la rama temporal. Ver plantilla completa en [closing_protocol.md](file:///c:/General/MarkdownToHTML_App/.agents/rules/closing_protocol.md) y [GIT_FLOW.md](file:///c:/General/MarkdownToHTML_App/GIT_FLOW.md).

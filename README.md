# Alerta temprana de volatilidad de AAPL

**Proyecto final de Ciencia de Datos · Juan Sebastián Villarreal Godoy**

El sistema estima al cierre de cada sesión la probabilidad de que AAPL presente alta volatilidad durante las cinco sesiones siguientes. Si la probabilidad alcanza 0,90, la política simulada propone reducir la exposición del 100 % al 75 % durante cinco sesiones. La referencia de negocio es Buy & Hold.

En las 805 sesiones evaluadas, la política emitió cero alertas de inversión. Ambas estrategias partieron de USD 10.000, terminaron con **USD 18.126,49** y registraron una caída máxima de **33,36 %**. En la prueba con deriva inducida se registró un nuevo candidato, v6. Su promoción se rechazó tras la revisión humana y el modelo en servicio siguió siendo v1.

## 1. Configuración y arranque

Se necesita Python 3.11, Docker con Compose y acceso a Snowflake. Ejecuta los comandos de PowerShell desde la raíz del repositorio.

```powershell
git clone https://github.com/Jusevigo/proyecto_final.git
Set-Location proyecto_final
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Completa en `.env` las credenciales de Snowflake, PostgreSQL y Kestra. La configuración de referencia usa el rol `PSET2_ROLE`, el warehouse `COMPUTE_WH`, la base `PSET2_DB` y `DATA_CUTOFF=2026-09-30`.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_env.py
```

El script vuelve a escribir `.env` y genera archivos de entorno para Docker y Kestra. Comprueba que `.env` conserve `DATA_CUTOFF`, `SNOWFLAKE_OBT`, `MLFLOW_VOLUME_NAME` y `FORZAR_RESPALDO` según la plantilla. Mantén `.env`, `.env_encoded` y `.env_docker` fuera de Git.

En Snowflake, revisa y ejecuta `scripts/initialize_snowflake.sql` y asigna el rol operativo al usuario. Cuando exista el esquema `PSET2_DB.OBT`, ejecuta `sql/01_inicializar_pset4.sql` para preparar las tablas del PSet 4.

Docker Compose monta un **volumen externo de MLflow** en `/mlflow`. La evidencia de esta entrega usó `pset3-repro_mlflow_data`, creado al reproducir el PSet 3 en el equipo del proyecto final. Para consultar el mismo registro y sus artefactos, usa ese volumen o un respaldo. Si vas a entrenar desde cero y aún no existe el volumen, crea uno con el nombre de `MLFLOW_VOLUME_NAME`. Con el valor de ejemplo, el comando es `docker volume create pset3-repro_mlflow_data`.

```powershell
docker compose -f docker-compose.yml config --quiet
docker build -t pset2-ingesta:1.0 .
docker compose -f docker-compose.yml build dbt spark
docker compose -f docker-compose.yml up -d --build
docker compose -f docker-compose.yml ps
```

| Servicio | Dirección local |
|---|---|
| Kestra | http://127.0.0.1:8080 |
| MLflow | http://127.0.0.1:5000 |
| API | http://127.0.0.1:8000/docs |
| Tablero | http://127.0.0.1:8501 |

## 2. Fuente → Raw → Bronze → Silver → Gold → OBT

Importa `kestra/flows/aapl_ingestion.yml` y ejecuta `pset2.aapl_ingestion` en Kestra. Para reproducir el histórico, usa `start_date=2010-07-01` y `end_date=2026-10-01`. La fecha final es exclusiva.

El flujo descarga los datos diarios de AAPL desde Yahoo Finance y los carga en Snowflake. dbt transforma y valida las capas Bronze, Silver y Gold. Spark une la tabla de hechos con las dimensiones de fecha y símbolo para construir `PSET2_DB.OBT.AAPL_DAILY_OBT`.

```sql
SELECT COUNT(*) AS sesiones,
       MIN(TRADE_DATE) AS primera_sesion,
       MAX(TRADE_DATE) AS ultima_sesion
FROM PSET2_DB.OBT.AAPL_DAILY_OBT
WHERE SYMBOL = 'AAPL'
  AND TRADE_DATE BETWEEN '2010-07-01' AND '2026-09-30';
```

El histórico evaluado contiene **4.087 sesiones**. Para una prueba corta de ingesta, se pueden reprocesar las tres últimas sesiones de septiembre con `start_date=2026-09-28` y el mismo fin exclusivo.

## 3. EDA → modelo → registro

Abre los notebooks con el kernel del entorno virtual y la OBT disponible en Snowflake.

| Notebook | Propósito |
|---|---|
| `notebooks/01_eda.ipynb` | Explorar la OBT y la distribución de los datos. |
| `notebooks/02_features.ipynb` | Construir las características y el objetivo a cinco sesiones. |
| `notebooks/03_baseline_candidatos.ipynb` | Comparar líneas base y candidatos con validación temporal. |
| `notebooks/04_tuning.ipynb` | Ajustar hiperparámetros y registrar resultados en MLflow. |
| `notebooks/05_seleccion.ipynb` | Seleccionar el modelo y registrar las versiones. |

El registro histórico usa `alerta-volatilidad-aapl-modelo`, alias `champion`, versión 1 y corrida `a8e534f4bdb442e784182ef2aa660bf8`. Para reejecutar la selección, usa un registro separado del histórico, porque el notebook escribe en el registro y puede reasignar alias.

Una ejecución nueva genera otros identificadores. Antes de reproducir con ellos la simulación, el monitoreo y el reentrenamiento, ajusta las referencias históricas de los scripts y del tablero. El recorrido completo con un registro nuevo queda por verificar.

## 4. API y auditoría

Una vez disponible el alias `champion`, comprueba la API:

```powershell
curl.exe -i --max-time 15 http://127.0.0.1:8000/salud
curl.exe -i --max-time 15 http://127.0.0.1:8000/modelo
curl.exe -i --max-time 30 -H "Content-Type: application/json" --data-binary "@docs/ejemplos/solicitud_predecir.json" http://127.0.0.1:8000/predecir
```

La petición válida devuelve HTTP 200, la probabilidad, la decisión y el identificador de auditoría. Si cambias `caracteristicas.MES` a `13` en una copia de la solicitud, la API devuelve HTTP 422 e identifica el campo inválido. `PSET2_DB.OBT.PREDICCIONES` vincula la predicción con la versión del modelo y la corrida de MLflow.

La API resuelve el alias al arrancar. Si `/modelo` devuelve HTTP 503 porque la API arrancó antes de que estuviera disponible MLflow, reinicia `api` con `docker compose restart api`. Para demostrar un rollback, reasigna `champion` a la versión anterior, reinicia la API y comprueba `/modelo` con la misma imagen de Docker.

### Interruptor de respaldo

```powershell
$env:FORZAR_RESPALDO = '1'
docker compose -f docker-compose.yml up -d --no-deps --no-build --force-recreate api
```

Repite la solicitud válida. La API debe devolver `respaldo: true` y una exposición recomendada de `1.0`. Para restaurar la inferencia, asigna `$env:FORZAR_RESPALDO = '0'`, recrea la API con el mismo comando y comprueba que vuelva a devolver una probabilidad numérica.

## 5. Simulación → monitoreo → reentrenamiento

Prepara los lotes, las etiquetas y la referencia de entrenamiento y cárgalos en Snowflake:

```powershell
.\.venv\Scripts\python.exe preparar_lotes.py
.\.venv\Scripts\python.exe cargar_lotes_snowflake.py
.\.venv\Scripts\python.exe preparar_referencia_monitoreo.py
.\.venv\Scripts\python.exe cargar_referencia_monitoreo.py
```

Importa los flujos de `kestra/flows/` en este orden: `reentrenamiento.yml`, `monitoreo.yml` y `produccion_lotes.yml`. Ejecuta `pset4.produccion_lotes` para los ocho lotes, en orden, con el escenario `original_v1`.

| Lote | Fecha simulada |
|---:|:---|
| 1 | `2023-11-30` |
| 2 | `2024-04-26` |
| 3 | `2024-09-20` |
| 4 | `2025-02-18` |
| 5 | `2025-07-15` |
| 6 | `2025-12-04` |
| 7 | `2026-04-30` |
| 8 | `2026-09-23` |

Para la prueba de deriva, ejecuta **lote 8**, fecha **`2026-09-23`** y escenario **`deriva_vol_hist_20_x2`**. La prueba duplica `VOL_HIST_20`. El monitoreo registró un PSI de **3,7735**, superior al umbral de **0,25**, y generó una alerta de deriva.

El reentrenamiento se activó porque el ROC-AUC de los lotes 7 y 8 quedó por debajo de **0,6254**. El lote 7 se consultó del historial de Snowflake. Kestra reservó el lote 8 para la comparación, registró el candidato v6 en MLflow y pausó el flujo para revisión humana. Se rechazó la promoción porque la mejora media de capital fue USD 0 y no cumplió el criterio de promoción. El alias `champion` permaneció en v1.

Las solicitudes batch escriben telemetría en `salidas/telemetria/solicitudes_batch.jsonl` cuando esa carpeta está montada en la API. El tablero consulta los CSV de `docs/`. El análisis por lote está en `notebooks/06_simulacion_produccion.ipynb` y `notebooks/07_analisis_monitoreo.ipynb`.

## 6. Pruebas y publicación

Para ejecutar las pruebas de la API como en CI:

```powershell
docker build -f api/Dockerfile -t pset4-api:ci .
docker run --rm `
  --volume "$($PWD.Path)/tests:/app/tests:ro" `
  --volume "$($PWD.Path)/docs/ejemplos:/app/docs/ejemplos:ro" `
  pset4-api:ci sh -c 'python -m pip install pytest httpx && python -m pytest -q /app/tests'
```

GitHub Actions ejecuta las pruebas en cada push y pull request. Tras un CI exitoso en `main`, CD publica la imagen en GHCR con el SHA del commit. `docker-compose.yml` fija la imagen elegida para el despliegue. La promoción del modelo se decide por separado en el flujo de revisión humana.

## 7. Evidencia de entrega

- [Memo técnico y enlace a la demostración](docs/PSet4_memo_Villarreal_Godoy.pdf)
- [Presentación ejecutiva](docs/PSet4_presentacion_Villarreal_Godoy.pdf)
- [Cambios de los PSets anteriores](docs/cambios.md)
- [Predicciones](docs/predicciones.csv), [monitoreo](docs/monitoreo.csv) y [alertas](docs/alertas.csv) exportados de Snowflake.
- [Corridas](docs/corridas.csv) y [reentrenamientos](docs/reentrenamientos.csv) exportados de MLflow.
- [Documentos de los PSets anteriores](docs/historial/)

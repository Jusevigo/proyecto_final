FROM python:3.11-slim

WORKDIR /app

COPY api/requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY api/main.py api/esquemas.py api/auditoria.py api/monitoreo.py api/reentrenamiento.py ./api/
COPY src/features.py src/pipeline.py ./src/
COPY preparar_lotes.py preparar_reentrenamiento.py evaluar_challenger_lote8.py registrar_challenger_lote8.py ./
COPY evaluar_negocio.py comparar_negocio_lote8.py evaluar_promocion_pliegues.py regla_promocion.py ./

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]